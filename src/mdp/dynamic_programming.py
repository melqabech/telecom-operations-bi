"""Résolution exacte sur une petite instance (plan Extension §8 quater.1).

Instance réduite (une région, 2 techniciens, interventions unitaires) :
* état s = (u, f, l, k) : u urgences en attente (échéance aujourd'hui), f interventions normales
  « fraîches » (échéance demain), l interventions normales dues aujourd'hui ou en retard,
  k capacité du jour (0, 2 ou 4 interventions selon les absences) ;
* action a = (x_u, x_l, x_f) : nombre d'interventions de chaque classe traitées ; la capacité
  non utilisée r = k − Σx est une RÉSERVE qui sert les urgences arrivant en cours de journée ;
* aléas : urgences de la nuit A_u ~ P(0,6), urgences en journée I ~ P(0,8), demandes normales
  A_n ~ P(1,8), absences (chaque technicien absent avec p = 0,1) ;
* coûts : déplacement 200 par intervention, retard urgence 1 500 / jour, retard normal 400 / jour,
  urgence de journée non servie 1 500, détention 30 / jour, demande perdue (saturation) 3 000.

On calcule la politique optimale par Value Iteration et par Policy Iteration (même résultat
attendu), on évalue exactement les règles FCFS / EDD / Priorité / Myopic, puis on vérifie
qu'une ADP linéaire apprise par simulation approche l'optimum : c'est le banc d'essai de la
méthode utilisée sur le simulateur complet.
"""
from __future__ import annotations

import itertools
import json

import numpy as np
import pandas as pd
from scipy import stats

from .. import config as C

UMAX, FMAX, LMAX = 4, 6, 6
CAPS = (0, 2, 4)
P_ABS = 0.10
MU_U, MU_I, MU_N = 0.6, 0.8, 1.8
COST = dict(service=200.0, late_u=1500.0, late_n=400.0, intraday_miss=1500.0, hold=30.0, lost=3000.0)
GAMMA = 0.95


def _pois(mu, nmax):
    p = stats.poisson.pmf(np.arange(nmax + 1), mu)
    p[-1] += 1 - p.sum()            # masse de queue regroupée
    return p


P_U, P_I, P_N = _pois(MU_U, 8), _pois(MU_I, 8), _pois(MU_N, 10)
P_K = np.array([P_ABS ** 2, 2 * P_ABS * (1 - P_ABS), (1 - P_ABS) ** 2])

STATES = [(u, f, l, k) for u in range(UMAX + 1) for f in range(FMAX + 1) for l in range(LMAX + 1) for k in CAPS]
S_IDX = {s: i for i, s in enumerate(STATES)}
POSTS = [(u, l, f, r) for u in range(UMAX + 1) for l in range(LMAX + 1) for f in range(FMAX + 1) for r in range(5)]
P_IDX = {p: i for i, p in enumerate(POSTS)}


def actions(s):
    u, f, l, k = s
    return [(xu, xl, xf) for xu in range(min(u, k) + 1) for xl in range(min(l, k - xu) + 1)
            for xf in range(min(f, k - xu - xl) + 1)]


def post_state(s, a):
    u, f, l, k = s
    xu, xl, xf = a
    return (u - xu, l - xl, f - xf, k - xu - xl - xf)


def build_post_model():
    """Pour chaque état post-décision : coût attendu et loi de l'état suivant."""
    n_s = len(STATES)
    Pm = np.zeros((len(POSTS), n_s))
    cpost = np.zeros(len(POSTS))
    for pi, (ul, ll, fl, r) in enumerate(POSTS):
        c = COST["late_u"] * ul + COST["late_n"] * ll + COST["hold"] * (ul + ll + fl)
        miss = np.maximum(np.arange(len(P_I)) - r, 0)
        c += (COST["intraday_miss"] + COST["hold"]) * float(P_I @ miss)
        lost_exp = 0.0
        for au, pu in enumerate(P_U):
            for i_, pi_ in enumerate(P_I):
                m = max(i_ - r, 0)
                u2 = ul + au + m
                lost_u = max(0, u2 - UMAX)
                u2 = min(UMAX, u2)
                l2 = ll + fl
                lost_l = max(0, l2 - LMAX)
                l2 = min(LMAX, l2)
                for an, pn in enumerate(P_N):
                    f2 = min(FMAX, an)
                    lost_f = max(0, an - FMAX)
                    pr = pu * pi_ * pn
                    lost_exp += pr * (lost_u + lost_l + lost_f)
                    for ki, kk in enumerate(CAPS):
                        Pm[pi, S_IDX[(u2, f2, l2, kk)]] += pr * P_K[ki]
        cpost[pi] = c + COST["lost"] * lost_exp
    return Pm, cpost


