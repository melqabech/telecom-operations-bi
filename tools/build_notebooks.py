"""Construit et exécute les notebooks d'exploration (lecture des sorties du pipeline)."""
from __future__ import annotations

from pathlib import Path

import nbformat as nbf
from nbconvert.preprocessors import ExecutePreprocessor

ROOT = Path(__file__).resolve().parents[1]
NB = ROOT / "notebooks"

SETUP = """import sys, json
from pathlib import Path
ROOT = Path.cwd().parent if Path.cwd().name == 'notebooks' else Path.cwd()
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from IPython.display import Image, display
from src import config as C
pd.set_option('display.max_columns', 60); pd.set_option('display.width', 160)
TAB, FIG, P = C.TAB, C.FIG, C.PROCESSED"""

NOTEBOOKS = {
    "01_data_exploration": [
        ("md", "# 01 — Exploration des données opérationnelles (bloc A, synthétique)\n\n"
               "Données **simulées** jour par jour (12 mois, 5 régions marocaines, 50 sites, 23 techniciens). "
               "Elles servent à démontrer une méthode ; elles ne décrivent aucune entreprise réelle."),
        ("code", SETUP),
        ("code", "f = pd.read_csv(P / 'fact_interventions.csv', parse_dates=['created_at','completed_at','sla_deadline'])\n"
                 "sites = pd.read_csv(P / 'dim_site.csv'); techs = pd.read_csv(P / 'dim_technician.csv')\n"
                 "print(f.shape); f.head()"),
        ("code", "f.status.value_counts().to_frame('n')"),
        ("code", "f.merge(sites[['site_id','region']], on='site_id').groupby('region').agg(\n"
                 "    interventions=('intervention_id','size'), part_p1=('priority', lambda s: (s=='P1').mean()),\n"
                 "    duree_moy_h=('actual_duration','mean'), resolution_moy_h=('resolution_h','mean')).round(3)"),
        ("code", "techs.groupby(['region','skill_primary']).size().unstack(fill_value=0)"),
        ("md", "La région Fès-Meknès ne compte qu'un technicien de compétence Radio principale : c'est la "
               "piste que l'analyse et le what-if de l'extension MDP suivent."),
        ("code", "display(Image(FIG / '01_flux_mensuels.png')); display(Image(FIG / '02_backlog_quotidien.png'))"),
        ("code", "f[['assignment_delay_h','wait_before_start_h','execution_elapsed_h','resolution_h','lateness_h']].describe().round(1)"),
    ],
    "02_data_quality": [
        ("md", "# 02 — Qualité des données\n\nDéfauts injectés volontairement dans l'export brut, puis détectés et "
               "corrigés par `src/data_cleaning.py`. Chaque correction est tracée dans `dq_flags`."),
        ("code", SETUP),
        ("code", "inj = pd.read_csv(TAB / 'injected_defects.csv', index_col=0)\n"
                 "rep = pd.read_csv(TAB / 'data_quality_report.csv', index_col=0)\ninj"),
        ("code", "rep"),
        ("code", "fl = pd.read_csv(TAB / 'data_quality_flags.csv'); fl.head(20)"),
        ("code", "pd.read_csv(TAB / 'sql_R_controle_qualite_sql.csv')"),
        ("md", "Tous les contrôles SQL de cohérence renvoient 0 après chargement dans PostgreSQL."),
    ],
    "03_operational_analysis": [
        ("md", "# 03 — Analyse des retards et de la performance opérationnelle"),
        ("code", SETUP),
        ("code", "s = json.load(open(TAB / 'operational_analysis_summary.json'))\n"
                 "pd.DataFrame(s['predictive'])"),
        ("code", "for n in ['03_sla_region_priorite','04_decomposition_delai','05_p1_moment_creation',\n"
                 "          '06_couverture_competences','07_reprises_niveau','08_retard_charge']:\n"
                 "    display(Image(FIG / f'{n}.png'))"),
        ("md", "## Régression logistique (odds ratios)\nModèle A : informations disponibles à la création. "
               "Modèle B : ajoute le délai d'affectation (diagnostic, pas utilisable en prévision)."),
        ("code", "pd.read_csv(TAB / 'logit_A_info_creation.csv').round(3)"),
        ("code", "display(Image(FIG / '10_logit_odds_ratios.png')); display(Image(FIG / '09_importance_permutation.png'))"),
        ("code", "pd.read_csv(TAB / 'recommendations.csv')"),
    ],
    "04_mdp_experiments": [
        ("md", "# 04 — Extension MDP–ADP : expériences\n\nSimulateur calibré sur l'historique synthétique, "
               "graines TRAIN / VALID / TEST disjointes, nombres aléatoires communs entre politiques."),
        ("code", SETUP),
        ("code", "pd.read_csv(TAB / 'dp_small_instance_policies.csv')"),
        ("code", "display(Image(FIG / '11_dp_petite_instance.png'))"),
        ("code", "pd.read_csv(TAB / 'adp_training_history.csv')"),
        ("code", "m = pd.read_csv(TAB / 'policy_metrics_test.csv')\n"
                 "m.pivot(index='policy_id', columns='scenario_id', values='mean_cost').div(1e6).round(3)"),
        ("code", "pd.read_csv(TAB / 'policy_paired_tests_adp_vs_best_baseline.csv').round(4)"),
        ("code", "for n in ['12_cout_politiques_scenarios','13_trajectoires_backlog','14_sla_vs_cout','15_gain_adp','16_cvar']:\n"
                 "    display(Image(FIG / f'{n}.png'))"),
        ("code", "display(pd.read_csv(TAB / 'cost_weight_sensitivity_rank.csv')); pd.read_csv(TAB / 'what_if_radio_fes.csv')"),
    ],
    "05_qos_nordicdat": [
        ("md", "# 05 — Qualité réseau (bloc B, NordicDat)\n\nMesures réelles de drive-tests en Finlande, Suède et "
               "Norvège (Miekkala, Pyykönen, Drainakis 2024, CC-BY-4.0). Bloc **indépendant** des interventions simulées."),
        ("code", SETUP),
        ("code", "pd.read_csv(TAB / 'qos_data_quality.csv')"),
        ("code", "pd.read_csv(TAB / 'qos_kpi_by_technology.csv')"),
        ("code", "pd.read_csv(TAB / 'qos_kpi_by_operator.csv')"),
        ("code", "json.load(open(TAB / 'qos_summary.json'))"),
        ("code", "for n in ['17_qos_distributions','18_qos_sinr','19_qos_carte']:\n    display(Image(FIG / f'{n}.png'))"),
    ],
}


def main():
    NB.mkdir(exist_ok=True)
    for name, cells in NOTEBOOKS.items():
        nb = nbf.v4.new_notebook()
        nb.cells = [nbf.v4.new_markdown_cell(c) if k == "md" else nbf.v4.new_code_cell(c) for k, c in cells]
        nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
        ExecutePreprocessor(timeout=600, kernel_name="python3").preprocess(nb, {"metadata": {"path": str(NB)}})
        nbf.write(nb, NB / f"{name}.ipynb")
        print("ok", name)


if __name__ == "__main__":
    main()
