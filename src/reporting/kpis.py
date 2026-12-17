"""Calcul des KPI d'une période, « à date » (point-in-time).

Un rapport daté du dimanche 29/11 ne doit utiliser que ce que l'on savait le 29/11 au soir :
statuts reconstitués à partir des horodatages (une intervention clôturée le 02/12 était ouverte
le 29/11), reprises comptées seulement si l'intervention de reprise existait déjà, etc.
Ainsi un rapport régénéré plus tard donne exactement les mêmes chiffres que le jour de sa diffusion.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data_access import Dataset
from .periods import Period

PRIOS = ["P1", "P2", "P3", "P4"]


def state_at(f: pd.DataFrame, cut: pd.Timestamp) -> pd.DataFrame:
    """Interventions connues à l'instant ``cut``, avec leur statut à cet instant."""
    g = f[f.created_at < cut].copy()
    done = g.completed_at.notna() & (g.completed_at < cut)
    canc = g.cancelled_at.notna() & (g.cancelled_at < cut)
    g["closed_at_cut"] = done
    g["cancelled_at_cut"] = canc & ~done
    g["open_at_cut"] = ~done & ~canc
    g["overdue_at_cut"] = g.open_at_cut & (g.sla_deadline < cut)
    g["age_days_at_cut"] = np.where(g.open_at_cut, (cut - g.created_at).dt.total_seconds() / 86400, np.nan)
    return g


def sla_frame(g: pd.DataFrame, p: Period) -> pd.DataFrame:
    """Interventions échues dans la période (échéance entre début et instant d'observation),
    hors annulées ; respectée = clôturée avant l'échéance."""
    due = g[(g.sla_deadline >= p.start) & (g.sla_deadline < p.cut) & ~g.cancelled_at_cut].copy()
    due["met"] = due.closed_at_cut & (due.completed_at <= due.sla_deadline)
    return due


def _rate(num, den):
    return float(num) / float(den) if den else np.nan


