# Telecom Operations Performance & Dynamic Decision Support

Ce projet construit une chaîne complète de **pilotage des interventions télécoms terrain**. Il couvre la génération et le nettoyage des données, une base PostgreSQL, un modèle Power BI (Power Query, DAX), l'analyse statistique des retards et un **module d'aide à la décision dynamique** fondé sur un processus de décision markovien (MDP) et l'Approximate Dynamic Programming (ADP).

> **Nature des données.** Les interventions (bloc A) sont **synthétiques**. Elles sont générées par simulation jour par jour : 12 mois, 5 régions marocaines, 50 sites, 23 techniciens. Elles ne décrivent ni CIRCET ni aucune autre entreprise. Les résultats MDP sont des **résultats expérimentaux de simulation**. Les mesures de qualité réseau (bloc B) sont réelles et publiques : NordicDat, Finlande, Suède et Norvège, Zenodo 10964584, CC-BY-4.0. Elles forment un bloc **indépendant** des interventions.

## Résultats clés

| | |
|---|---|
| **Descriptif** | 9 337 interventions, SLA de 85,7 %, backlog de 92 interventions au 30/11/2026, résolution moyenne de 88 h, 11 % de reprises |
| **Diagnostic** | L'attente avant affectation représente 82 % du délai total, mais ce chiffre inclut les travaux planifiés, dont l'attente est voulue (1,4 % de retards). Sur les interventions non planifiées en retard, elle pèse 71 % du délai. Fès-Meknès a **un seul technicien Radio pour 866 interventions Radio par an** : SLA P2 de 45 %, odds ratio de retard de 3,8. Les P1 du week-end respectent le SLA dans 10 % des cas |
| **Prédictif** | XGBoost sur l'information disponible à la création : PR-AUC test 0,87, contre 0,60 pour la logistique (découpage temporel) |
| **Prescriptif** | La politique MDP–ADP réduit le coût simulé de **6,6 % à 14,4 %** par rapport à la meilleure règle de référence, sur 6 scénarios (IC appariés excluant 0). Elle a la CVaR 90 % la plus basse partout |
| **What-if** | Former un technicien Radio à Fès réduit le coût de 12,8 % et porte le SLA de 88 à 93 % |
| **Contrôle MDP** | Sur une petite instance de 735 états, VI et PI donnent la même politique optimale. L'ADP est à + 5,5 % de l'optimum, le myope à + 108 % |
| **Qualité réseau** | 5G NSA contre LTE : DL médian de 72 contre 24 Mbit/s, latence médiane de 55 contre 103 ms, rapport ajusté de 2,65 (IC de 1,43 à 4,89) |

Voir `reports/final_report.pdf` (synthèse) et `reports/mdp_methodology.pdf` (formulation, algorithme, protocole, limites).

## Architecture

```
src/data_generation.py ─► data/synthetic/raw_*.csv (défauts injectés)
src/data_cleaning.py ───► data/processed/interventions_clean.csv + rapport qualité
src/feature_engineering.py ► fact_interventions, fact_backlog_snapshot, fact_technician_daily, dim_*
src/qos/ ───────────────► NordicDat : préparation + analyse 5G/LTE
src/simulation/ ────────► calibrage, scénarios S1–S6, moteur de simulation (1 période = 1 jour ouvré)
src/optimization/ ──────► plans d'affectation réalisables + contrôle des contraintes
src/mdp/ ───────────────► état, actions, coûts, VI/PI exacts, ADP, évaluation des politiques
src/database_loader.py ─► PostgreSQL : staging, core, analytics (11 vues), qos, sim
src/sql_analysis.py ────► 18 requêtes analytiques (sql/analytical_queries.sql)
src/operational_analysis.py ► logit, RF/XGBoost, importance, recommandations
tools/build_powerbi.py ─► modèle TMDL, Power Query, 61 mesures DAX
tools/build_dashboard.py ► aperçu web interactif des 5 pages (dashboard/telecom_bi_dashboard.html)
src/reporting/ ─────────► automatisation des reportings : contrôle qualité, KPI à date, alertes, Excel/HTML/PDF, e-mail
```

