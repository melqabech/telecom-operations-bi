"""Orchestration complète du projet Telecom Operations Performance & BI (+ extension MDP–ADP).

Usage :
    python run_pipeline.py                  # tout, de la génération au tableau de bord
    python run_pipeline.py --list           # liste des étapes
    python run_pipeline.py --from adp       # reprendre à partir d'une étape
    python run_pipeline.py --only qos_prep qos_analysis
    python run_pipeline.py --skip-db        # sans PostgreSQL (les CSV suffisent pour Power BI)

Connexion PostgreSQL : variable d'environnement TOB_PG_DSN
(ex. postgresql://postgres:motdepasse@localhost:5432/telecom_operations_db).
Les étapes adp et policies sont les plus longues (plusieurs dizaines de minutes sur 4 CPU) ; les autres prennent quelques minutes.
"""
from __future__ import annotations

import argparse
import importlib
import sys
import time

STEPS = [
    ("generate", "src.data_generation", "Données synthétiques (bloc A) + défauts injectés", False),
    ("clean", "src.data_cleaning", "Nettoyage + rapport de qualité", False),
    ("features", "src.feature_engineering", "Tables de faits / dimensions", False),
    ("qos_prep", "src.qos.nordicdat_processing", "Téléchargement + préparation NordicDat (bloc B)", False),
    ("calibrate", "src.simulation.transition_model", "Calibrage du simulateur sur l'historique", False),
    ("dp_small", "src.mdp.dynamic_programming", "VI / PI exacts sur petite instance", False),
    ("adp", "src.mdp.approximate_dynamic_programming", "Apprentissage ADP (graines TRAIN/VALID)", False),
    ("policies", "src.mdp.policy_evaluation", "Évaluation des politiques (graines TEST), robustesse, what-if", False),
    ("db_load", "src.database_loader", "Chargement PostgreSQL (staging, core, analytics, qos, sim)", True),
    ("sql", "src.sql_analysis", "Requêtes analytiques SQL -> reports/tables/sql_*.csv", True),
    ("analysis", "src.operational_analysis", "Analyse des retards, modèles, recommandations", False),
    ("qos_analysis", "src.qos.qos_analysis", "Analyse QoS 5G / LTE", False),
    ("powerbi", "tools.build_powerbi", "Kit Power BI (TMDL, Power Query, DAX)", False),
    ("dashboard", "tools.build_dashboard", "Aperçu web du tableau de bord (dashboard/telecom_bi_dashboard.html)", False),
    ("reporting", "src.reporting.run", "Automatisation des reportings : rapports hebdo + mensuel (Excel, HTML, PDF, e-mail de test)", False),
    ("notebooks", "tools.build_notebooks", "Notebooks 01-05 (construits et exécutés)", False),
    ("reports", "tools.build_reports", "Rapports PDF (pandoc + Chrome headless)", False),
    ("presentation", "tools.build_presentation", "Présentation PDF", False),
]


def run_module(mod: str):
    m = importlib.import_module(mod)
    if hasattr(m, "main"):
        return m.main([]) if mod == "src.reporting.run" else m.main()
    if hasattr(m, "train"):            # ADP
        from pathlib import Path
        (Path(__file__).parent / "models").mkdir(exist_ok=True)
        return m.train()
    if hasattr(m, "run_all"):          # évaluation des politiques
        return m.run_all()
    if hasattr(m, "calibrate"):
        return m.calibrate()
    raise RuntimeError(f"pas de point d'entrée dans {mod}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="start")
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--skip-db", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    names = [s[0] for s in STEPS]
    if a.list:
        for n, _, d, db in STEPS:
            print(f"{n:13s} {d}{'  [PostgreSQL]' if db else ''}")
        return
    sel = STEPS
    if a.start:
        sel = STEPS[names.index(a.start):]
    if a.only:
        unknown = set(a.only) - set(names)
        if unknown:
            sys.exit(f"étapes inconnues : {sorted(unknown)}")
        sel = [s for s in STEPS if s[0] in a.only]
    if a.skip_db:
        sel = [s for s in sel if not s[3]]
    t_all = time.time()
    for n, mod, desc, _ in sel:
        print(f"\n=== [{n}] {desc}", flush=True)
        t0 = time.time()
        run_module(mod)
        print(f"--- [{n}] terminé en {time.time() - t0:.0f} s", flush=True)
    print(f"\nPipeline terminé en {(time.time() - t_all) / 60:.1f} min")


if __name__ == "__main__":
    main()
