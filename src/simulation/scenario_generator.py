"""Scénarios stochastiques et graines de simulation (apprentissage / validation / test)."""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    name: str
    hypothesis: str
    arrival_mult: float = 1.0
    absence_p: float | None = None      # None = taux estimé sur l'historique
    duration_mult: float = 1.0
    duration_cv_mult: float = 1.0
    urgent_share_mult: float = 1.0      # multiplie la part des P1/P2
    extra_skill: tuple | None = None    # (technician_id, compétence ajoutée) pour les « what-if »
    order: int = 0


SCENARIOS = {
    "S1_normal": Scenario("S1_normal", "Normal", "Arrivées et ressources habituelles (paramètres estimés)", order=1),
    "S2_forte_demande": Scenario("S2_forte_demande", "Forte demande", "+25 % de nouvelles interventions",
                                 arrival_mult=1.25, order=2),
    "S3_ressources_reduites": Scenario("S3_ressources_reduites", "Ressources réduites",
                                       "Absences journalières 15 % (contre 7 %)", absence_p=0.15, order=3),
    "S4_complexes": Scenario("S4_complexes", "Interventions complexes",
                             "Durées réelles +25 %, variabilité +30 %", duration_mult=1.25,
                             duration_cv_mult=1.3, order=4),
    "S5_forte_urgence": Scenario("S5_forte_urgence", "Forte urgence", "Part des P1/P2 x 1,6",
                                 urgent_share_mult=1.6, order=5),
    "S6_combine": Scenario("S6_combine", "Scénario combiné",
                           "+15 % demande, 11 % d'absences, durées +15 %, urgences x 1,3",
                           arrival_mult=1.15, absence_p=0.11, duration_mult=1.15, duration_cv_mult=1.15,
                           urgent_share_mult=1.3, order=6),
}

# What-if issu de l'analyse BI : un technicien de Fès-Meknès formé à la compétence Radio
WHAT_IF = {
    "W1_renfort_radio_fes": None,   # complété dynamiquement (technicien choisi dans dim_technician)
}


def what_if_radio_fes(techs_df) -> Scenario:
    fes = techs_df[(techs_df.region == "Fès-Meknès") & (techs_df.skill_primary != "Radio")
                   & (techs_df.skill_secondary != "Radio")]
    tid = fes.sort_values("technician_id").technician_id.iloc[0]
    return replace(SCENARIOS["S1_normal"], scenario_id="W1_renfort_radio_fes", name="What-if : renfort Radio Fès",
                   hypothesis=f"Scénario normal + compétence Radio ajoutée au technicien {tid} (Fès-Meknès)",
                   extra_skill=(tid, "Radio"), order=7)


# Graines : séparation stricte apprentissage / validation / test
TRAIN_SEEDS = list(range(1000, 3000))
VALID_SEEDS = list(range(5000, 5100))
TEST_SEEDS = list(range(9000, 9200))

WARMUP_DAYS = 10       # mise en régime avec la politique « priorité » (commune à toutes)
HORIZON_DAYS = 60      # ~ 3 mois ouvrés évalués
