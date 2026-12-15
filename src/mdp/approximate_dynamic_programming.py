"""Approximate Dynamic Programming : itération de politique approchée avec une
approximation linéaire de la valeur de l'état post-décision.

    V̄(S^x) = θ' φ(S^x)          (φ : state.post_decision_features)

    a_t = argmin_{a ∈ A(S_t)}  Ĉ(S_t, a) + γ V̄(S^x_t(a))     (A(S_t) : plans candidats réalisables)

Boucle d'apprentissage (plan Extension §8 quater.2) :
1. générer des trajectoires avec le simulateur et la politique courante (exploration ε-greedy),
   sur des scénarios d'APPRENTISSAGE (graines dédiées, mélange des 6 scénarios) ;
2. observer transitions et coûts ; cible Monte-Carlo tronquée pour chaque état post-décision :
       y_t = (c_t − Ĉ_t)/γ + Σ_{k=1..H} γ^{k−1} c_{t+k}
   de sorte que Ĉ_t + γ y_t soit le coût actualisé réalisé depuis la décision ;
3. estimer θ (données cumulées de toutes les itérations) par moindres carrés régularisés (ridge) sur variables standardisées ;
4. lisser θ_k = (1 − α) θ_{k−1} + α θ̂_k, mettre à jour la politique ;
5. évaluer chaque itération sur des scénarios de VALIDATION ; on retient (γ, itération)
   de plus faible coût moyen de validation. Les scénarios de TEST ne servent qu'à l'évaluation finale.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import time

import numpy as np
import pandas as pd

from .. import config as C
from ..simulation.scenario_generator import SCENARIOS, TRAIN_SEEDS, VALID_SEEDS
from ..simulation.simulation_engine import Simulator, load_params, load_techs
from .actions import ADPPolicy, baseline_policies
from .state import FEATURES

TRAIN_MIX = {"S1_normal": 0.35, "S2_forte_demande": 0.13, "S3_ressources_reduites": 0.13,
             "S4_complexes": 0.13, "S5_forte_urgence": 0.13, "S6_combine": 0.13}
H_TRUNC = 30
BASE_LABEL = "priority|r0|age3"     # politique de base = règle historique (P3)
_P = _T = None


def _init():
    global _P, _T
    _P, _T = load_params(), load_techs()


def _scenario_for(seed: int) -> str:
    rng = np.random.default_rng(seed)
    keys = list(TRAIN_MIX)
    return keys[rng.choice(len(keys), p=np.array(list(TRAIN_MIX.values())))]


def _episode_samples(args):
    """Simule un épisode d'apprentissage et renvoie (φ, cible) pour chaque jour."""
    seed, theta, mu, sd, gamma, eps, base = args
    sc = SCENARIOS[_scenario_for(seed)]
    sim = Simulator(_P, _T, sc, seed)
    pol = ADPPolicy(theta, mu, sd, gamma, epsilon=eps, rng=np.random.default_rng(seed + 1), base_label=base)
    rec = []

    def cb(s, plan, p):
        if p is pol:
            rec.append((s.day, pol.last_phi.copy(), pol.last_cost))
    warm = baseline_policies()["P3_PRIORITY"]
    sim.run(pol, warmup_policy=warm, callback=cb)
    costs = np.array([r["cost_total"] for r in sim.log])
    X, y = [], []
    for day, phi, chat in rec:
        if day + H_TRUNC >= len(costs):
            continue
        fut = costs[day + 1: day + 1 + H_TRUNC]
        target = (costs[day] - chat) / gamma + float(np.sum(gamma ** np.arange(len(fut)) * fut))
        X.append(phi)
        y.append(target)
    return np.array(X), np.array(y)


def _evaluate(args):
    seed, sc_id, theta, mu, sd, gamma = args
    sim = Simulator(_P, _T, SCENARIOS[sc_id], seed)
    pol = ADPPolicy(theta, mu, sd, gamma)
    m = sim.run(pol, warmup_policy=baseline_policies()["P3_PRIORITY"])
    return m["total_cost"]


def fit_ridge(X, y, lam=10.0):
    mu = X.mean(0)
    sd = X.std(0)
    sd[sd < 1e-9] = 1.0
    Z = (X - mu) / sd
    Z[:, 0] = 1.0
    A = Z.T @ Z + lam * np.eye(Z.shape[1])
    A[0, 0] -= lam
    theta = np.linalg.solve(A, Z.T @ y)
    pred = Z @ theta
    r2 = 1 - np.sum((y - pred) ** 2) / np.sum((y - y.mean()) ** 2)
    return theta, mu, sd, r2