def q_values(V, Pm, cpost):
    EV = Pm @ V
    Q = {}
    for si, s in enumerate(STATES):
        acts = actions(s)
        Q[si] = (acts, np.array([COST["service"] * sum(a) + cpost[P_IDX[post_state(s, a)]]
                                 + GAMMA * EV[P_IDX[post_state(s, a)]] for a in acts]))
    return Q


def value_iteration(Pm, cpost, tol=1e-6, max_iter=5000):
    V = np.zeros(len(STATES))
    hist = []
    for it in range(max_iter):
        Q = q_values(V, Pm, cpost)
        Vn = np.array([Q[i][1].min() for i in range(len(STATES))])
        delta = np.max(np.abs(Vn - V))
        hist.append(delta)
        V = Vn
        if delta < tol * (1 - GAMMA) / (2 * GAMMA):
            break
    Q = q_values(V, Pm, cpost)
    pol = {i: Q[i][0][int(np.argmin(Q[i][1]))] for i in range(len(STATES))}
    return V, pol, it + 1, hist


def policy_matrices(pol, Pm, cpost):
    n = len(STATES)
    P = np.zeros((n, n))
    c = np.zeros(n)
    for si, s in enumerate(STATES):
        a = pol[si]
        pi = P_IDX[post_state(s, a)]
        P[si] = Pm[pi]
        c[si] = COST["service"] * sum(a) + cpost[pi]
    return P, c


def evaluate_policy(pol, Pm, cpost):
    P, c = policy_matrices(pol, Pm, cpost)
    V = np.linalg.solve(np.eye(len(STATES)) - GAMMA * P, c)
    # distribution stationnaire -> coût moyen par jour
    w, vec = np.linalg.eig(P.T)
    d = np.real(vec[:, np.argmin(np.abs(w - 1))])
    d = d / d.sum()
    return V, float(d @ c), d


def policy_iteration(Pm, cpost, pol0):
    pol = dict(pol0)
    for it in range(100):
        V, _, _ = evaluate_policy(pol, Pm, cpost)
        Q = q_values(V, Pm, cpost)
        new = {}
        stable = True
        for i in range(len(STATES)):
            acts, q = Q[i]
            best = acts[int(np.argmin(q))]
            if q[acts.index(pol[i])] - q.min() > 1e-8:
                stable = False
                new[i] = best
            else:
                new[i] = pol[i]
        pol = new
        if stable:
            return V, pol, it + 1
    return V, pol, it + 1


def rule_policy(order):
    """order : liste de classes ('u', 'l', 'f') servies dans cet ordre, sans réserve."""
    pol = {}
    for si, (u, f, l, k) in enumerate(STATES):
        cap = k
        x = {"u": 0, "l": 0, "f": 0}
        avail = {"u": u, "l": l, "f": f}
        for cl in order:
            x[cl] = min(avail[cl], cap)
            cap -= x[cl]
        pol[si] = (x["u"], x["l"], x["f"])
    return pol


def myopic_policy(cpost):
    pol = {}
    for si, s in enumerate(STATES):
        acts = actions(s)
        costs = [COST["service"] * sum(a) + cpost[P_IDX[post_state(s, a)]] for a in acts]
        pol[si] = acts[int(np.argmin(costs))]
    return pol


# ----------------------------------------------------------------------------
# ADP linéaire sur la petite instance (même schéma que sur le simulateur complet)
# ----------------------------------------------------------------------------

