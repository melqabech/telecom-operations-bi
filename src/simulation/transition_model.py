"""Bloc C : estimation des paramètres du simulateur à partir de l'historique nettoyé.

Le simulateur dynamique fonctionne par JOUR OUVRÉ. On estime :
* l'intensité d'arrivée par région et jour de semaine (le lundi absorbe le week-end),
  avec un test de surdispersion (variance / moyenne) ;
* le mélange activité x priorité par région ;
* la loi du ratio durée réelle / durée estimée par activité (Gamma vs lognormale,
  choix par AIC, contrôle KS) ;
* les taux de reprise par activité et niveau de technicien ;
* le taux d'absence journalier ; les temps de trajet intra- et inter-régions.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy import stats

from .. import config as C

SLA_WORKDAYS = {  # échéance en jours ouvrés (approximation des SLA calendaires du bloc A)
    (False, "P1"): 1, (False, "P2"): 2, (False, "P3"): 4, (False, "P4"): 8,
    (True, "P1"): 1, (True, "P2"): 4, (True, "P3"): 8, (True, "P4"): 14,
}


def _workday_index(ts: pd.Series) -> pd.Series:
    """Rattache chaque création au jour ouvré où elle est observée au plus tôt
    (samedi / dimanche -> lundi suivant ; après 17 h -> lendemain ouvré)."""
    d = ts.dt.normalize()
    after = ts.dt.hour >= C.WORK_END_H
    d = d + pd.to_timedelta(after.astype(int), unit="D")
    dow = d.dt.dayofweek
    d = d + pd.to_timedelta(np.where(dow == 5, 2, np.where(dow == 6, 1, 0)), unit="D")
    return d


def calibrate(save: bool = True) -> dict:
    f = pd.read_csv(C.PROCESSED / "fact_interventions.csv",
                    parse_dates=["created_at", "completed_at", "started_at", "sla_deadline"])
    sites = pd.read_csv(C.PROCESSED / "dim_site.csv")
    techs = pd.read_csv(C.PROCESSED / "dim_technician.csv")
    acts = pd.read_csv(C.PROCESSED / "dim_activity.csv")
    td = pd.read_csv(C.PROCESSED / "fact_technician_daily.csv")
    f = f.merge(sites[["site_id", "region", "complexity"]], on="site_id") \
         .merge(techs[["technician_id", "level", "duration_multiplier", "region"]].rename(
             columns={"region": "tech_region"}), on="technician_id", how="left")
    regions = list(C.REGIONS)
    out: dict = {"regions": regions}

    # --- arrivées par jour ouvré ------------------------------------------
    prim = f[~f.is_rework].copy()     # les reprises sont générées par le simulateur lui-même
    prim["wd"] = _workday_index(prim.created_at)
    wdays = pd.bdate_range(C.START, C.END)
    cnt = prim.groupby(["wd", "region"]).size().unstack(fill_value=0).reindex(wdays, fill_value=0)
    cnt = cnt.reindex(columns=regions, fill_value=0)
    dow = cnt.index.dayofweek
    lam = cnt.groupby(dow).mean()                    # 5 x régions
    disp = (cnt.var() / cnt.mean()).round(3)
    out["arrival_rate"] = lam.values.tolist()        # [dow][region]
    out["arrival_dispersion"] = disp.to_dict()
    # saisonnalité mensuelle (multiplicateur) — utilisée pour les scénarios « forte demande »
    month_f = cnt.sum(1).groupby(cnt.index.month).mean()
    out["month_factor"] = (month_f / month_f.mean()).round(3).to_dict()

    # --- mélange activité x priorité par région -----------------------------
    mix = prim.groupby(["region", "activity_id", "priority"]).size()
    out["mix"] = {r: {f"{a}|{p}": float(v) for (a, p), v in (mix[r] / mix[r].sum()).items()} for r in regions}

    # --- durées : ratio réel / (estimé x multiplicateur du niveau) ----------
    c = f[(f.status == "Clôturée") & f.actual_duration.notna() & f.duration_multiplier.notna()].copy()
    c["ratio"] = c.actual_duration / (c.estimated_duration * c.duration_multiplier)
    dur_rows = []
    out["duration"] = {}
    for a, g in c.groupby("activity_id"):
        x = g.ratio.clip(lower=0.02).values
        ga = stats.gamma.fit(x, floc=0)
        ln = stats.lognorm.fit(x, floc=0)
        ll_g = stats.gamma.logpdf(x, *ga).sum()
        ll_l = stats.lognorm.logpdf(x, *ln).sum()
        ks_g = stats.kstest(x, "gamma", ga).statistic
        ks_l = stats.kstest(x, "lognorm", ln).statistic
        best = "lognorm" if (2 * 2 - 2 * ll_l) < (2 * 2 - 2 * ll_g) else "gamma"
        dur_rows.append(dict(activity_id=a, n=len(x), mean_ratio=x.mean(), cv_ratio=x.std() / x.mean(),
                             aic_gamma=4 - 2 * ll_g, aic_lognorm=4 - 2 * ll_l, ks_gamma=ks_g, ks_lognorm=ks_l,
                             selected=best, gamma_shape=ga[0], gamma_scale=ga[2], lognorm_sigma=ln[0],
                             lognorm_scale=ln[2]))
        out["duration"][a] = dict(dist=best, sigma=float(ln[0]), scale=float(ln[2]),
                                  shape=float(ga[0]), gscale=float(ga[2]))
    pd.DataFrame(dur_rows).round(4).to_csv(C.TAB / "sim_duration_fit.csv", index=False)
    # durée estimée de base par activité (moyenne des estimations, incluant la complexité des sites)
    est = f.groupby("activity_id").estimated_duration.agg(["mean", "std"])
    out["estimate"] = {a: dict(mean=float(r["mean"]), std=float(r["std"])) for a, r in est.iterrows()}

    # --- reprises par activité x niveau ------------------------------------
    rw = c.groupby(["activity_id", "level"]).rework_flag.mean()
    out["rework"] = {f"{a}|{l}": float(v) for (a, l), v in rw.items()}

    # --- absences, trajets --------------------------------------------------
    out["absence_p"] = float(1 - td.available.mean())
    intra = c[~c.cross_region]
    out["travel_intra_h"] = dict(mean=float(intra.travel_h.mean()), std=float(intra.travel_h.std()))
    cr = c[c.cross_region].groupby(["region", "tech_region"]).travel_km.mean()
    out["travel_cross_km"] = {f"{a}|{b}": float(v) for (a, b), v in cr.items()}
    out["sla_workdays"] = {f"{int(k[0])}|{k[1]}": v for k, v in SLA_WORKDAYS.items()}
    out["planned"] = acts.set_index("activity_id").planned_work.astype(bool).to_dict()
    out["skill"] = acts.set_index("activity_id").skill_required.to_dict()

    if save:
        json.dump(out, open(C.PROCESSED / "sim_parameters.json", "w"), ensure_ascii=False, indent=1)
        rows = []
        for d_, r in enumerate(out["arrival_rate"]):
            for reg, v in zip(regions, r):
                rows.append(("arrival_rate", f"{reg}|dow{d_ + 1}", "lambda", v))
        for reg, v in out["arrival_dispersion"].items():
            rows.append(("arrival_rate", reg, "variance_over_mean", v))
        for a, d in out["duration"].items():
            for k in ("sigma", "scale", "shape", "gscale"):
                rows.append(("duration_ratio", a, f"{d['dist']}_{k}" if k in ("sigma", "scale") else f"gamma_{k}", d[k]))
        for k, v in out["rework"].items():
            rows.append(("rework_probability", k, "p", v))
        rows.append(("resources", "all", "absence_p", out["absence_p"]))
        rows.append(("travel", "intra", "mean_h", out["travel_intra_h"]["mean"]))
        for k, v in out["travel_cross_km"].items():
            rows.append(("travel", k, "cross_km", v))
        for k, v in out["sla_workdays"].items():
            rows.append(("sla", k, "workdays", v))
        df = pd.DataFrame(rows, columns=["parameter_group", "key", "parameter", "value"])
        df = df.drop_duplicates(["parameter_group", "key", "parameter"])
        df.to_csv(C.PROCESSED / "sim_parameters.csv", index=False)
    return out


if __name__ == "__main__":
    p = calibrate()
    print(json.dumps({k: p[k] for k in ("arrival_dispersion", "absence_p", "travel_intra_h")}, indent=1))
    print(pd.read_csv(C.TAB / "sim_duration_fit.csv").to_string())
    print(np.array(p["arrival_rate"]).round(2), np.array(p["arrival_rate"]).sum(1).mean())
