"""Protocole expérimental (plan Extension §8 quinquies) : comparaison des politiques.

* mêmes scénarios aléatoires pour toutes les politiques (nombres aléatoires communs, graines de TEST
  jamais utilisées pendant l'apprentissage ni la sélection) ;
* 40 épisodes indépendants de 60 jours ouvrés par scénario et par politique ;
* indicateurs : coût opérationnel total, SLA, backlog moyen, backlog en retard, délai de résolution,
  coûts de déplacement, déséquilibre de charge ; moyenne, écart-type, IC 95 %, CVaR 90 % ;
* robustesse : 6 scénarios (normal -> combiné) ; sensibilité aux pondérations de coût ;
* what-if : un technicien de Fès-Meknès formé à la compétence Radio (recommandation de la partie BI).
"""
from __future__ import annotations

import json
import multiprocessing as mp

import numpy as np
import pandas as pd
from scipy import stats

from .. import config as C
from ..simulation.scenario_generator import SCENARIOS, TEST_SEEDS, what_if_radio_fes
from ..simulation.simulation_engine import Simulator, load_params, load_techs
from .actions import POLICY_INFO, ADPPolicy, baseline_policies
from .approximate_dynamic_programming import load_value_function
from .cost_function import SENSITIVITY

N_TEST = 40
OUT = C.PROCESSED / "simulation"
_P = _T = _VF = None
POLICIES = ["P1_FCFS", "P2_EDD", "P3_PRIORITY", "P4_MYOPIC", "P5_ADP"]


def _init():
    global _P, _T, _VF
    _P, _T, _VF = load_params(), load_techs(), load_value_function()


def make_policy(pid):
    if pid == "P5_ADP":
        return ADPPolicy(_VF["theta"], _VF["mu"], _VF["sd"], _VF["gamma"])
    return baseline_policies()[pid]


def _run(args):
    pid, sc, seed, episode, weights_key, record = args
    scen = sc if not isinstance(sc, str) else SCENARIOS[sc]
    w = SENSITIVITY[weights_key]
    sim = Simulator(_P, _T, scen, seed, weights=w)
    pol = make_policy(pid)
    labels = []

    def cb(s, plan, p):
        if p is pol and s.day >= s.warmup:
            labels.append(getattr(pol, "last_label", None))
    m = sim.run(pol, warmup_policy=baseline_policies()["P3_PRIORITY"], record_decisions=record, callback=cb)
    m.update(policy_id=pid, scenario_id=scen.scenario_id, episode=episode, seed=seed, weights=weights_key)
    daily = pd.DataFrame([r for r in sim.log if r["day"] >= sim.warmup])
    daily["day"] -= sim.warmup
    daily = daily.assign(policy_id=pid, scenario_id=scen.scenario_id, episode=episode)
    dec = None
    if record:
        dec = pd.DataFrame(sim.decisions, columns=["day", "job_id", "technician_id", "activity_id", "priority",
                                                   "job_region", "tech_region", "slack_days", "planned_hours"])
        dec["day"] -= sim.warmup
        dec["priority"] = "P" + (dec.priority + 1).astype(str)
        lab = pd.Series(labels, index=range(len(labels)))
        dec["candidate_plan"] = dec.day.map(lab)
        dec = dec.assign(policy_id=pid, scenario_id=scen.scenario_id, episode=episode)
    return m, daily, dec, pd.Series(labels).value_counts().to_dict()


def cvar(x, alpha=0.9):
    x = np.sort(np.asarray(x))
    k = max(1, int(np.ceil((1 - alpha) * len(x))))
    return float(x[-k:].mean())