def train(gammas=(0.8, 0.9, 0.95), iterations: int = 4, episodes: int = 24, eps: float = 0.20,
          alpha: float = 0.5, n_valid: int = 18, workers: int = 4, verbose: bool = True, base_first: bool = False):
    history = []
    best = None
    valid_jobs = [(VALID_SEEDS[i], list(SCENARIOS)[i % 6]) for i in range(n_valid)]
    seed_ptr = 0
    with mp.get_context("fork").Pool(workers, initializer=_init) as pool:
        for gamma in gammas:
            k = len(FEATURES)
            theta, mu, sd = np.zeros(k), np.zeros(k), np.ones(k)   # θ = 0 : politique myopique au départ
            Xall, yall = [], []
            for it in range(1, iterations + 1):
                t0 = time.time()
                seeds = TRAIN_SEEDS[seed_ptr: seed_ptr + episodes]
                seed_ptr += episodes
                # itération 1 : θ = 0, donc politique myopique (+ exploration) ; option base_first :
                # partir de la règle Priorité. Itérations suivantes : politique ADP courante.
                base = BASE_LABEL if (base_first and it == 1) else None
                res = pool.map(_episode_samples, [(s, theta, mu, sd, gamma, eps, base) for s in seeds])
                X = np.vstack([r[0] for r in res])
                y = np.concatenate([r[1] for r in res])
                Xall.append(X)
                yall.append(y)
                # toutes les itérations : la diversité des états visités (y compris sous la politique
                # myopique initiale) évite que l'approximation n'extrapole hors de son domaine
                Xf, yf = np.vstack(Xall), np.concatenate(yall)
                th_new, mu_new, sd_new, r2 = fit_ridge(Xf, yf)
                if it == 1:
                    theta, mu, sd = th_new, mu_new, sd_new
                else:
                    # lissage dans l'espace des variables d'origine
                    raw_old = _to_raw(theta, mu, sd)
                    raw_new = _to_raw(th_new, mu_new, sd_new)
                    raw = (1 - alpha) * raw_old + alpha * raw_new
                    mu, sd = mu_new, sd_new
                    theta = _from_raw(raw, mu, sd)
                vc = pool.map(_evaluate, [(s, sc, theta, mu, sd, gamma) for s, sc in valid_jobs])
                row = dict(gamma=gamma, iteration=it, n_samples=len(yf), r2_train=round(r2, 4),
                           valid_mean_cost=float(np.mean(vc)), valid_std_cost=float(np.std(vc)),
                           seconds=round(time.time() - t0, 1))
                row.update({f"theta_{n}": float(v) for n, v in zip(FEATURES, _to_raw(theta, mu, sd))})
                history.append(row)
                if verbose:
                    print({k_: row[k_] for k_ in ("gamma", "iteration", "r2_train", "valid_mean_cost", "seconds")},
                          flush=True)
                if best is None or row["valid_mean_cost"] < best["valid_mean_cost"]:
                    best = dict(gamma=gamma, iteration=it, theta=theta.tolist(), mu=mu.tolist(), sd=sd.tolist(),
                                valid_mean_cost=row["valid_mean_cost"])
    hist = pd.DataFrame(history)
    hist.to_csv(C.TAB / "adp_training_history.csv", index=False)
    json.dump(best, open(C.ROOT / "models" / "adp_value_function.json", "w"), indent=1)
    return best, hist


def _to_raw(theta, mu, sd):
    """θ sur variables standardisées -> coefficients sur variables d'origine (constante incluse)."""
    raw = np.array(theta, dtype=float) / sd
    raw[0] = theta[0] - np.sum((theta[1:] * mu[1:]) / sd[1:])
    return raw


def _from_raw(raw, mu, sd):
    theta = raw * sd
    theta[0] = raw[0] + np.sum(raw[1:] * mu[1:])
    return theta


def load_value_function():
    return json.load(open(C.ROOT / "models" / "adp_value_function.json"))


if __name__ == "__main__":
    (C.ROOT / "models").mkdir(exist_ok=True)
    b, h = train()
    print(b["gamma"], b["iteration"], b["valid_mean_cost"])
