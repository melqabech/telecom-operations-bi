"""Paramètres globaux du projet Telecom Operations Performance & BI.

Toutes les valeurs ci-dessous sont des HYPOTHÈSES DE SIMULATION documentées.
Elles ne décrivent pas l'activité réelle d'une entreprise (CIRCET ou autre).
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"              # données publiques brutes (NordicDat)
SYNTH = DATA / "synthetic"      # sorties brutes du générateur (avec défauts injectés)
PROCESSED = DATA / "processed"  # tables propres, prêtes pour SQL / Power BI
REPORTS = ROOT / "reports"
FIG = REPORTS / "figures"
TAB = REPORTS / "tables"
for _p in (RAW, SYNTH, PROCESSED, FIG, TAB):
    _p.mkdir(parents=True, exist_ok=True)

SEED = 2026

# --------------------------------------------------------------------------
# Période simulée et date d'observation (« aujourd'hui » dans le projet)
# --------------------------------------------------------------------------
START = pd.Timestamp("2025-12-01")
END = pd.Timestamp("2026-11-30")          # dernier jour de création
AS_OF = pd.Timestamp("2026-11-30 18:00")   # date d'extraction des données
WORK_START_H, WORK_END_H = 8, 17           # journée de travail 8 h - 17 h
DISPATCH_HOURS = tuple(range(8, 17))       # le dispatcheur réaffecte toutes les heures (8 h-16 h)
DISPATCH_LOOKAHEAD_H = 1.5                 # on n'engage un technicien que pour un départ dans l'heure et demie
MAX_OVERTIME_H = 2.0                       # heures sup. autorisées pour P1

# --------------------------------------------------------------------------
# Géographie : 5 régions, villes de rattachement (coordonnées approximatives)
# --------------------------------------------------------------------------
REGIONS = {
    # région: (villes [(nom, lat, lon)], poids de demande, nb techniciens)
    "Casablanca-Settat": ([("Casablanca", 33.573, -7.589), ("Settat", 33.001, -7.616),
                            ("El Jadida", 33.254, -8.507)], 0.29, 7),
    "Rabat-Salé-Kénitra": ([("Rabat", 34.020, -6.841), ("Kénitra", 34.261, -6.580),
                             ("Salé", 34.053, -6.798)], 0.22, 5),
    "Marrakech-Safi": ([("Marrakech", 31.629, -7.981), ("Safi", 32.300, -9.237),
                         ("Essaouira", 31.513, -9.770)], 0.18, 4),
    "Fès-Meknès": ([("Fès", 34.033, -5.000), ("Meknès", 33.895, -5.555),
                     ("Ifrane", 33.533, -5.110)], 0.15, 4),
    "Tanger-Tétouan-Al Hoceïma": ([("Tanger", 35.759, -5.834), ("Tétouan", 35.578, -5.368),
                                    ("Al Hoceïma", 35.247, -3.937)], 0.16, 3),
}
N_SITES = 50

SITE_TYPES = {
    # type: (probabilité, multiplicateur de complexité)
    "Macro site 4G/5G": (0.40, 1.00),
    "Small cell": (0.15, 0.85),
    "NRO fibre": (0.15, 1.15),
    "Armoire PM fibre": (0.20, 0.90),
    "POP / salle technique": (0.10, 1.25),
}

# --------------------------------------------------------------------------
# Activités (catégories d'interventions)
# --------------------------------------------------------------------------
# duration_mean (h), duration_cv, skill, rework_p, materials (MAD, moyenne),
# share (part de la demande), planned (travaux planifiés => SLA plus long)
ACTIVITIES = {
    "ACT01": dict(name="Installation d'équipements", skill="Radio", duration_mean=4.5,
                  duration_cv=0.45, rework_p=0.06, materials=2500, share=0.18, planned=True),
    "ACT02": dict(name="Maintenance préventive", skill="Énergie", duration_mean=2.2,
                  duration_cv=0.35, rework_p=0.03, materials=300, share=0.24, planned=True),
    "ACT03": dict(name="Maintenance corrective", skill="Radio", duration_mean=3.0,
                  duration_cv=0.70, rework_p=0.12, materials=900, share=0.30, planned=False),
    "ACT04": dict(name="Déploiement de fibre optique", skill="Fibre", duration_mean=6.5,
                  duration_cv=0.50, rework_p=0.08, materials=4000, share=0.14, planned=True),
    "ACT05": dict(name="Réparation ou remplacement d'équipements", skill="Transmission",
                  duration_mean=3.5, duration_cv=0.60, rework_p=0.10, materials=3200,
                  share=0.14, planned=False),
}
SKILLS = ["Radio", "Énergie", "Fibre", "Transmission"]

# Priorités : (libellé, SLA en heures calendaires, part pour activités non planifiées, part planifiées)
PRIORITIES = {
    "P1": ("Critique", 24, 0.20, 0.00),
    "P2": ("Haute", 48, 0.35, 0.15),
    "P3": ("Normale", 120, 0.35, 0.55),
    "P4": ("Basse", 240, 0.10, 0.30),
}
PLANNED_SLA_MULT = 2.0   # travaux planifiés : délai contractuel x2

# --------------------------------------------------------------------------
# Demande
# --------------------------------------------------------------------------
BASE_DAILY_ARRIVALS = 26.0            # moyenne journalière (tous jours confondus)
DOW_FACTOR = [1.15, 1.10, 1.05, 1.05, 1.00, 0.45, 0.25]   # lundi ... dimanche
MONTH_FACTOR = {12: 0.90, 1: 0.95, 2: 0.95, 3: 1.00, 4: 1.00, 5: 1.05, 6: 1.10,
                7: 1.20, 8: 1.15, 9: 1.05, 10: 1.00, 11: 0.95}  # pic estival (chaleur, trafic)

# --------------------------------------------------------------------------
# Ressources et coûts (MAD)
# --------------------------------------------------------------------------
LEVELS = {"Junior": (0.35, 1.15, 180), "Confirmé": (0.45, 1.00, 230), "Senior": (0.20, 0.88, 290)}
# niveau: (part, multiplicateur de durée, coût horaire chargé MAD)
ABSENCE_P = 0.04                 # absence imprévue journalière
TRAVEL_SPEED_KMH = 55.0
COST_PER_KM = 3.5
OVERTIME_PREMIUM = 1.5
CANCEL_P = 0.03

BACKLOG_AGE_BINS = [0, 2, 7, 14, 10_000]
BACKLOG_AGE_LABELS = ["0-2 j", "3-7 j", "8-14 j", "> 14 j"]

N_JOBS = int(os.environ.get("TOB_N_JOBS", "0"))  # 0 = taille complète

# Simulateur dynamique : amplitude de la journée technicien (8 h-17 h), déplacements compris
SIM_DAY_HOURS = 9.0
