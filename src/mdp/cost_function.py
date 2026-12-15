"""Fonction de coût du MDP (hypothèses explicites, en MAD).

C_t = C_retard + C_backlog + C_déplacement + C_heures_sup + C_reprise

* retard : pénalité unique au franchissement de l'échéance (breach) + pénalité par jour
  de dépassement, pondérées par la priorité ;
* backlog : coût de détention par intervention ouverte et par jour ;
* déplacement : temps (coût horaire chargé) + kilomètres ;
* heures supplémentaires : coût horaire x 1,5 ;
* reprise : coût fixe par reprise déclenchée (hors coût de la nouvelle intervention).

Les pondérations sont des hypothèses ; leur sensibilité est testée dans
policy_evaluation.sensitivity_analysis().
"""
from __future__ import annotations

from dataclasses import dataclass, field

PRIOS = ["P1", "P2", "P3", "P4"]


@dataclass(frozen=True)
class CostWeights:
    breach: tuple = (3000.0, 1500.0, 600.0, 300.0)       # P1..P4, une fois
    late_per_day: tuple = (1000.0, 500.0, 200.0, 100.0)  # P1..P4, par jour ouvré de retard
    holding_per_day: float = 30.0
    hourly_cost: float = 230.0
    cost_per_km: float = 3.5
    overtime_premium: float = 1.5
    rework_fixed: float = 1200.0
    label: str = "base"


BASE = CostWeights()
SENSITIVITY = {
    "base": BASE,
    "retards_x2": CostWeights(breach=tuple(2 * x for x in BASE.breach),
                              late_per_day=tuple(2 * x for x in BASE.late_per_day), label="retards_x2"),
    "retards_x0.5": CostWeights(breach=tuple(0.5 * x for x in BASE.breach),
                                late_per_day=tuple(0.5 * x for x in BASE.late_per_day), label="retards_x0.5"),
    "deplacements_x2": CostWeights(hourly_cost=230.0, cost_per_km=7.0, label="deplacements_x2"),
}