def phi_post(p):
    ul, ll, fl, r = p
    n = ul + ll + fl
    return np.array([1.0, ul, ll, fl, r, ul * ul, ll * ll, fl * fl, ul * ll, ll * fl, (ll + fl) ** 2,
                     float(r >= 1), float(r >= 2), ll * r, n * r])


PHI = np.array([phi_post(p) for p in POSTS])


def greedy_from_theta(theta, cpost):
    vpost = PHI @ theta
    pol = {}
    for si, s in enumerate(STATES):
        acts = actions(s)
        q = [COST["service"] * sum(a) + cpost[P_IDX[post_state(s, a)]] + GAMMA * vpost[P_IDX[post_state(s, a)]]
             for a in acts]
        pol[si] = acts[int(np.argmin(q))]
    return pol


def simulate_cost(pol, Pm, cpost, steps=20000, seed=123):
    """Coût moyen par jour estimé PAR SIMULATION (sélection de l'itération ADP sans utiliser le modèle exact)."""
    rng = np.random.default_rng(seed)
    cum = np.cumsum(Pm, axis=1)
    s = S_IDX[(0, 0, 0, 4)]
    tot = 0.0
    for _ in range(steps):
        st = STATES[s]
        a = pol[s]
        p = P_IDX[post_state(st, a)]
        tot += COST["service"] * sum(a) + cpost[p]
        s = min(int(np.searchsorted(cum[p], rng.random())), len(STATES) - 1)
    return tot / steps


def adp_small(Pm, cpost, iterations=10, steps=40000, eps=0.15, H=60, seed=0):
    rng = np.random.default_rng(seed)
    theta = np.zeros(PHI.shape[1])
    cum = np.cumsum(Pm, axis=1)
    hist = []
    best = None
    for it in range(iterations):
        pol = greedy_from_theta(theta, cpost)
        s = S_IDX[(0, 0, 0, 4)]
        posts, costs = [], []
        for _ in range(steps):
            st = STATES[s]
            acts = actions(st)
            a = acts[rng.integers(len(acts))] if rng.random() < eps else pol[s]
            p = P_IDX[post_state(st, a)]
            posts.append(p)
            costs.append(COST["service"] * sum(a) + cpost[p])
            s = int(np.searchsorted(cum[p], rng.random()))
            s = min(s, len(STATES) - 1)
        costs = np.array(costs)
        # cible : valeur post-décision = Σ_{k>=1} γ^{k-1} c_{t+k}
        disc = GAMMA ** np.arange(H)
        X, y = [], []
        for t in range(len(posts) - H - 1):
            X.append(PHI[posts[t]])
            y.append(float(disc @ costs[t + 1: t + 1 + H]))
        X, y = np.array(X), np.array(y)
        th = np.linalg.lstsq(X, y, rcond=None)[0]
        theta = th if it == 0 else 0.5 * theta + 0.5 * th
        pol_it = greedy_from_theta(theta, cpost)
        sim_cost = simulate_cost(pol_it, Pm, cpost, seed=1000 + it)
        _, g, _ = evaluate_policy(pol_it, Pm, cpost)
        hist.append(dict(iteration=it + 1, simulated_cost_validation=sim_cost, exact_avg_daily_cost=g))
        if best is None or sim_cost < best[0]:
            best = (sim_cost, theta.copy())
    return best[1], pd.DataFrame(hist)


