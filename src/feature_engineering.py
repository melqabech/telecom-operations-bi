"""Variables analytiques, dimensions de calendrier et tables de faits finales."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C


def hours(a, b):
    return (b - a).dt.total_seconds() / 3600


def region_workload_at_creation(df: pd.DataFrame, techs: pd.DataFrame) -> pd.Series:
    """Nombre d'interventions ouvertes dans la région au moment de la création,
    rapporté au nombre de techniciens de la région (charge par technicien)."""
    end = df.completed_at.fillna(df.cancelled_at).fillna(pd.Timestamp("2100-01-01"))
    n_tech = techs.groupby("region").size()
    out = pd.Series(np.nan, index=df.index)
    for reg, g in df.groupby("region"):
        c = g.created_at.values
        e = end.loc[g.index].values
        cnt = np.empty(len(g))
        for i0 in range(0, len(g), 1000):
            ci = c[i0:i0 + 1000][:, None]
            cnt[i0:i0 + 1000] = ((c[None, :] < ci) & (e[None, :] > ci)).sum(1)
        out.loc[g.index] = cnt / n_tech[reg]
    return out.round(3)


def build_fact(df: pd.DataFrame, sites: pd.DataFrame, techs: pd.DataFrame, acts: pd.DataFrame) -> pd.DataFrame:
    f = df.copy()
    f = f.merge(sites[["site_id", "region"]], on="site_id", how="left")
    planned = f.activity_id.map(acts.set_index("activity_id").planned_work)
    f["is_planned_work"] = planned.astype(bool)
    f["assignment_delay_h"] = hours(f.created_at, f.assigned_at).round(2)
    f["planned_lead_h"] = hours(f.created_at, f.planned_start).round(2)
    f["wait_before_start_h"] = hours(f.assigned_at, f.started_at).round(2)
    f["execution_elapsed_h"] = hours(f.started_at, f.completed_at).round(2)
    f["resolution_h"] = hours(f.created_at, f.completed_at).round(2)
    f["lateness_h"] = hours(f.sla_deadline, f.completed_at).round(2)
    f["duration_gap_h"] = (f.actual_duration - f.estimated_duration).round(2)
    f["sla_hours"] = hours(f.created_at, f.sla_deadline).round(1)

    closed = f.status == "Clôturée"
    cancelled = f.status == "Annulée"
    open_ = ~closed & ~cancelled
    overdue_open = open_ & (f.sla_deadline < C.AS_OF)
    f["is_open"] = open_
    f["is_overdue_open"] = overdue_open
    f["is_late"] = (closed & (f.completed_at > f.sla_deadline)) | overdue_open
    f["sla_met"] = np.where(closed, f.completed_at <= f.sla_deadline, np.where(overdue_open, False, np.nan))
    f["sla_status"] = np.select(
        [cancelled, closed & (f.completed_at <= f.sla_deadline), closed, overdue_open],
        ["Annulée", "Clôturée dans les délais", "Clôturée en retard", "Ouverte en retard"],
        default="Ouverte dans les délais")
    age = (C.AS_OF - f.created_at).dt.total_seconds() / 86400
    f["backlog_age_days"] = np.where(open_, age.round(2), np.nan)
    f["backlog_age_bucket"] = pd.cut(f.backlog_age_days, C.BACKLOG_AGE_BINS,
                                     labels=C.BACKLOG_AGE_LABELS, include_lowest=True).astype(object)
    child = f.parent_intervention_id.value_counts()
    f["n_rework_children"] = f.intervention_id.map(child).fillna(0).astype(int)
    f["is_rework"] = f.parent_intervention_id.notna()
    f["created_hour"] = f.created_at.dt.hour
    f["created_dow"] = f.created_at.dt.dayofweek
    f["created_out_of_hours"] = (f.created_dow >= 5) | (f.created_hour < C.WORK_START_H) | \
        (f.created_hour >= C.WORK_END_H)
    f["region_workload_at_creation"] = region_workload_at_creation(f, techs)
    for c in ("created_at", "completed_at", "sla_deadline"):
        f[c.replace("_at", "") + "_date"] = f[c].dt.date
    f.rename(columns={"sla_deadline_date": "deadline_date", "created_date": "created_date",
                      "completed_date": "completed_date"}, inplace=True)
    f = f.drop(columns=["region"])
    return f


def build_dim_date() -> pd.DataFrame:
    d = pd.date_range(C.START - pd.Timedelta(days=30), C.AS_OF.normalize() + pd.Timedelta(days=45), freq="D")
    mois = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    return pd.DataFrame(dict(
        date=d.date, date_key=d.strftime("%Y%m%d").astype(int), year=d.year, quarter=d.quarter,
        quarter_label="T" + d.quarter.astype(str) + " " + d.year.astype(str), month=d.month,
        month_label=[f"{mois[m - 1]} {y}" for m, y in zip(d.month, d.year)],
        year_month=d.strftime("%Y-%m"), month_sort=d.year * 100 + d.month,
        week_iso=d.isocalendar().week.values, day_of_week=d.dayofweek + 1,
        day_name=[jours[i] for i in d.dayofweek], is_workday=d.dayofweek < 5,
        is_past=d <= C.AS_OF.normalize()))


def build_small_dims():
    pr = pd.DataFrame([dict(priority=k, priority_label=v[0], sla_hours_reactive=v[1],
                            sla_hours_planned=v[1] * C.PLANNED_SLA_MULT, priority_order=i + 1)
                       for i, (k, v) in enumerate(C.PRIORITIES.items())])
    st = pd.DataFrame(dict(status=["Créée", "En attente d'affectation", "Affectée", "En cours", "Clôturée", "Annulée"],
                           status_order=range(1, 7), is_open=[True, True, True, True, False, False]))
    return pr, st


def main():
    df = pd.read_csv(C.PROCESSED / "interventions_clean.csv", parse_dates=[
        "created_at", "assigned_at", "started_at", "completed_at", "cancelled_at", "sla_deadline",
        "planned_start", "updated_at"])
    sites = pd.read_csv(C.PROCESSED / "dim_site.csv")
    techs = pd.read_csv(C.PROCESSED / "dim_technician.csv")
    acts = pd.read_csv(C.PROCESSED / "dim_activity.csv")
    f = build_fact(df, sites, techs, acts)
    f.to_csv(C.PROCESSED / "fact_interventions.csv", index=False)
    build_dim_date().to_csv(C.PROCESSED / "dim_date.csv", index=False)
    pr, st = build_small_dims()
    pr.to_csv(C.PROCESSED / "dim_priority.csv", index=False)
    st.to_csv(C.PROCESSED / "dim_status.csv", index=False)
    snap = pd.read_csv(C.SYNTH / "raw_backlog_snapshot.csv")
    snap.to_csv(C.PROCESSED / "fact_backlog_snapshot.csv", index=False)
    td = pd.read_csv(C.SYNTH / "raw_technician_daily.csv")
    td["utilisation"] = np.where(td.capacity_h > 0, td.work_h / td.capacity_h, np.nan).round(3)
    td.to_csv(C.PROCESSED / "fact_technician_daily.csv", index=False)
    print(f.shape, "fact_interventions ;", len(snap), "snapshots")
    return f


if __name__ == "__main__":
    main()
