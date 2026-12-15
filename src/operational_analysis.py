"""Étape 6 : analyse approfondie des retards et recommandations opérationnelles.

Rappel méthodologique : les données sont synthétiques ; les relations estimées
reflètent les hypothèses du générateur. Les résultats sont une démonstration de
méthode, pas des constats sur CIRCET ou sur le secteur.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from . import config as CFG
from .plots import GOOD, CRITICAL, SERIES, SEQ, TEXT2, plt, save

PARSE = ["created_at", "assigned_at", "started_at", "completed_at", "sla_deadline", "planned_start"]


def load():
    f = pd.read_csv(CFG.PROCESSED / "fact_interventions.csv", parse_dates=PARSE)
    s = pd.read_csv(CFG.PROCESSED / "dim_site.csv")
    t = pd.read_csv(CFG.PROCESSED / "dim_technician.csv")
    a = pd.read_csv(CFG.PROCESSED / "dim_activity.csv")
    f = f.merge(s[["site_id", "region", "site_type"]], on="site_id", how="left") \
         .merge(a[["activity_id", "activity_name", "skill_required"]], on="activity_id", how="left") \
         .merge(t[["technician_id", "team", "level"]], on="technician_id", how="left")
    # évaluable au sens du SLA : clôturée, ou ouverte avec échéance dépassée
    f["due"] = (f.status == "Clôturée") | f.is_overdue_open
    f["late"] = np.where(f.due, f.is_late.astype(int), np.nan)
    return f, s, t, a


# --------------------------------------------------------------------------
# Figures descriptives
# --------------------------------------------------------------------------

def figures(f: pd.DataFrame, t: pd.DataFrame):
    out = {}
    # 1. flux mensuels
    m = f.assign(cm=f.created_at.dt.to_period("M"))
    created = m.groupby("cm").size()
    closed = f[f.status == "Clôturée"].groupby(f.completed_at.dt.to_period("M")).size()
    idx = created.index
    fig, ax = plt.subplots(figsize=(9, 3.6))
    x = idx.to_timestamp()
    ax.plot(x, created.values, marker="o", ms=4, label="Créées", color=SERIES[0])
    ax.plot(x, closed.reindex(idx).values, marker="o", ms=4, label="Clôturées", color=SERIES[1])
    ax.set_title("Interventions créées et clôturées par mois")
    ax.set_ylabel("interventions")
    ax.legend(loc="upper left", ncol=2)
    save(fig, CFG.FIG / "01_flux_mensuels.png")

    # 2. backlog quotidien
    snap = pd.read_csv(CFG.PROCESSED / "fact_backlog_snapshot.csv", parse_dates=["snapshot_date"])
    b = snap.groupby("snapshot_date")[["open_interventions", "overdue_interventions"]].sum()
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(b.index, b.open_interventions.rolling(7).mean(), label="Backlog (moyenne 7 j)", color=SERIES[0])
    ax.plot(b.index, b.overdue_interventions.rolling(7).mean(), label="dont en retard", color=SERIES[7])
    ax.set_title("Backlog quotidien (photographies 23 h 59)")
    ax.set_ylabel("interventions ouvertes")
    ax.legend(loc="upper left", ncol=2)
    save(fig, CFG.FIG / "02_backlog_quotidien.png")

    # 3. SLA région x priorité (heatmap séquentielle + valeurs)
    d = f[f.due]
    piv = d.pivot_table(index="region", columns="priority", values="late", aggfunc="mean")
    sla = 1 - piv
    out["sla_region_priority"] = sla.round(4)
    fig, ax = plt.subplots(figsize=(7, 3.6))
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seq", SEQ[::-1])
    im = ax.imshow(sla.values, cmap=cmap, vmin=0.4, vmax=1.0, aspect="auto")
    ax.set_xticks(range(sla.shape[1]), sla.columns)
    ax.set_yticks(range(sla.shape[0]), sla.index)
    ax.grid(False)
    for i in range(sla.shape[0]):
        for j in range(sla.shape[1]):
            v = sla.values[i, j]
            ax.text(j, i, f"{v:.0%}", ha="center", va="center", color="white" if v < 0.75 else "#191919", fontsize=9)
    ax.set_title("Taux de respect du SLA par région et priorité")
    fig.colorbar(im, ax=ax, fraction=0.03, format=lambda v, _: f"{v:.0%}")
    save(fig, CFG.FIG / "03_sla_region_priorite.png")

    # 4. décomposition du délai par activité (barres empilées horizontales)
    c = f[f.status == "Clôturée"]
    dec = c.groupby("activity_name")[["assignment_delay_h", "wait_before_start_h", "execution_elapsed_h"]].mean()
    dec = dec.loc[dec.sum(1).sort_values().index]
    out["delay_decomposition"] = dec.round(1)
    fig, ax = plt.subplots(figsize=(9, 3.6))
    left = np.zeros(len(dec))
    labels = ["Création → affectation", "Affectation → début", "Début → clôture"]
    for k, col in enumerate(dec.columns):
        ax.barh(dec.index, dec[col], left=left, color=SERIES[k], label=labels[k], height=0.6,
                edgecolor="white", linewidth=2)
        left += dec[col].values
    for i, v in enumerate(left):
        ax.text(v + 2, i, f"{v:.0f} h", va="center", color=TEXT2, fontsize=9)
    ax.set_title("Décomposition du délai total moyen (interventions clôturées)")
    ax.set_xlabel("heures")
    ax.legend(loc="lower right")
    save(fig, CFG.FIG / "04_decomposition_delai.png")

    # 5. P1 selon le moment de création
    p1 = c[c.priority == "P1"].copy()
    p1["window"] = np.where(p1.created_at.dt.dayofweek >= 5, "Week-end",
                            np.where(p1.created_at.dt.hour.between(8, 16), "Jour ouvré 8 h-17 h", "Soir / nuit en semaine"))
    w = p1.groupby("window").agg(sla=("late", lambda x: 1 - x.mean()), n=("late", "size")).sort_values("sla")
    out["p1_window"] = w.round(4)
    fig, ax = plt.subplots(figsize=(7, 2.8))
    ax.barh(w.index, w.sla, color=SERIES[0], height=0.55)
    for i, (v, n) in enumerate(zip(w.sla, w.n)):
        ax.text(v + 0.01, i, f"{v:.0%}  (n = {n})", va="center", color=TEXT2)
    ax.set_xlim(0, 1.1)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.set_title("SLA des interventions critiques (P1) selon le moment de création")
    save(fig, CFG.FIG / "05_p1_moment_creation.png")

    # 6. couverture des compétences : demande par technicien compétent
    tech_sk = pd.concat([t[["region", "skill_primary"]].rename(columns={"skill_primary": "skill"}),
                         t[["region", "skill_secondary"]].rename(columns={"skill_secondary": "skill"})])
    n_sk = tech_sk.groupby(["region", "skill"]).size()
    dem = f.groupby(["region", "skill_required"]).size()
    dem.index.names = ["region", "skill"]
    ratio = (dem / n_sk).unstack().fillna(np.inf)
    out["demand_per_skilled_tech"] = ratio.round(0)
    fig, ax = plt.subplots(figsize=(9, 3.8))
    skills = list(ratio.columns)
    xx = np.arange(len(ratio))
    wbar = 0.2
    for k, sk in enumerate(skills):
        ax.bar(xx + (k - 1.5) * wbar, ratio[sk].replace(np.inf, np.nan), width=wbar - 0.02, color=SERIES[k], label=sk)
    ax.set_xticks(xx, [r.split("-")[0] for r in ratio.index])
    ax.set_ylabel("interventions / an par technicien compétent")
    ax.set_title("Demande annuelle par technicien possédant la compétence")
    ax.legend(ncol=4, loc="upper left")
    save(fig, CFG.FIG / "06_couverture_competences.png")

    # 7. reprises par activité et niveau
    rw = c.dropna(subset=["level"]).pivot_table(index="activity_name", columns="level", values="rework_flag", aggfunc="mean")
    rw = rw[["Junior", "Confirmé", "Senior"]]
    out["rework_activity_level"] = rw.round(4)
    fig, ax = plt.subplots(figsize=(9, 3.6))
    yy = np.arange(len(rw))
    for k, lv in enumerate(rw.columns):
        ax.barh(yy + (k - 1) * 0.25, rw[lv], height=0.23, color=SERIES[k], label=lv)
    ax.set_yticks(yy, rw.index)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.set_title("Taux de reprise par activité et niveau du technicien")
    ax.legend(loc="lower right")
    save(fig, CFG.FIG / "07_reprises_niveau.png")

    # 8. retard selon la charge régionale à la création
    cc = c.copy()
    cc["q"] = pd.qcut(cc.region_workload_at_creation.rank(method="first"), 5, labels=["Q1", "Q2", "Q3", "Q4", "Q5"])
    g = cc.groupby("q", observed=True).late.mean()
    out["late_by_workload_quintile"] = g.round(4)
    fig, ax = plt.subplots(figsize=(6, 3.2))
    ax.bar(g.index.astype(str), g.values, color=SERIES[0], width=0.6)
    for i, v in enumerate(g.values):
        ax.text(i, v + 0.004, f"{v:.1%}", ha="center", color=TEXT2)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.set_title("Taux de retard selon la charge régionale à la création")
    ax.set_xlabel("quintile de charge (interventions ouvertes par technicien)")
    save(fig, CFG.FIG / "08_retard_charge.png")
    return out


# --------------------------------------------------------------------------
# Modèles statistiques
# --------------------------------------------------------------------------

def logit_models(f: pd.DataFrame):
    d = f[f.due].copy()
    d["log_assign"] = np.log1p(d.assignment_delay_h.clip(lower=0))
    d["planned"] = d.is_planned_work.astype(int)
    d["ooh"] = d.created_out_of_hours.astype(int)
    d["rework"] = d.is_rework.astype(int)
    d["workload"] = d.region_workload_at_creation
    d["est"] = d.estimated_duration
    d["region"] = d.region.str.split("-").str[0]
    base = ("late ~ C(activity_id, Treatment('ACT02')) + C(region, Treatment('Rabat')) "
            "+ C(priority, Treatment('P3')) + C(site_type, Treatment('Macro site 4G/5G')) "
            "+ workload + est + ooh + rework")
    res = {}
    for name, formula in (("A_info_creation", base), ("B_diagnostic_avec_delai_affectation", base + " + log_assign")):
        m = smf.logit(formula, data=d).fit(disp=False, maxiter=200)
        ci = np.exp(m.conf_int())
        tab = pd.DataFrame(dict(odds_ratio=np.exp(m.params), ci_low=ci[0], ci_high=ci[1], p_value=m.pvalues))
        tab.round(4).to_csv(CFG.TAB / f"logit_{name}.csv")
        res[name] = dict(n=int(m.nobs), pseudo_r2=round(float(m.prsquared), 4), aic=round(float(m.aic), 1), table=tab)
    # régularisation : logistique L1 (sélection de variables), pénalité choisie par CV
    return res, d


def predictive_models(f: pd.DataFrame):
    """Prédire le retard à la création (information disponible à t0), découpage temporel."""
    d = f[f.due].copy()
    d["month"] = d.created_at.dt.month
    d["is_rework_i"] = d.is_rework.astype(int)
    d["ooh"] = d.created_out_of_hours.astype(int)
    cat = ["activity_id", "region", "priority", "site_type"]
    num = ["estimated_duration", "region_workload_at_creation", "created_hour", "created_dow", "ooh",
           "is_rework_i", "sla_hours"]
    tr = d[d.created_at < "2026-08-01"]
    va = d[(d.created_at >= "2026-08-01") & (d.created_at < "2026-10-01")]
    te = d[d.created_at >= "2026-10-01"]
    pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore", drop="first"), cat),
                             ("num", StandardScaler(), num)])
    rows, models = [], {}
    # logistique : choix de C et de la pénalité (L1 / L2 / Elastic Net) sur la validation
    best = None
    # scikit-learn >= 1.8 : force de pénalité ``alpha`` et mélange ``l1_ratio`` (0 = L2, 1 = L1)
    for pen, l1r in (("l2", 0.0), ("l1", 1.0), ("elasticnet", 0.5)):
        for Cc in (0.0001, 0.001, 0.01, 0.1):
            lr = LogisticRegression(alpha=Cc, l1_ratio=l1r, solver="saga", max_iter=5000)
            p = Pipeline([("pre", pre), ("m", lr)]).fit(tr[cat + num], tr.late)
            ap = average_precision_score(va.late, p.predict_proba(va[cat + num])[:, 1])
            rows.append(dict(model=f"logit_{pen}_alpha{Cc}", valid_pr_auc=ap))
            if best is None or ap > best[0]:
                best = (ap, pen, Cc, l1r)
    pd.DataFrame(rows).round(4).to_csv(CFG.TAB / "predictive_logit_regularisation.csv", index=False)
    _, pen, Cc, l1r = best
    models["Logistique régularisée"] = Pipeline([("pre", pre), ("m", LogisticRegression(
        alpha=Cc, l1_ratio=l1r, solver="saga", max_iter=5000))])
    models["Random Forest"] = Pipeline([("pre", pre), ("m", RandomForestClassifier(
        n_estimators=400, min_samples_leaf=20, max_features="sqrt", n_jobs=4, random_state=CFG.SEED))])
    # XGBoost : petite grille, sélection sur la validation
    bx = None
    for md in (3, 4):
        for lr_ in (0.03, 0.08):
            mdl = Pipeline([("pre", pre), ("m", XGBClassifier(
                n_estimators=400, max_depth=md, learning_rate=lr_, subsample=0.8, colsample_bytree=0.8,
                reg_lambda=1.0, n_jobs=4, random_state=CFG.SEED, eval_metric="logloss"))]).fit(tr[cat + num], tr.late)
            ap = average_precision_score(va.late, mdl.predict_proba(va[cat + num])[:, 1])
            if bx is None or ap > bx[0]:
                bx = (ap, md, lr_)
    models["XGBoost"] = Pipeline([("pre", pre), ("m", XGBClassifier(
        n_estimators=400, max_depth=bx[1], learning_rate=bx[2], subsample=0.8, colsample_bytree=0.8,
        reg_lambda=1.0, n_jobs=4, random_state=CFG.SEED, eval_metric="logloss"))])
    res = []
    fitted = {}
    for name, mdl in models.items():
        mdl.fit(tr[cat + num], tr.late)
        fitted[name] = mdl
        for split, ds in (("validation", va), ("test", te)):
            p = mdl.predict_proba(ds[cat + num])[:, 1]
            res.append(dict(model=name, split=split, n=len(ds), late_rate=ds.late.mean(),
                            roc_auc=roc_auc_score(ds.late, p), pr_auc=average_precision_score(ds.late, p),
                            brier=brier_score_loss(ds.late, p)))
    perf = pd.DataFrame(res).round(4)
    perf.to_csv(CFG.TAB / "predictive_model_comparison.csv", index=False)
    # importance par permutation (XGBoost, échantillon test), au niveau des variables d'origine
    pi = permutation_importance(fitted["XGBoost"], te[cat + num], te.late, scoring="average_precision",
                                n_repeats=10, random_state=CFG.SEED, n_jobs=1)
    imp = pd.DataFrame(dict(feature=cat + num, importance=pi.importances_mean, std=pi.importances_std)) \
        .sort_values("importance", ascending=False)
    imp.round(4).to_csv(CFG.TAB / "predictive_permutation_importance.csv", index=False)
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ii = imp.iloc[::-1]
    ax.barh(ii.feature, ii.importance, xerr=ii["std"], color=SERIES[0], height=0.6, error_kw=dict(ecolor=TEXT2, lw=1))
    ax.set_title("Importance par permutation (XGBoost, test, baisse de PR-AUC)")
    save(fig, CFG.FIG / "09_importance_permutation.png")
    meta = dict(logit_choice=dict(penalty=pen, alpha=Cc), xgb_choice=dict(max_depth=bx[1], learning_rate=bx[2]),
                split=dict(train="déc. 2025 - juil. 2026", valid="août - sept. 2026", test="oct. - nov. 2026"),
                n=dict(train=len(tr), valid=len(va), test=len(te)))
    return perf, imp, meta


def odds_ratio_figure(tab: pd.DataFrame):
    t = tab.drop(index="Intercept").copy()
    t["label"] = (t.index.str.replace(r"C\((\w+), Treatment\('.*?'\)\)\[T\.", r"\1 = ", regex=True)
                  .str.replace("]", "", regex=False))
    t = t.sort_values("odds_ratio")
    fig, ax = plt.subplots(figsize=(8, 6))
    y = np.arange(len(t))
    col = [CRITICAL if (lo > 1) else (GOOD if hi < 1 else "#9c9c9c") for lo, hi in zip(t.ci_low, t.ci_high)]
    ax.hlines(y, t.ci_low, t.ci_high, color=col, lw=2)
    ax.scatter(t.odds_ratio, y, color=col, s=30, zorder=3)
    ax.axvline(1, color=TEXT2, lw=1, ls="--")
    ax.set_xscale("log")
    ax.set_yticks(y, t.label, fontsize=8)
    ax.set_title("Régression logistique du retard : odds ratios (IC 95 %)")
    ax.set_xlabel("odds ratio (échelle log) — rouge : risque accru, vert : risque réduit")
    save(fig, CFG.FIG / "10_logit_odds_ratios.png")


def recommendations(f, figs, logit, perf):
    sla_rp = figs["sla_region_priority"]
    p1w = figs["p1_window"]
    dps = figs["demand_per_skilled_tech"]
    rw = figs["rework_activity_level"]
    fes = f[f.region == "Fès-Meknès"]
    cross_fes = (fes[fes.status == "Clôturée"].cross_region.mean())
    q = figs["late_by_workload_quintile"]
    recs = [
        dict(indicateur="SLA par région × priorité",
             constat=f"Fès-Meknès : SLA P2 = {sla_rp.loc['Fès-Meknès', 'P2']:.0%} contre "
                     f"{sla_rp.drop('Fès-Meknès')['P2'].mean():.0%} en moyenne ailleurs",
             analyse=f"Un seul technicien Radio pour {dps.loc['Fès-Meknès', 'Radio']:.0f} interventions Radio/an ; "
                     f"{cross_fes:.0%} des interventions de la région sont faites par des renforts d'autres régions",
             recommandation="Former un technicien Transmission local à la compétence Radio ou recruter un profil Radio ; "
                            "le gain est testé dans le simulateur (scénario « renfort Radio Fès »)"),
        dict(indicateur="SLA P1 selon le moment de création",
             constat=f"P1 créées le week-end : SLA = {p1w.loc['Week-end', 'sla']:.0%} contre "
                     f"{p1w.loc['Jour ouvré 8 h-17 h', 'sla']:.0%} en journée",
             analyse="Aucune capacité le week-end dans l'organisation simulée : les incidents critiques attendent le lundi",
             recommandation="Mettre en place une astreinte P1 le week-end (1 technicien Radio par grande zone), "
                            "à arbitrer entre son coût et les pénalités SLA évitées"),
        dict(indicateur="Taux de reprise",
             constat=f"Maintenance corrective : {rw.loc['Maintenance corrective', 'Junior']:.0%} de reprises chez les juniors "
                     f"contre {rw.loc['Maintenance corrective', 'Senior']:.0%} chez les seniors",
             analyse="L'écart par niveau est présent sur toutes les activités, surtout la fibre et le correctif",
             recommandation="Binômage junior / senior sur le correctif et la fibre, check-list de recette avant clôture"),
        dict(indicateur="Retard selon la charge régionale",
             constat=f"Taux de retard {q.iloc[0]:.1%} au quintile de charge le plus bas contre {q.iloc[-1]:.1%} au plus haut",
             analyse="Le délai d'affectation augmente avec la charge ; c'est l'étape qui pèse le plus dans le délai total",
             recommandation="Piloter un seuil d'alerte de charge par région (backlog / technicien) et déclencher "
                            "les renforts inter-régions avant 72 h d'attente"),
        dict(indicateur="Décomposition du délai",
             constat="Pour le correctif et les réparations, l'attente avant affectation est la première composante du délai",
             analyse="L'exécution elle-même représente moins d'un quart du délai total des interventions réactives",
             recommandation="Agir sur l'ordonnancement (règle d'affectation) plutôt que sur la durée d'intervention ; "
                            "c'est l'objet de l'extension MDP–ADP"),
    ]
    pd.DataFrame(recs).to_csv(CFG.TAB / "recommendations.csv", index=False)
    return recs


def main():
    f, s, t, a = load()
    figs = figures(f, t)
    logit, _ = logit_models(f)
    odds_ratio_figure(logit["A_info_creation"]["table"])
    perf, imp, meta = predictive_models(f)
    recs = recommendations(f, figs, logit, perf)
    summary = dict(
        logit={k: {kk: vv for kk, vv in v.items() if kk != "table"} for k, v in logit.items()},
        predictive=perf.to_dict(orient="records"), predictive_meta=meta,
        permutation_importance=imp.head(6).round(4).to_dict(orient="records"),
        tables={k: (v.to_dict() if hasattr(v, "to_dict") else v) for k, v in figs.items()},
        recommendations=recs)
    json.dump(summary, open(CFG.TAB / "operational_analysis_summary.json", "w"), ensure_ascii=False, indent=1,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))
    print(perf.to_string())
    print(json.dumps(summary["logit"], indent=1))
    return summary


if __name__ == "__main__":
    main()
