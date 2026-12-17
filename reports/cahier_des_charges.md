---
title: "Cahier des charges"
subtitle: "Telecom Operations Performance & BI — socle BI et extension d'aide à la décision dynamique"
date: "Décembre 2026"
lang: fr
---

# 1. Contexte et objectif

Une entreprise de services d'ingénierie télécom réalise des interventions terrain sur des sites radio, fibre, énergie et transmission : installation, maintenance préventive et corrective, déploiement de fibre, réparation. Le pilotage doit répondre à quatre questions :

1. **Que s'est-il passé ?** Volumes, SLA, backlog, délais, productivité et coûts.
2. **Pourquoi ?** Facteurs associés aux retards et aux reprises.
3. **Que va-t-il se passer ?** Probabilité de retard d'une intervention dès sa création.
4. **Que faut-il décider aujourd'hui ?** Affectation des interventions aux techniciens en tenant compte de ses conséquences futures.

Ce projet est **démonstratif**. Les données d'interventions sont simulées (bloc A), et les mesures de qualité réseau proviennent d'un jeu public indépendant (bloc B, NordicDat).

# 2. Utilisateurs

| Utilisateur | Besoin | Pages |
|---|---|---|
| Direction des opérations | KPI globaux, tendance, régions en difficulté | 1 |
| Responsables régionaux et de planification | SLA par priorité, backlog, retards, décomposition des délais | 2, 3 |
| Chefs d'équipe | Performance des équipes, utilisation, reprises | 3 |
| Ingénierie réseau | Qualité de service radio (débit, latence, SINR) | 4 |
| Planification et méthodes | Choix d'une règle d'affectation et effet des renforts | 5 |

# 3. Périmètre des données

| Bloc | Contenu | Volume | Nature |
|---|---|---|---|
| A | Interventions, sites, techniciens, activités, backlog quotidien, activité journalière des techniciens | 9 337 interventions, 50 sites, 23 techniciens, 5 régions, 12 mois | Synthétique (simulation jour par jour) |
| B | Mesures de drive-test LTE / 5G NSA | 91 455 mesures, 29 trajets | Réel, public (Zenodo 10964584, CC-BY-4.0) |
| Simulation | Épisodes du simulateur MDP : états quotidiens, décisions, résultats par épisode et par politique | 1 280 épisodes de 60 jours | Résultats expérimentaux |

# 4. Définitions des indicateurs

| Indicateur | Définition retenue |
|---|---|
| Intervention échue | Intervention clôturée, ou ouverte dont l'échéance SLA est dépassée à la date d'extraction |
| Taux de respect du SLA | Clôturées avant échéance / interventions échues. Les annulées sont exclues |
| Backlog | Interventions ni clôturées ni annulées à une date donnée. Le backlog en retard est le backlog dont l'échéance est dépassée |
| Délai de résolution | Création → clôture (h), interventions clôturées |
| Délai d'affectation | Création → affectation (h). Pour les travaux planifiés, une partie est volontaire (date de démarrage prévue) |
| Taux de reprise | Interventions clôturées ayant déclenché une nouvelle intervention corrective (reprise) |
| Taux d'utilisation | Heures de travail (trajets compris) / capacité des jours disponibles (9 h) |
| Coût d'intervention | Main-d'œuvre (taux horaire par niveau) + déplacement (km) + matériel |
| SLA cible | P1 24 h · P2 48 h · P3 120 h · P4 240 h ; × 2 pour les travaux planifiés |

# 5. Exigences fonctionnelles

**F1. Génération des données.** Simuler les interventions, l'activité des techniciens et le backlog sur 12 mois, avec saisonnalité, absences, renforts inter-régions et reprises. Injecter des défauts de qualité typiques d'un export réel.

**F2. Nettoyage.** Appliquer des règles explicites, tracer chaque correction ligne par ligne (`dq_flags`) et produire un rapport de qualité chiffré.

**F3. Base de données.** PostgreSQL `telecom_operations_db`, organisée en cinq schémas :

