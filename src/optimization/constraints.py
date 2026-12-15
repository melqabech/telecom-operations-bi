"""Contraintes de réalisabilité d'un plan d'affectation (plan Extension §8 ter.3).

* une intervention est affectée à au plus un technicien ;
* le technicien possède la compétence requise et n'est pas absent ;
* la capacité journalière planifiée (trajet + durée estimée) est respectée, la dernière
  intervention pouvant déborder sur le lendemain si elle commence avec au moins 1 h restante ;
* les déplacements hors région ne sont autorisés que selon la règle de la politique
  (trajet aller plafonné à 5 h, donc réalisable dans la journée).
"""
from __future__ import annotations

from .. import config as _cfg
WORK_H = _cfg.SIM_DAY_HOURS


def check_plan(sim, plan: dict, tol: float = 1e-6) -> list[str]:
    errors = []
    seen = set()
    for k, jobs in plan.items():
        tech = sim.techs[k]
        if tech.absent and jobs:
            errors.append(f"{tech.tid} absent mais affecté")
        cap = WORK_H - (sim.need_hours(tech.carry, tech) if tech.carry is not None else 0.0)
        load = 0.0
        last_need = 0.0
        loc = tech.loc
        for j in jobs:
            if id(j) in seen:
                errors.append(f"intervention {j.jid} affectée deux fois")
            seen.add(id(j))
            if j.skill not in tech.skills:
                errors.append(f"{tech.tid} n'a pas la compétence de {j.jid}")
            last_need = sim.need_hours(j, tech, loc)
            loc = j.region
            load += last_need
        # la dernière intervention peut déborder si elle commence avec >= 1 h restante
        if load - last_need > max(cap, 0.0) - 1.0 + tol and load > max(cap, 0.0) + tol:
            errors.append(f"{tech.tid} surchargé ({load:.1f} h > {cap:.1f} h)")
    return errors
