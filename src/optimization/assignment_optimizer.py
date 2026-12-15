"""Générateur de plans d'affectation réalisables.

Plutôt que d'énumérer toutes les affectations x_ij (espace d'actions combinatoire),
on construit une famille de plans réalisables paramétrés (plan Extension §8 ter.3) :

* ``order``   : règle de priorisation de la file — fcfs, edd, priority, urgency
                (urgency = pénalité évitée par heure de travail, type « weighted shortest job ») ;
* ``reserve`` : part de la capacité de chaque technicien que les interventions P3/P4 ne
                peuvent pas occuper (capacité gardée pour les urgences arrivant dans la journée) ;
* ``cross``   : règle de renfort hors région — « age3 » (après 3 jours d'attente, règle
                historique), « slack1 » (si l'échéance est à 1 jour ou moins), « none ».

Chaque plan est construit par une heuristique gloutonne « best-fit » sous contraintes
(compétence, disponibilité, capacité ; la dernière intervention de la journée peut déborder
sur le lendemain si elle commence avant 16 h) ; le MDP compare ensuite leurs conséquences futures.
"""
from __future__ import annotations

from dataclasses import dataclass

from .. import config as _cfg
WORK_H = _cfg.SIM_DAY_HOURS


@dataclass(frozen=True)
class PlanConfig:
    order: str = "priority"
    reserve: float = 0.0
    cross: str = "age3"

    @property
    def label(self) -> str:
        return f"{self.order}|r{int(self.reserve * 100)}|{self.cross}"


def _sort_key(cfg: PlanConfig, sim):
    t = sim.day
    w = sim.w
    if cfg.order == "fcfs":
        return lambda j: (j.arr, j.jid)
    if cfg.order == "edd":
        return lambda j: (j.deadline, j.prio, j.arr)
    if cfg.order == "priority":
        return lambda j: (j.prio, j.arr, j.jid)
    if cfg.order == "urgency":
        def k(j):
            s = j.deadline - t
            rate = w.late_per_day[j.prio] + (w.breach[j.prio] if not j.breached else 0.0) / (max(s, 0) + 1.0)
            return (-rate / (j.est + 0.6), j.arr)
        return k
    raise ValueError(cfg.order)


START_LATEST = 1.0   # une intervention peut commencer s'il reste au moins 1 h ; elle déborde alors sur le lendemain


def _fits(cap: float, low_cap: float, need: float, low: bool) -> bool:
    """Capacité : l'intervention tient dans la journée, ou c'est la dernière de la journée
    et elle commence avec au moins START_LATEST heures restantes (débordement = job en cours).
    Les P3/P4 ne peuvent pas entamer la réserve d'urgence."""
    if low:
        if low_cap - need >= -1e-9:
            return True
        return low_cap >= START_LATEST and abs(cap - low_cap) < 1e-9   # débordement seulement sans réserve
    return cap - need >= -1e-9 or cap >= START_LATEST


def build_plan(sim, cfg: PlanConfig) -> dict:
    t = sim.day
    cap = {}
    for k in sim.techs:
        if k.absent:
            continue
        c = WORK_H - (sim.need_hours(k.carry, k) if k.carry is not None else 0.0)
        cap[k.idx] = max(0.0, c)
    low_cap = {i: (1.0 - cfg.reserve) * WORK_H - (WORK_H - c) for i, c in cap.items()}
    loc = {k.idx: k.loc for k in sim.techs}
    plan: dict[int, list] = {}
    jobs = sorted(sim.backlog, key=_sort_key(cfg, sim))
    for j in jobs:
        low = j.prio >= 2
        best, best_left = None, None
        for k in sim.by_region_skill[(j.region, j.skill)]:
            if k.idx not in cap:
                continue
            need = sim.need_hours(j, k, loc[k.idx])
            left = cap[k.idx] - need
            if not _fits(cap[k.idx], low_cap[k.idx], need, low):
                continue
            left = max(left, -0.5)                         # dernière intervention pouvant déborder
            if best is None or left < best_left:          # best-fit : on remplit d'abord les journées entamées
                best, best_left = k, left
        if best is None:
            allow = (cfg.cross == "age3" and t - j.arr >= 3) or (cfg.cross == "slack1" and j.deadline - t <= 1)
            if allow:
                best_need = None
                for k in sim.by_skill[j.skill]:
                    if k.idx not in cap or k.region == j.region:
                        continue
                    need = sim.need_hours(j, k, loc[k.idx])
                    if not _fits(cap[k.idx], low_cap[k.idx], need, low):
                        continue
                    if best is None or need < best_need:
                        best, best_need = k, need
        if best is None:
            continue
        need = sim.need_hours(j, best, loc[best.idx])
        loc[best.idx] = j.region
        if need > cap[best.idx]:            # débordement : la journée du technicien est pleine
            cap[best.idx] = 0.0
            low_cap[best.idx] = -WORK_H
        else:
            cap[best.idx] -= need
            low_cap[best.idx] -= need
        plan.setdefault(best.idx, []).append(j)
    return plan


def plan_travel_cost(sim, plan: dict) -> float:
    c = 0.0
    for k, jobs in plan.items():
        tech = sim.techs[k]
        loc = tech.loc
        for j in jobs:
            c += sim._travel_cost(j, tech, loc)[1]
            loc = j.region
    return c


def immediate_cost(sim, plan: dict) -> float:
    """Coût immédiat C(s, a) estimé au moment de la décision (durées estimées) :
    déplacements du plan + pénalités de fin de journée des interventions laissées en attente."""
    w = sim.w
    t = sim.day
    planned = {id(j) for jobs in plan.values() for j in jobs}
    c = plan_travel_cost(sim, plan)
    for j in sim.backlog:
        if id(j) in planned:
            continue
        c += w.holding_per_day
        if t > j.deadline:
            c += w.late_per_day[j.prio] + (0.0 if j.breached else w.breach[j.prio])
    return c