def compute(ds: Dataset, p: Period) -> dict:
    f = ds.interventions
    g = state_at(f, p.cut)
    in_period = lambda s: (s >= p.start) & (s < p.cut)
    created = g[in_period(g.created_at)]
    closed = g[g.closed_at_cut & in_period(g.completed_at)]
    cancelled = g[g.cancelled_at_cut & in_period(g.cancelled_at)]
    due = sla_frame(g, p)
    open_ = g[g.open_at_cut]

    # reprises déjà déclenchées à la date d'observation
    children = g[g.parent_intervention_id.notna()]
    parents_known = set(children.parent_intervention_id)
    rework = closed.intervention_id.isin(parents_known)

    # backlog photographié en fin de période (dernier instantané <= fin)
    snap_day = ds.backlog.snapshot_date[ds.backlog.snapshot_date <= p.end].max()
    snap = ds.backlog[ds.backlog.snapshot_date == snap_day].merge(ds.sites[["site_id", "region"]], on="site_id")
    td = ds.tech_daily[(ds.tech_daily.date >= p.start) & (ds.tech_daily.date <= p.end)].merge(
        ds.techs[["technician_id", "region", "team"]], on="technician_id")
    n_tech = ds.techs.groupby("region").size()

    k = dict(
        period=p.label, frequency=p.frequency, start=p.start.date().isoformat(), end=p.end.date().isoformat(),
        cut=p.cut.isoformat(), created=len(created), closed=len(closed), cancelled=len(cancelled),
        due=len(due), sla_met=int(due.met.sum()), sla_rate=_rate(due.met.sum(), len(due)),
        sla_p1=_rate(due[due.priority == "P1"].met.sum(), (due.priority == "P1").sum()),
        open_end=int(len(open_)), overdue_end=int(open_.overdue_at_cut.sum()),
        aged_14_end=int((open_.age_days_at_cut > 14).sum()),
        unassigned_end=int((open_.assigned_at.isna() | (open_.assigned_at >= p.cut)).sum()),
        avg_resolution_h=float(((closed.completed_at - closed.created_at).dt.total_seconds() / 3600).mean())
        if len(closed) else np.nan,
        rework_rate=_rate(rework.sum(), len(closed)),
        cross_region_share=_rate(closed.cross_region.astype(bool).sum(), len(closed)),
        cost_closed_mad=float(closed.cost.sum(skipna=True)),
        avg_cost_mad=float(closed.cost.mean()) if len(closed) else np.nan,
        utilisation=_rate(td.work_h.sum(), td.capacity_h.sum()),
        overtime_h=float(td.overtime_h.sum()),
        absence_rate=1 - float(td.available.mean()) if len(td) else np.nan,
        snapshot_date=snap_day.date().isoformat() if pd.notna(snap_day) else None,
        snapshot_open=int(snap.open_interventions.sum()),
    )

    # par région
    reg = []
    for r in sorted(ds.sites.region.unique()):
        d_r, o_r, c_r = due[due.region == r], open_[open_.region == r], closed[closed.region == r]
        t_r = td[td.region == r]
        reg.append(dict(region=r, created=int((created.region == r).sum()), closed=len(c_r), due=len(d_r),
                        sla_rate=_rate(d_r.met.sum(), len(d_r)),
                        sla_p1=_rate(d_r[d_r.priority == "P1"].met.sum(), (d_r.priority == "P1").sum()),
                        open_end=len(o_r), overdue_end=int(o_r.overdue_at_cut.sum()),
                        backlog_per_tech=len(o_r) / n_tech.get(r, np.nan),
                        rework_rate=_rate(c_r.intervention_id.isin(parents_known).sum(), len(c_r)),
                        utilisation=_rate(t_r.work_h.sum(), t_r.capacity_h.sum()),
                        avg_resolution_h=float(((c_r.completed_at - c_r.created_at).dt.total_seconds() / 3600).mean())
                        if len(c_r) else np.nan))
    pri = []
    for q in PRIOS:
        d_q, o_q = due[due.priority == q], open_[open_.priority == q]
        pri.append(dict(priority=q, created=int((created.priority == q).sum()), due=len(d_q),
                        sla_rate=_rate(d_q.met.sum(), len(d_q)), open_end=len(o_q),
                        overdue_end=int(o_q.overdue_at_cut.sum())))
    act = (closed.groupby("activity_name").agg(closed=("intervention_id", "size"),
                                                 avg_duration_h=("actual_duration", "mean"),
                                                 cost_mad=("cost", "sum")).reset_index())
    sites = (due.groupby(["site_id", "site_name", "region", "site_type"])
             .agg(due=("met", "size"), late=("met", lambda s: int((~s).sum()))).reset_index())
    sites = sites.merge(open_.groupby("site_id").agg(open_end=("intervention_id", "size"),
                                                     overdue_end=("overdue_at_cut", "sum")).reset_index(),
                        on="site_id", how="left").fillna({"open_end": 0, "overdue_end": 0})
    sites["sla_rate"] = 1 - sites.late / sites.due
    sites = sites.sort_values(["late", "overdue_end"], ascending=False).head(15)
    teams = (td.groupby("team").agg(work_h=("work_h", "sum"), overtime_h=("overtime_h", "sum"),
                                    available_days=("available", "sum")).reset_index())
    teams["utilisation"] = teams.work_h / teams.team.map(td.groupby("team").capacity_h.sum())
    # liste d'action : interventions ouvertes en retard ou âgées, triées par priorité puis retard
    action = open_[open_.overdue_at_cut | (open_.age_days_at_cut > 14)].copy()
    action["retard_h"] = ((p.cut - action.sla_deadline).dt.total_seconds() / 3600).clip(lower=0)
    action = action.sort_values(["priority", "retard_h"], ascending=[True, False])[
        ["intervention_id", "priority", "region", "site_name", "activity_name", "technician_id", "created_at",
         "sla_deadline", "retard_h", "age_days_at_cut"]]
    backlog_daily = (ds.backlog[(ds.backlog.snapshot_date >= p.start) & (ds.backlog.snapshot_date <= p.end)]
                     .groupby("snapshot_date")[["open_interventions", "overdue_interventions"]].sum().reset_index())
    return dict(kpi=k, regions=pd.DataFrame(reg), priorities=pd.DataFrame(pri), activities=act,
                sites=sites, teams=teams, action_list=action, backlog_daily=backlog_daily)


KPI_LABELS = {  # libellé, format, sens favorable (+1 = hausse favorable)
    "created": ("Interventions créées", "int", 0),
    "closed": ("Interventions clôturées", "int", +1),
    "sla_rate": ("Taux de respect du SLA", "pct", +1),
    "sla_p1": ("SLA des P1 (critiques)", "pct", +1),
    "open_end": ("Backlog en fin de période", "int", -1),
    "overdue_end": ("Backlog en retard", "int", -1),
    "aged_14_end": ("Ouvertes depuis plus de 14 j", "int", -1),
    "avg_resolution_h": ("Délai moyen de résolution (h)", "num", -1),
    "rework_rate": ("Taux de reprise", "pct", -1),
    "utilisation": ("Taux d'utilisation des techniciens", "pct", 0),
    "overtime_h": ("Heures supplémentaires", "num", -1),
    "cost_closed_mad": ("Coût des interventions clôturées (MAD)", "int", 0),
}


def compare(cur: dict, prev: dict) -> pd.DataFrame:
    rows = []
    for key, (label, fmt, sens) in KPI_LABELS.items():
        a, b = cur.get(key), prev.get(key)
        delta = a - b if a is not None and b is not None and not (pd.isna(a) or pd.isna(b)) else np.nan
        trend = "neutre"
        if sens and pd.notna(delta) and delta != 0:
            trend = "favorable" if np.sign(delta) == sens else "défavorable"
        rows.append(dict(kpi=key, indicateur=label, format=fmt, valeur=a, precedent=b, variation=delta,
                         tendance=trend))
    return pd.DataFrame(rows)