def summarise(ep: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (pid, sc), g in ep.groupby(["policy_id", "scenario_id"]):
        n = len(g)
        m, s = g.total_cost.mean(), g.total_cost.std(ddof=1)
        h = stats.t.ppf(0.975, n - 1) * s / np.sqrt(n)
        rows.append(dict(policy_id=pid, scenario_id=sc, n_episodes=n, mean_cost=m, std_cost=s, ci95_low=m - h,
                         ci95_high=m + h, cvar90_cost=cvar(g.total_cost, 0.9), mean_sla=g.sla_compliance.mean(),
                         mean_backlog=g.avg_backlog.mean(), mean_overdue=g.avg_overdue_backlog.mean(),
                         mean_resolution_days=g.avg_resolution_days.mean(), mean_travel_cost=g.travel_cost.mean(),
                         mean_imbalance=g.workload_imbalance.mean()))
    out = pd.DataFrame(rows)
    best_base = out[out.policy_id != "P5_ADP"].groupby("scenario_id").mean_cost.min()
    out["improvement_vs_best_baseline"] = 1 - out.mean_cost / out.scenario_id.map(best_base)
    return out


def paired_tests(ep: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for sc, g in ep.groupby("scenario_id"):
        piv = g.pivot(index="episode", columns="policy_id", values="total_cost")
        base = [p for p in piv.columns if p != "P5_ADP"]
        if "P5_ADP" not in piv:
            continue
        best = piv[base].mean().idxmin()
        d = piv["P5_ADP"] - piv[best]
        n = len(d)
        h = stats.t.ppf(0.975, n - 1) * d.std(ddof=1) / np.sqrt(n)
        w = stats.wilcoxon(d) if np.any(d != 0) else None
        rows.append(dict(scenario_id=sc, best_baseline=best, mean_diff=d.mean(), ci95_low=d.mean() - h,
                         ci95_high=d.mean() + h, rel_diff=d.mean() / piv[best].mean(),
                         share_episodes_adp_better=float((d < 0).mean()),
                         wilcoxon_p=float(w.pvalue) if w is not None else np.nan))
    return pd.DataFrame(rows)


def run_all(workers: int = 4):
    OUT.mkdir(parents=True, exist_ok=True)
    techs = load_techs()
    wf = what_if_radio_fes(techs)
    jobs = []
    for sc in SCENARIOS:
        for e, seed in enumerate(TEST_SEEDS[:N_TEST]):
            for pid in POLICIES:
                jobs.append((pid, sc, seed, e, "base", e == 0))
    for e, seed in enumerate(TEST_SEEDS[:N_TEST]):
        for pid in ("P3_PRIORITY", "P5_ADP"):
            jobs.append((pid, wf, seed, e, "base", False))
    sens = []
    for wk in SENSITIVITY:
        if wk == "base":
            continue
        for e, seed in enumerate(TEST_SEEDS[:20]):
            for pid in POLICIES:
                sens.append((pid, "S1_normal", seed, e, wk, False))
    with mp.get_context("fork").Pool(workers, initializer=_init) as pool:
        res = pool.map(_run, jobs, chunksize=2)
        res_s = pool.map(_run, sens, chunksize=2)
    ep = pd.DataFrame([r[0] for r in res])
    daily = pd.concat([r[1] for r in res], ignore_index=True)
    dec = pd.concat([r[2] for r in res if r[2] is not None], ignore_index=True)
    labels = pd.DataFrame([dict(policy_id=r[0]["policy_id"], scenario_id=r[0]["scenario_id"], **r[3])
                           for r in res if r[0]["policy_id"] in ("P4_MYOPIC", "P5_ADP")]).fillna(0)
    labels.groupby(["policy_id", "scenario_id"]).sum().to_csv(C.TAB / "policy_candidate_choices.csv")
    ep_sens = pd.DataFrame([r[0] for r in res_s])

    main_ep = ep[ep.scenario_id.isin(SCENARIOS)]
    summ = summarise(main_ep)
    tests = paired_tests(main_ep)
    wf_ep = pd.concat([ep[ep.scenario_id == wf.scenario_id],
                       main_ep[(main_ep.scenario_id == "S1_normal") & main_ep.policy_id.isin(["P3_PRIORITY", "P5_ADP"])]])
    wf_sum = wf_ep.groupby(["scenario_id", "policy_id"])[["total_cost", "sla_compliance", "avg_backlog",
                                                           "travel_cost", "late_cost"]].mean()
    sens_sum = ep_sens.groupby(["weights", "policy_id"]).total_cost.mean().unstack()
    sens_rank = sens_sum.rank(axis=1)

    # ---- tables pour la base (schéma sim) ------------------------------------
    scen_rows = [dict(scenario_id=s.scenario_id, scenario_name=s.name, hypothesis=s.hypothesis,
                      arrival_mult=s.arrival_mult, absence_p=s.absence_p if s.absence_p is not None else _absence(),
                      duration_mult=s.duration_mult, duration_cv_mult=s.duration_cv_mult,
                      urgent_share_mult=s.urgent_share_mult, scenario_order=s.order)
                 for s in list(SCENARIOS.values()) + [wf]]
    pd.DataFrame(scen_rows).to_csv(OUT / "dim_scenario.csv", index=False)
    pd.DataFrame([dict(policy_id=k, policy_name=v[0], decision_rule=v[1], policy_order=i + 1)
                  for i, (k, v) in enumerate(POLICY_INFO.items())]).to_csv(OUT / "dim_policy.csv", index=False)
    fd = daily[["policy_id", "scenario_id", "episode", "day", "backlog", "urgent_backlog", "overdue_backlog",
                "near_deadline", "available_techs", "arrivals", "completed", "utilisation", "cost_total",
                "cost_late", "cost_backlog", "cost_travel", "cost_overtime", "cost_rework"]].round(3)
    fd.to_csv(OUT / "fact_daily_state.csv", index=False)
    dec[["policy_id", "scenario_id", "episode", "day", "job_id", "technician_id", "activity_id", "priority",
         "job_region", "tech_region", "slack_days", "planned_hours", "candidate_plan"]].to_csv(
        OUT / "fact_decision.csv", index=False)
    er = ep.assign(split="test")[["policy_id", "scenario_id", "episode", "split", "total_cost", "discounted_cost",
                                  "sla_compliance", "avg_backlog", "avg_overdue_backlog", "avg_resolution_days",
                                  "travel_cost", "overtime_cost", "late_cost", "backlog_cost", "rework_cost",
                                  "workload_imbalance", "urgent_sla"]].round(4)
    er.to_csv(OUT / "fact_episode_result.csv", index=False)
    summ.round(4).to_csv(OUT / "fact_policy_metrics.csv", index=False)
    # ---- rapports ---------------------------------------------------------------
    summ.round(4).to_csv(C.TAB / "policy_metrics_test.csv", index=False)
    t_out = tests.round(4)
    t_out["wilcoxon_p"] = tests.wilcoxon_p.map(lambda v: float(f"{v:.3g}"))
    t_out.to_csv(C.TAB / "policy_paired_tests_adp_vs_best_baseline.csv", index=False)
    wf_sum.round(2).to_csv(C.TAB / "what_if_radio_fes.csv")
    sens_sum.round(0).to_csv(C.TAB / "cost_weight_sensitivity.csv")
    sens_rank.to_csv(C.TAB / "cost_weight_sensitivity_rank.csv")
    figures(summ, daily, tests, wf_sum, ep)
    out = dict(summary=summ.round(4).to_dict(orient="records"), tests=t_out.to_dict(orient="records"),
               what_if=wf_sum.reset_index().round(2).to_dict(orient="records"),
               sensitivity=sens_sum.round(0).reset_index().to_dict(orient="records"), what_if_tech=wf.extra_skill)
    json.dump(out, open(C.TAB / "policy_evaluation_summary.json", "w"), ensure_ascii=False, indent=1, default=str)
    return summ, tests, wf_sum, sens_sum


def _absence():
    return round(load_params()["absence_p"], 4)


def figures(summ, daily, tests, wf_sum, ep):
    from ..plots import SERIES, TEXT2, plt, save
    names = {k: v[0] for k, v in POLICY_INFO.items()}
    order = POLICIES
    col = {p: SERIES[i] for i, p in enumerate(order)}
    scen = list(SCENARIOS)
    # 12. coût moyen + IC 95 % par scénario
    fig, ax = plt.subplots(figsize=(10, 4.2))
    x = np.arange(len(scen))
    for i, p in enumerate(order):
        s = summ[summ.policy_id == p].set_index("scenario_id").reindex(scen)
        xx = x + (i - 2) * 0.15
        ax.errorbar(xx, s.mean_cost / 1e6, yerr=[(s.mean_cost - s.ci95_low) / 1e6, (s.ci95_high - s.mean_cost) / 1e6],
                    fmt="o", ms=6, color=col[p], label=names[p], capsize=0, lw=2)
    ax.set_xticks(x, [SCENARIOS[s].name for s in scen])
    ax.set_ylabel("coût opérationnel sur 60 jours (M MAD)")
    ax.set_title("Coût moyen par politique et scénario (40 épisodes de test, IC 95 %)")
    ax.legend(ncol=5, loc="upper left", fontsize=8)
    save(fig, C.FIG / "12_cout_politiques_scenarios.png")
    # 13. trajectoires de backlog (scénario normal)
    fig, ax = plt.subplots(figsize=(10, 3.8))
    d = daily[daily.scenario_id == "S1_normal"].groupby(["policy_id", "day"]).backlog.mean().unstack(0)
    for p in order:
        ax.plot(d.index, d[p], color=col[p], label=names[p])
    ax.set_xlabel("jour ouvré")
    ax.set_ylabel("interventions ouvertes")
    ax.set_title("Backlog moyen par jour — scénario normal (moyenne de 40 épisodes)")
    ax.legend(ncol=5, loc="upper left", fontsize=8)
    save(fig, C.FIG / "13_trajectoires_backlog.png")
    # 14. SLA vs coût (scénario normal et combiné)
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=False)
    for ax, sc in zip(axes, ["S1_normal", "S6_combine"]):
        s = summ[summ.scenario_id == sc].set_index("policy_id")
        for p in order:
            ax.scatter(s.loc[p, "mean_sla"], s.loc[p, "mean_cost"] / 1e6, s=60, color=col[p], zorder=3)
            ax.annotate(names[p], (s.loc[p, "mean_sla"], s.loc[p, "mean_cost"] / 1e6), xytext=(6, 4),
                        textcoords="offset points", fontsize=8, color=TEXT2)
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.set_xlabel("taux de respect du SLA")
        ax.set_ylabel("coût moyen (M MAD)")
        ax.set_title(f"SLA vs coût — {SCENARIOS[sc].name}")
    save(fig, C.FIG / "14_sla_vs_cout.png")
    # 15. amélioration de l'ADP vs meilleure référence, IC 95 % apparié
    fig, ax = plt.subplots(figsize=(8, 3.6))
    t = tests.set_index("scenario_id").reindex(scen)
    yy = np.arange(len(t))
    ax.hlines(yy, t.ci95_low / 1e3, t.ci95_high / 1e3, color=SERIES[0], lw=2)
    ax.scatter(t.mean_diff / 1e3, yy, color=SERIES[0], s=40, zorder=3)
    for i, (m, b, r) in enumerate(zip(t.mean_diff, t.best_baseline, t.rel_diff)):
        ax.text(t.ci95_high.iloc[i] / 1e3 + 8, i, f"{r:+.1%} vs {names[b]}", va="center", fontsize=8, color=TEXT2)
    ax.axvline(0, color=TEXT2, ls="--", lw=1)
    ax.set_yticks(yy, [SCENARIOS[s].name for s in scen])
    ax.set_xlabel("différence de coût ADP − meilleure référence (k MAD, IC 95 % apparié)")
    ax.set_title("Gain de la politique MDP–ADP par scénario")
    save(fig, C.FIG / "15_gain_adp.png")
    # 16. CVaR
    fig, ax = plt.subplots(figsize=(10, 3.8))
    for i, p in enumerate(order):
        s = summ[summ.policy_id == p].set_index("scenario_id").reindex(scen)
        ax.bar(x + (i - 2) * 0.16, s.cvar90_cost / 1e6, width=0.15, color=col[p], label=names[p])
    ax.set_xticks(x, [SCENARIOS[s].name for s in scen])
    ax.set_ylabel("CVaR 90 % du coût (M MAD)")
    ax.set_title("Coût des 10 % d'épisodes les plus défavorables (CVaR 90 %)")
    ax.legend(ncol=5, fontsize=8, loc="upper left")
    save(fig, C.FIG / "16_cvar.png")


if __name__ == "__main__":
    s, t, w, se = run_all()
    print(s.pivot(index="policy_id", columns="scenario_id", values="mean_cost").round(-3))
    print(t.round(4).to_string())
    print(w)
    print(se)