def main():
    cache = C.ROOT / "models" / "dp_small_model.npz"
    if cache.exists():
        z = np.load(cache)
        Pm, cpost = z["Pm"], z["cpost"]
    else:
        Pm, cpost = build_post_model()
        np.savez_compressed(cache, Pm=Pm, cpost=cpost)
    V_vi, pol_vi, n_vi, hist = value_iteration(Pm, cpost)
    V_pi, pol_pi, n_pi = policy_iteration(Pm, cpost, rule_policy(["u", "l", "f"]))
    same = sum(pol_vi[i] == pol_pi[i] for i in range(len(STATES)))
    s0 = S_IDX[(0, 0, 0, 4)]
    rows = []
    pols = {"Optimal (VI/PI)": pol_pi, "FCFS (l, f, u)": rule_policy(["l", "f", "u"]),
            "EDD (l, u, f)": rule_policy(["l", "u", "f"]), "Priorité (u, l, f)": rule_policy(["u", "l", "f"]),
            "Myopic": myopic_policy(cpost)}
    theta, adp_hist = adp_small(Pm, cpost)
    pols["ADP linéaire"] = greedy_from_theta(theta, cpost)
    for name, pol in pols.items():
        V, g, d = evaluate_policy(pol, Pm, cpost)
        reserve = sum(d[i] * (STATES[i][3] - sum(pol[i])) for i in range(len(STATES)))
        avg_backlog = sum(d[i] * (STATES[i][0] + STATES[i][1] + STATES[i][2]) for i in range(len(STATES)))
        rows.append(dict(policy=name, avg_daily_cost=g, V_empty_state=V[s0],
                         gap_vs_optimal=None, avg_reserved_capacity=reserve, avg_backlog=avg_backlog))
    res = pd.DataFrame(rows)
    g_opt = res.loc[0, "avg_daily_cost"]
    res["gap_vs_optimal"] = res.avg_daily_cost / g_opt - 1
    res.round(4).to_csv(C.TAB / "dp_small_instance_policies.csv", index=False)
    adp_hist.round(2).to_csv(C.TAB / "dp_small_instance_adp_history.csv", index=False)
    pd.DataFrame(dict(iteration=np.arange(1, len(hist) + 1), sup_norm_delta=hist)).to_csv(
        C.TAB / "dp_value_iteration_convergence.csv", index=False)
    # structure de la politique optimale : réserve selon le backlog normal, k = 4, u = 0
    struct = []
    for f in range(FMAX + 1):
        for l in range(LMAX + 1):
            a = pol_pi[S_IDX[(0, f, l, 4)]]
            struct.append(dict(f=f, l=l, x_l=a[1], x_f=a[2], reserve=4 - sum(a)))
    pd.DataFrame(struct).to_csv(C.TAB / "dp_optimal_policy_structure.csv", index=False)
    summary = dict(n_states=len(STATES), n_post_states=len(POSTS), vi_iterations=n_vi, pi_iterations=n_pi,
                   policies_identical_states=int(same), max_abs_value_diff=float(np.max(np.abs(V_vi - V_pi))),
                   results=res.round(4).to_dict(orient="records"))
    json.dump(summary, open(C.TAB / "dp_small_instance_summary.json", "w"), ensure_ascii=False, indent=1)
    _plot(res, struct)
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=1))
    print(res.round(3).to_string())
    return summary


def _plot(res, struct):
    from ..plots import SERIES, TEXT2, plt, save
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    ax = axes[0]
    r = res.sort_values("avg_daily_cost")
    ax.barh(r.policy, r.avg_daily_cost, color=[SERIES[2] if p == "Optimal (VI/PI)" else SERIES[0] for p in r.policy],
            height=0.6)
    for i, (v, gp) in enumerate(zip(r.avg_daily_cost, r.gap_vs_optimal)):
        ax.text(v * 1.01, i, f"{v:,.0f}  (+{gp:.1%})".replace(",", " "), va="center", color=TEXT2, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, r.avg_daily_cost.max() * 1.35)
    ax.set_title("Petite instance : coût moyen par jour (régime stationnaire)")
    ax.set_xlabel("MAD / jour")
    ax = axes[1]
    s = pd.DataFrame(struct).pivot(index="l", columns="f", values="reserve")
    from matplotlib.colors import LinearSegmentedColormap
    from ..plots import SEQ
    im = ax.imshow(s.values, origin="lower", cmap=LinearSegmentedColormap.from_list("q", SEQ), aspect="auto")
    for i in range(s.shape[0]):
        for j in range(s.shape[1]):
            ax.text(j, i, int(s.values[i, j]), ha="center", va="center", fontsize=8,
                    color="white" if s.values[i, j] >= 2 else "#191919")
    ax.set_xlabel("f : interventions normales dues demain")
    ax.set_ylabel("l : dues aujourd'hui / en retard")
    ax.set_title("Politique optimale : capacité gardée en réserve (u = 0, k = 4)")
    ax.grid(False)
    save(fig, C.FIG / "11_dp_petite_instance.png")


if __name__ == "__main__":
    main()
