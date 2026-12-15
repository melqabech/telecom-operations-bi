"""Représentation de l'état et caractéristiques φ de l'état post-décision.

État complet S_t (plan Extension §8 ter.2) : liste des interventions en attente (priorité,
compétence, région, échéance, travail estimé), interventions en cours, techniciens
disponibles et leurs compétences, jour de la semaine.

État agrégé (pour l'approximation de la valeur) : on calcule les caractéristiques
φ(S^x_t) de l'état POST-DÉCISION (après le plan, avant les aléas de la journée) :
ce qui reste en attente, sa pénalité potentielle, la tension compétence x région,
la capacité laissée libre pour les urgences et la demande attendue.
Contrôle de l'agrégation : deux états de même φ peuvent différer (échéances fines,
localisation) ; on garde donc des caractéristiques par échéance et la tension maximale
compétence x région, et on vérifie la qualité de l'approximation sur la petite instance
résolue exactement (dynamic_programming.py).
"""
from __future__ import annotations

import numpy as np

FEATURES = ["const", "backlog_n", "overdue_pen", "due_tomorrow_pen", "due_2_3_pen", "work_days",
            "work_days_sq", "bottleneck", "free_capacity", "radio_reserve_min", "expected_arrivals",
            "carry_hours"]
from .. import config as _cfg
WORK_H = _cfg.SIM_DAY_HOURS


def post_decision_features(sim, plan: dict) -> np.ndarray:
    t = sim.day
    w = sim.w
    planned = {id(j) for jobs in plan.values() for j in jobs}
    rem = [j for j in sim.backlog if id(j) not in planned]
    pen_over = pen_due1 = pen_due23 = 0.0
    work = 0.0
    need = {}
    for j in rem:
        s = j.deadline - (t + 1)           # échéance vue depuis demain
        rate = w.late_per_day[j.prio] + (0.0 if j.breached else w.breach[j.prio])
        if s < 0:
            pen_over += rate
        elif s == 0:
            pen_due1 += rate
        elif s <= 2:
            pen_due23 += rate
        h = j.remaining if j.remaining is not None else j.est
        work += h
        need[(j.region, j.skill)] = need.get((j.region, j.skill), 0.0) + h
    avail = [k for k in sim.techs if not k.absent]
    cap_total = max(1.0, WORK_H * len(sim.techs))
    bott = 0.0
    for key, h in need.items():
        bott = max(bott, h / max(sim.skilled_capacity[key], WORK_H * 0.5))
    # capacité libre après le plan
    used = {k.idx: (sim.need_hours(k.carry, k) if k.carry is not None else 0.0) for k in avail}
    for k, jobs in plan.items():
        loc = sim.techs[k].loc
        for j in jobs:
            used[k] = used.get(k, 0.0) + sim.need_hours(j, sim.techs[k], loc)
            loc = j.region
    free = sum(max(0.0, WORK_H - used.get(k.idx, 0.0)) for k in avail)
    radio_free = []
    for r in range(sim.R):
        radio_free.append(min(WORK_H, sum(max(0.0, WORK_H - used.get(k.idx, 0.0))
                                          for k in sim.by_region_skill[(r, 0)] if not k.absent)))
    carry = sum(sim.need_hours(k.carry, k) for k in avail if k.carry is not None)
    wd = work / cap_total
    return np.array([1.0, len(rem) / 100.0, pen_over / 1e4, pen_due1 / 1e4, pen_due23 / 1e4, wd, wd * wd,
                     bott, free / cap_total, min(radio_free) / WORK_H,
                     sim.expected_arrivals(t + 1) / 35.0, carry / cap_total])
