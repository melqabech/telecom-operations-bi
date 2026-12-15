"""Actions = plans d'affectation réalisables, et politiques de décision.

P1 FCFS, P2 EDD, P3 Priorité : règles fixes (un seul plan, renfort hors région après 3 jours).
P4 Myopic : choisit, parmi la famille de plans candidats, celui qui minimise le coût immédiat C(s,a).
P5 MDP + ADP : choisit le plan qui minimise C(s,a) + γ · V̄(S^x), V̄ approximée linéairement.
Myopic et ADP partagent exactement le même ensemble de candidats : la seule différence est
la prise en compte du coût futur.
"""
from __future__ import annotations

import itertools

import numpy as np

from ..optimization.assignment_optimizer import PlanConfig, build_plan, immediate_cost
from .state import post_decision_features

CANDIDATES = [PlanConfig(o, r, c) for o, r, c in itertools.product(
    ("priority", "edd", "urgency"), (0.0, 0.15, 0.3), ("age3", "slack1"))]


class RulePolicy:
    def __init__(self, policy_id: str, cfg: PlanConfig):
        self.policy_id, self.cfg = policy_id, cfg
        self.last_label = cfg.label

    def plan(self, sim):
        return build_plan(sim, self.cfg)


class MyopicPolicy:
    policy_id = "P4_MYOPIC"

    def __init__(self, candidates=CANDIDATES):
        self.candidates = candidates
        self.last_label = None

    def plan(self, sim):
        best = None
        for cfg in self.candidates:
            p = build_plan(sim, cfg)
            c = immediate_cost(sim, p)
            if best is None or c < best[0] - 1e-9:
                best = (c, p, cfg)
        self.last_label = best[2].label
        return best[1]


class ADPPolicy:
    """Politique gloutonne par rapport à une approximation linéaire de la valeur post-décision."""
    policy_id = "P5_ADP"

    def __init__(self, theta, mu, sd, gamma: float, candidates=CANDIDATES, epsilon: float = 0.0, rng=None,
                 base_label: str | None = None):
        self.theta, self.mu, self.sd, self.gamma = np.asarray(theta), np.asarray(mu), np.asarray(sd), gamma
        self.base_label = base_label     # si renseigné : on suit ce plan (politique de base), hors exploration
        self.candidates, self.epsilon = candidates, epsilon
        self.rng = rng or np.random.default_rng(0)
        self.last_label = None
        self.last_phi = None
        self.last_cost = None

    def value(self, phi):
        z = (phi - self.mu) / self.sd
        z[0] = 1.0
        return float(z @ self.theta)

    def plan(self, sim):
        scored = []
        for cfg in self.candidates:
            p = build_plan(sim, cfg)
            c = immediate_cost(sim, p)
            phi = post_decision_features(sim, p)
            scored.append((c + self.gamma * self.value(phi), c, phi, p, cfg))
        if self.epsilon > 0 and self.rng.random() < self.epsilon:
            pick = scored[self.rng.integers(len(scored))]
        elif self.base_label is not None:
            pick = next(x for x in scored if x[4].label == self.base_label)
        else:
            pick = min(scored, key=lambda x: x[0])
        _, self.last_cost, self.last_phi, p, cfg = pick
        self.last_label = cfg.label
        return p


def baseline_policies():
    return {
        "P1_FCFS": RulePolicy("P1_FCFS", PlanConfig("fcfs", 0.0, "age3")),
        "P2_EDD": RulePolicy("P2_EDD", PlanConfig("edd", 0.0, "age3")),
        "P3_PRIORITY": RulePolicy("P3_PRIORITY", PlanConfig("priority", 0.0, "age3")),
        "P4_MYOPIC": MyopicPolicy(),
    }


POLICY_INFO = {
    "P1_FCFS": ("FCFS", "Première intervention reçue, première traitée"),
    "P2_EDD": ("Earliest Deadline First", "Priorité aux échéances les plus proches"),
    "P3_PRIORITY": ("Priority Based", "Priorité P1 > P2 > P3 > P4 puis ancienneté (règle historique du bloc A)"),
    "P4_MYOPIC": ("Myopic Optimization", "Plan candidat minimisant le coût immédiat du jour"),
    "P5_ADP": ("MDP + ADP", "Plan candidat minimisant coût immédiat + γ x valeur future approximée"),
}
