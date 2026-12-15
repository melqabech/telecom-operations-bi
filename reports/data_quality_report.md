---
title: "Rapport de qualité des données"
subtitle: "Telecom Operations Performance & BI — bloc A (interventions, synthétique) et bloc B (NordicDat)"
date: "Décembre 2026"
lang: fr
---

> **Nature des données.** Le bloc A est **généré par simulation** (12 mois, du 2025-12-01 au 2026-11-30, extraction au 2026-11-30 18:00). Il ne provient d'aucune entreprise et ne décrit pas la performance réelle de CIRCET ni d'un autre opérateur. Le bloc B (NordicDat) contient des mesures réelles de drive-tests en Finlande, en Suède et en Norvège. Il reste un bloc indépendant.

# 1. Démarche

Un vrai export d'outil de ticketing comporte des défauts. Pour que l'étape de nettoyage ait quelque chose à prouver, le générateur (`src/data_generation.py`) **injecte volontairement 12 types de défauts** dans l'export brut `data/synthetic/raw_interventions.csv`. Il conserve à part la liste de ce qu'il a injecté (`reports/tables/injected_defects.csv`).

Le nettoyage (`src/data_cleaning.py`) ne lit pas cette liste. Il applique des règles explicites, compte chaque correction et la trace ligne par ligne dans la colonne `dq_flags`. Le test `tests/test_pipeline.py::test_all_injected_defects_detected` vérifie ensuite, pour chaque type, que le nombre de lignes détectées est au moins égal au nombre de lignes injectées.

# 2. Volumétrie

| Étape | Lignes |
|---|---:|
| Export brut (`raw_interventions.csv`) | 9 462 |
| Doublons exacts supprimés | − 93 |
| Versions obsolètes d'une même intervention (on garde la plus récente `updated_at`) | − 28 |
| Créations datées après l'extraction (erreur d'horloge, ligne non fiable) | − 4 |
| **Table propre (`interventions_clean.csv`)** | **9 337** |
| Lignes portant au moins un indicateur `dq_flags` | 193 |

# 3. Défauts injectés et règles de correction

| Défaut injecté | Injectés | Détectés | Règle appliquée |
|---|---:|---:|---|
| Variantes d'écriture du statut (casse, accents, espaces) | 277 | 282 | Normalisation sur 6 libellés canoniques. 282 libellés sont recodés, car certains doublons copient aussi une variante ; 0 statut inconnu |
| Doublons exacts | 93 | 93 | Suppression |
| Versions obsolètes (même identifiant, mise à jour antérieure) | 28 | 28 | Conservation de la version la plus récente |
| Date de création dans le futur | 4 | 4 | Ligne supprimée (non fiable) |
| Clôture antérieure à la création | 28 | 28 | Inversion des deux dates quand elle rétablit l'ordre (28/28), sinon suppression (0) |
| Date de clôture postérieure à l'extraction sur une intervention ouverte | 18 | 18 | Date effacée (saisie invalide) |
| Statut « ouvert » avec une date de clôture système | 28 | 28 | Statut passé à « Clôturée » (l'horodatage système fait foi) |
| « Clôturée » sans date de clôture | 37 | 37 | Imputation : début + durée réelle (37/37) |
| Durée réelle négative | 18 | 18 | Correction du signe, contrôlée contre les horodatages |
| Technicien inconnu du référentiel | 18 | 18 | Identifiant mis à vide (intervention conservée) |
| Coût manquant sur intervention clôturée | 46 | 46 | **Non imputé** : la ligne est exclue des seuls KPI de coût |
| Région de site mal orthographiée | 6 | 6 | Normalisation sur le référentiel des 5 régions |

Après nettoyage :

- valeurs manquantes sur les colonnes clés : **0** ;
- incohérences d'ordre temporel restantes (création ≤ affectation ≤ début ≤ clôture) : **0** ;
- incohérences détectées au total : **151**.

# 4. Contrôles dans PostgreSQL

La requête `R` de `sql/analytical_queries.sql` rejoue les contrôles une fois les données chargées dans la base `telecom_operations_db`. Toutes les valeurs sont nulles (`reports/tables/sql_R_controle_qualite_sql.csv`).

| Contrôle | Anomalies |
|---|---:|
| Clôturée sans date de clôture | 0 |
| Clôture avant création | 0 |
| Durée négative | 0 |
| Non clôturée avec date de clôture | 0 |
| Technicien inexistant | 0 |
| Doublons d'identifiant | 0 |
| Instantané de backlog de fin de période ≠ statut actuel | 0 |

Les contraintes `CHECK` et les clés étrangères de `sql/create_tables.sql` empêchent aussi le retour de ces défauts lors des chargements suivants.

# 5. Bloc B — NordicDat

Source : Miekkala, Pyykönen, Drainakis (2024), *NordicDat*, Zenodo 10964584, licence CC-BY-4.0.

| Contrôle | Valeur | Traitement |
|---|---:|---|
| Mesures | 91 455 | — |
| Doublons | 0 | — |
| Latence codée −1 (mesure absente) | 7 367 | Mise à manquant, pas à 0 |
| Latence > 2 s | 211 | Conservée, marquée `delay_outlier` ; les moyennes de latence sont calculées hors valeurs aberrantes, les médianes sur toutes les valeurs |
| Mesures sans service (`service_status = −1`) | 645 | Indicateur `no_service` |
| Trajets reconstitués (rupture > 5 min) | 29 | Servent de grappes pour les erreurs-types robustes |

Les débits sont fournis en kilo-octets par seconde. Ils sont convertis en Mbit/s (× 8 / 1 000).

# 6. Limites

- Le bloc A est synthétique. Le nettoyage montre une méthode : la proportion et la nature des défauts ont été choisies, pas observées.
- Les coûts manquants ne sont pas imputés. Les KPI de coût portent donc sur 99,5 % des interventions clôturées.
- L'imputation de 37 dates de clôture suppose que la durée réelle saisie est juste. Ces lignes restent repérables par le drapeau `completed_at_imputed`.