```
├── data/            synthetic/ (exports bruts), processed/ (tables propres + simulation/), raw/ (NordicDat, téléchargé)
├── sql/             create_tables, views, analytical_queries, data_loading, qos_*, sim_views
├── src/             pipeline Python (voir ci-dessus)
├── models/          fonction de valeur ADP retenue, modèle de la petite instance
├── notebooks/       01 exploration · 02 qualité · 03 analyse opérationnelle · 04 expériences MDP · 05 QoS
├── dashboard/       Telecom_Operations.pbix (rapport Power BI, 5 pages), captures/, telecom_bi_dashboard.html (aperçu web)
├── powerbi/         semantic_model_*.tmdl, power_query/, dax_measures.dax, measures_catalog.csv, theme, BUILD_GUIDE.md
├── config/          reporting.yaml (destinataires, seuils d'alerte, contrôle qualité)
├── scripts/         run_reporting.sh (cron), run_reporting.bat (Planificateur Windows)
├── reports/         rapports .md/.pdf, presentation.pdf, figures/, tables/, automated/ (rapports produits automatiquement)
├── tests/           test_pipeline.py, test_reporting.py
└── run_pipeline.py
```

## Lancer le projet

```bash
python -m venv .venv && source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt

# PostgreSQL (facultatif : sans base, utilisez --skip-db et la version CSV du modèle Power BI)
createdb telecom_operations_db
export TOB_PG_DSN="postgresql://postgres:motdepasse@localhost:5432/telecom_operations_db"

python run_pipeline.py --list        # les 17 étapes
python run_pipeline.py               # tout ; adp et policies sont les étapes longues (dizaines de minutes sur 4 CPU)
python run_pipeline.py --skip-db     # sans PostgreSQL
python run_pipeline.py --from analysis   # reprendre à une étape
pytest -q tests                      # 12 tests
python run_pipeline.py --only notebooks reports presentation   # notebooks, PDF
```

Les sorties sont déjà fournies : `data/processed/`, `reports/`, `models/` et `dashboard/Telecom_Operations.pbix`. Il n'est donc pas nécessaire de tout relancer pour consulter les résultats ou monter le rapport Power BI. Seules les données brutes NordicDat (`data/raw/`) ne sont pas incluses : l'étape `qos_prep` les télécharge depuis Zenodo.

## Power BI

Le rapport est livré dans **`dashboard/Telecom_Operations.pbix`** (source CSV). Après l'ouverture, pointez le paramètre `DataFolder` vers votre dossier `data\processed`, puis actualisez. Pour reconstruire le modèle (par exemple sur PostgreSQL), suivez `powerbi/BUILD_GUIDE.md` : collez `semantic_model_*_v2.tmdl` dans la vue TMDL, renseignez la source, puis actualisez.

Le modèle comporte 16 tables et 20 relations, dont des dates de rôle activées par `USERELATIONSHIP`. Il contient 61 mesures documentées. Le rapport compte 5 pages :

1. Vue d'ensemble
2. Performance opérationnelle
3. Sites et équipes
4. Qualité réseau
5. Décision dynamique


`dashboard/telecom_bi_dashboard.html` donne un aperçu interactif des mêmes pages, avec filtres. Il s'ouvre dans un navigateur, sans Power BI.

### Aperçu du rapport Power BI