| Schéma | Contenu |
|---|---|
| `staging` | Exports bruts |
| `core` | Tables propres, contraintes et clés |
| `analytics` | Vues KPI |
| `qos` | Mesures NordicDat |
| `sim` | Résultats de simulation |

La base comporte aussi des requêtes analytiques documentées et des contrôles de qualité en SQL.

**F4. Modèle BI.**

- Schéma en étoile, avec des dates de rôle (création, clôture, échéance).
- Mesures DAX documentées.
- Power Query compatible PostgreSQL et CSV.
- 5 pages : vue d'ensemble, performance opérationnelle, sites et équipes, qualité réseau, décision dynamique.

**F5. Analyse.**

- Décomposition des délais.
- Régression logistique avec odds ratios.
- Modèles prédictifs avec découpage temporel.
- Importance des variables.
- Recommandations sous la forme indicateur → constat → analyse → recommandation.

**F6. Qualité réseau.** Comparaison LTE / 5G NSA avec ajustement sur les conditions radio et des erreurs-types groupées par trajet.

**F7. Extension MDP–ADP.**

- Simulateur calibré sur l'historique et scénarios stochastiques.
- Formulation MDP et résolution exacte (VI / PI) sur une petite instance.
- ADP sur l'instance complète.
- Politiques de référence FCFS, EDD, Priorité et Myopic.
- Protocole train / validation / test, CVaR, sensibilité aux coûts et what-if.

**F8. Automatisation des reportings.**

- Rapports hebdomadaire et mensuel produits sans intervention manuelle, planifiés avec cron ou le Planificateur de tâches Windows.
- Contrôle qualité avant diffusion. En cas d'échec, le rapport est envoyé à l'équipe data seulement.
- KPI calculés à date et comparés à la période précédente, alertes paramétrables avec une action et un responsable.
- Sorties : classeur Excel, synthèse HTML (e-mail) et PDF.
- Diffusion par e-mail, avec un mode test sans envoi.
- Journal des exécutions et historique des KPI.

# 6. Exigences non fonctionnelles

| Exigence | Mise en œuvre |
|---|---|
| Reproductibilité | Graines fixes. Date d'extraction figée dans les vues SQL. `run_pipeline.py` rejoue tout le projet |
| Traçabilité | Indicateur `dq_flags` par ligne. Rapport des défauts injectés et des défauts détectés |
| Tests | `pytest` : nettoyage, cohérence temporelle, clés étrangères, contrôles SQL, VI = PI, contraintes des plans, graines disjointes |
| Honnêteté des résultats | Nature synthétique signalée sur chaque page et dans chaque rapport. Aucun résultat présenté comme une donnée d'entreprise. NordicDat reste un bloc indépendant |
| Portabilité | Python 3.11 ou plus, PostgreSQL 14 ou plus, Power BI Desktop. Chemin sans base de données (CSV) possible pour Power BI |

# 7. Livrables

| Livrable | Emplacement |
|---|---|
| Données synthétiques et données préparées | `data/synthetic/`, `data/processed/` |
| Pipeline Python | `src/`, `run_pipeline.py` |
| Base PostgreSQL : scripts | `sql/` |
| Modèle Power BI : TMDL, Power Query, DAX, thème, guide | `powerbi/` |
| Notebooks | `notebooks/01` à `05` |
| Rapports | `reports/` : `data_quality_report`, `mdp_methodology`, `final_report`, `automatisation_reportings`, ce cahier des charges, une présentation |
| Reporting automatisé | `src/reporting/`, `config/reporting.yaml`, `scripts/`, exemples dans `reports/automated/` |
| Tests | `tests/test_pipeline.py`, `tests/test_reporting.py` |

# 8. Hors périmètre

- Raccordement à un outil réel de ticketing ou d'ERP.
- Optimisation en temps réel pendant la journée : la règle réactive pour les P1 est fixe.
- Publication dans le service Power BI, sécurité au niveau des lignes, actualisation planifiée.
- Interprétation causale des écarts de qualité réseau entre opérateurs.