| | |
|---|---|
| ![Vue d'ensemble](dashboard/captures/01_vue_ensemble.png)<br>**1. Vue d'ensemble** : KPI, SLA par région, flux mensuels, backlog quotidien | ![Performance opérationnelle](dashboard/captures/02_performance_operationnelle.png)<br>**2. Performance opérationnelle** : SLA région × priorité, tranches de retard, décomposition du délai |
| ![Sites et équipes](dashboard/captures/03_sites_equipes.png)<br>**3. Sites et équipes** : carte des sites, matrice des équipes, productivité des techniciens | ![Qualité réseau](dashboard/captures/04_qualite_reseau.png)<br>**4. Qualité réseau** : NordicDat, 5G NSA vs LTE (bloc indépendant) |
| ![Décision dynamique](dashboard/captures/05_decision_dynamique.png)<br>**5. Décision dynamique** : comparaison des politiques FCFS / EDD / Priorité / Myopic / MDP + ADP (simulation) | |

## Automatisation des reportings

Le module `src/reporting/` produit et diffuse les rapports **sans intervention manuelle**, chaque lundi pour la semaine écoulée et chaque début de mois :

1. **Contrôle qualité avant diffusion.** Il vérifie la fraîcheur des données, les doublons, la cohérence des dates et les clés étrangères. En cas d'échec, le rapport n'est adressé qu'à l'équipe data.
2. **KPI calculés « à date ».** Un rapport régénéré plus tard donne les mêmes chiffres. Chaque KPI est comparé à la période précédente.
3. **Alertes.** 9 règles, dont les seuils se règlent dans `config/reporting.yaml`. Chacune propose une action et désigne un responsable.
4. **Sorties.**
   - Un classeur Excel de 10 onglets avec graphiques natifs, dont l'onglet « À traiter », la liste des interventions en retard.
   - Une synthèse HTML qui sert de corps d'e-mail.
   - Un PDF.
5. **Diffusion.** Un e-mail par destinataire (direction, planification, responsables régionaux). En mode test, il est écrit en `.eml` ; l'envoi SMTP réel demande `--send`.
6. **Traçabilité.** Un journal des exécutions, l'historique des KPI et des alertes (CSV ou schéma PostgreSQL `reporting`) et un manifeste avec les empreintes des fichiers.

```bash
python -m src.reporting.run                                   # dernière semaine et dernier mois complets
python -m src.reporting.run --frequency monthly --backfill 2025-12-01 2026-11-30
scripts/run_reporting.sh weekly                               # appelé par cron (ou run_reporting.bat sous Windows)
```

![Synthèse hebdomadaire envoyée par e-mail](reports/figures/20_reporting_email.png)

Le détail est dans `reports/automatisation_reportings.pdf`. Des exemples produits sont dans `reports/automated/` : 12 mois et 13 semaines.

## Choix méthodologiques

- **Qualité des données.** 12 types de défauts sont injectés puis détectés sans lire la liste d'injection. Chaque correction est tracée dans `dq_flags`, et les contrôles SQL donnent 0 anomalie.
- **Reproductibilité.** Les vues SQL utilisent une date d'extraction fixe (`analytics.v_as_of`) plutôt que `CURRENT_TIMESTAMP`.
- **Modèles prédictifs.** Le découpage est **temporel**. La régularisation (L1, L2, elastic-net) et les hyperparamètres sont choisis sur la validation, et le test n'est utilisé qu'une fois.
- **MDP.** La méthode est d'abord validée sur une instance résolue exactement, puis passée à l'échelle :
  - état post-décision et approximation linéaire de la valeur ;
  - nombres aléatoires communs entre politiques ;
  - graines TRAIN, VALID et TEST disjointes ;
  - comparaison avec la **meilleure** référence de chaque scénario.
- **Transparence.** L'ADP retenue correspond à une étape d'amélioration de politique. Les itérations suivantes oscillaient en validation, ce qui est documenté. Son gain en régime normal vient surtout d'une baisse des renforts inter-régions, au prix d'un SLA un peu plus bas. Cet arbitrage est explicite et dépend des pondérations, dont la sensibilité est testée.

## Limites

Le simulateur est calibré sur des données elles-mêmes synthétiques : les gains mesurés sont internes au simulateur. Les pondérations de coût sont des hypothèses. NordicDat ne compte que 29 trajets et des opérateurs anonymisés.

## Présentation pour un CV

**Telecom Operations Performance & Dynamic Decision Support**

- Développement d'un pipeline ETL avec Python et conception d'une base PostgreSQL pour l'exploitation de données opérationnelles télécom.
- Conception de tableaux de bord Power BI et d'indicateurs DAX pour le suivi des interventions, des SLA, du backlog et de la performance des équipes.
- Modélisation d'un problème d'affectation dynamique des interventions sous incertitude à l'aide d'un processus de décision markovien (MDP).
- Développement d'un environnement de simulation stochastique et d'une approche d'Approximate Dynamic Programming pour l'évaluation des politiques d'affectation.
- Comparaison des stratégies décisionnelles selon leur coût opérationnel, leur respect des SLA et leur robustesse face aux variations de la demande et des ressources.
- Automatisation des reportings hebdomadaires et mensuels (Python) : contrôle qualité avant diffusion, KPI à date, alertes paramétrables, classeurs Excel et synthèses envoyées par e-mail, planification et traçabilité.

## Sources et licences

- NordicDat : Miekkala, T., Pyykönen, P., Drainakis, G. (2024), *NordicDat*, Zenodo, doi:10.5281/zenodo.10964584, CC-BY-4.0.
- Toutes les autres données sont générées par `src/data_generation.py` (graine 2026).
