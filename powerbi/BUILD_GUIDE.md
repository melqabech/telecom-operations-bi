# Guide de construction du rapport Power BI

**Le rapport terminé est livré : `Telecom_Operations.pbix`** (5 pages, 55 visuels, alimenté par les CSV de `data/processed/`). Il a été assemblé dans Power BI Desktop à partir du modèle TMDL `semantic_model_csv_v2.tmdl`. Ouvrez-le, puis, si nécessaire, modifiez le paramètre `DataFolder` (*Accueil → Transformer les données → Modifier les paramètres*) pour qu'il pointe vers votre copie de `data\processed`, et actualisez.

Ce guide explique comment reconstruire le modèle et les pages à partir des scripts, par exemple pour passer à la source PostgreSQL.

Le modèle sémantique est fourni au format **TMDL** (Tabular Model Definition Language), que Power BI Desktop sait appliquer directement. Les versions `_v2` corrigent l'écriture des expressions DAX sur plusieurs lignes (blocs entre triples apostrophes inverses) : ce sont celles à coller dans la vue TMDL.

Un aperçu fidèle des 5 pages, avec les mêmes indicateurs et des filtres, est disponible dans `dashboard/telecom_bi_dashboard.html`. Il sert de maquette.

| Fichier | Rôle |
|---|---|
| `Telecom_Operations.pbix` | **Rapport Power BI terminé** (5 pages, source CSV) |
| `semantic_model_csv_v2.tmdl`, `semantic_model_postgresql_v2.tmdl` | Versions corrigées des scripts TMDL, à utiliser dans la vue TMDL |
| `semantic_model_postgresql.tmdl` | Modèle complet (16 tables, 20 relations, 61 mesures) alimenté par PostgreSQL |
| `semantic_model_csv.tmdl` | Même modèle alimenté par les CSV de `data/processed/` (aucune base nécessaire) |
| `power_query/*.pq` | Requêtes M de chaque table (versions PostgreSQL et `_csv`), lisibles séparément |
| `dax_measures.dax` | Les 61 mesures DAX, commentées, regroupées par dossier |
| `measures_catalog.csv` | Catalogue des mesures : table, nom, dossier, format, définition métier |
| `theme_telecom.json` | Thème de couleurs (palette identique aux figures et à l'aperçu HTML) |

## 1. Prérequis

- Power BI Desktop **version de juin 2025 ou ultérieure**. La vue TMDL est disponible de série depuis 2025. Dans une version antérieure, activez-la dans *Fichier → Options → Fonctionnalités en préversion → Vue TMDL*.
- **Option A, PostgreSQL** : la base `telecom_operations_db` doit être chargée par `python run_pipeline.py` (étapes `db_load` et `sql`). Power BI Desktop intègre le pilote Npgsql. Si une erreur de pilote apparaît, installez Npgsql 4.0.x.
- **Option B, CSV** : le dossier `data/processed/` livré dans le projet suffit.

## 2. Créer le modèle (5 minutes)

1. Ouvrez Power BI Desktop et créez un rapport vide.
2. Passez dans la **vue TMDL**, l'icône `</>` dans la barre de gauche.
3. Ouvrez `semantic_model_csv_v2.tmdl` ou `semantic_model_postgresql_v2.tmdl` dans un éditeur de texte, copiez **tout** son contenu et collez-le dans l'éditeur TMDL. Le script commence par `createOrReplace`.
4. Cliquez sur **Appliquer**. Les tables, relations et mesures apparaissent dans le volet Données.
5. Renseignez les paramètres dans *Accueil → Transformer les données → Modifier les paramètres* :
   - CSV : `DataFolder`, le chemin absolu de `data/processed`, par exemple `C:\Telecom_Operations_Performance_BI\data\processed`, sans barre finale ;
   - PostgreSQL : `PG_Server` (`localhost` ou `hôte:port`) et `PG_Database` (`telecom_operations_db`).
6. Cliquez sur **Actualiser**. PostgreSQL demande ses identifiants une fois : choisissez *Base de données*, avec l'utilisateur et le mot de passe.
7. Appliquez le thème : *Affichage → Thèmes → Parcourir les thèmes → `theme_telecom.json`*.

## 3. Ce que contient le modèle

**Schéma en étoile.**

- **Faits opérationnels** : `Fact_Interventions` (une ligne par intervention), `Fact_Backlog_Snapshot` (site × jour) et `Fact_Technician_Daily` (technicien × jour).
- **Dimensions** : `Dim_Date`, `Dim_Site`, `Dim_Technician`, `Dim_Activity`, `Dim_Priority` et `Dim_Status`.
- **Extension** : `Fact_Episode_Result`, `Fact_Policy_Metrics`, `Fact_Daily_State` et `Fact_Decision`, reliées à `Dim_Policy` et `Dim_Scenario`.
- **Bloc indépendant** : `Fact_QoS` (NordicDat), volontairement **sans relation** avec les interventions.

**Dates de rôle.**

- `Fact_Interventions[created_date]` → `Dim_Date[date]` est la relation active.
- `completed_date` et `deadline_date` sont des relations **inactives**. Les mesures les activent avec `USERELATIONSHIP` : `Cloturees (date de cloture)` compte les clôtures au mois de clôture, et les mesures SLA filtrent sur le mois d'échéance.
- `Dim_Date` est marquée comme table de dates.

**Colonnes ajoutées dans Power Query.**

- `Fact_Interventions[Tranche Retard]` : à l'heure, moins de 24 h, de 1 à 3 j, plus de 3 j.
- `Dim_Site[Region Courte]` : nom court de la région, pour des axes lisibles.

**Mesures**, rangées en 8 dossiers d'affichage :

1. Volume
2. Délais
3. SLA
4. Qualité
5. Backlog
6. Productivité
7. Politiques
8. QoS

Les plus utilisées sont :

| Mesure | Définition |
|---|---|
| `Total Interventions` | Nombre d'interventions créées dans le contexte de filtre |
| `Taux de Cloture` | Clôturées / (créées − annulées) |
| `Backlog Actuel`, `Overdue Backlog Actuel` | Interventions ouvertes, et ouvertes échues, à la date d'extraction |
| `Taux Respect SLA` | Respectées / (clôturées + ouvertes échues), selon le mois d'échéance |
| `Duree Moyenne Resolution (h)` | Création → clôture, interventions clôturées |
| `Rework Rate` | Interventions clôturées ayant déclenché une reprise |
| `Charge par Technicien` | Backlog de fin de période / techniciens des régions filtrées |
| `Taux Utilisation` | Heures travaillées / capacité des jours disponibles |
| `Cout Moyen Politique`, `CVaR 90 Cout` | Coût moyen et moyenne des 10 % pires épisodes de test |
| `Improvement vs Best Baseline` | Gain relatif de la politique sélectionnée par rapport à la meilleure référence du scénario |

## 4. Les 5 pages à construire

Format de page 16:9. Placez un bandeau de filtres en haut de chaque page opérationnelle : `Dim_Date[month_label]` en segment *Entre*, `Dim_Site[region]`, `Dim_Activity[activity_name]` et `Dim_Priority[priority]`. Synchronisez ces segments sur les pages 1 à 3 (*Affichage → Synchroniser les segments*).

### Page 1 : Vue d'ensemble

| Visuel | Champs |
|---|---|
| 6 cartes | `Total Interventions`, `Taux de Cloture`, `Backlog Actuel`, `Overdue Backlog Actuel`, `Taux Respect SLA`, `Duree Moyenne Resolution (h)` |
| Courbes | Axe `Dim_Date[month_label]` ; valeurs `Nouveaux Ordres` et `Cloturees (date de cloture)` |
| Courbe | Axe `Dim_Date[date]` ; valeurs `Backlog Moyen Quotidien` et `Backlog en Retard Fin de Periode` |
| Barres horizontales | Axe `Dim_Site[region]` ; valeur `Taux Respect SLA` ; tri croissant |
| Barres horizontales | Axe `Dim_Activity[category]` ; valeur `Total Interventions` |

Mise en forme conditionnelle de `Taux Respect SLA` dans les barres (*Couleurs des barres → fx → Règles*) : en dessous de 0,80, couleur `#990f3d` ; sinon `#0d7680`.

### Page 2 : Performance opérationnelle

| Visuel | Champs |
|---|---|
| Matrice | Lignes `Dim_Site[region]` ; colonnes `Dim_Priority[priority]` ; valeur `Taux Respect SLA`, avec une échelle de couleurs d'arrière-plan à 3 couleurs (0,45 → 0,75 → 1) |
| Histogramme empilé | Axe `Dim_Activity[activity_name]` ; valeurs `Temps Moyen Affectation (h)`, `Temps Moyen Avant Intervention (h)` et `Duree Moyenne Intervention (h)` (décomposition du délai) |
| Histogramme groupé | Axe `Dim_Site[Region Courte]` ; légende `Dim_Priority[priority]` ; valeur `Interventions en Retard` |
| Barres empilées 100 % | Axe `Dim_Priority[priority]` ; légende `Fact_Interventions[Tranche Retard]` |
| Barres | Axe `Fact_Interventions[backlog_age_bucket]` ; valeur `Backlog Actuel` |

### Page 3 : Sites et équipes

| Visuel | Champs |
|---|---|
| Carte (Azure Maps ou Carte) | Latitude et longitude `Dim_Site` ; taille `Total Interventions` ; couleur `Taux Respect SLA` (dégradé) ; info-bulle `Dim_Site[site_name]` et `Interventions en Retard` |
| Tableau | `Dim_Site[site_id]`, `region`, `site_type`, `Total Interventions`, `Interventions en Retard`, `Taux Respect SLA`, `Rework Rate` ; filtre visuel *N premiers = 12* sur `Interventions en Retard` |
| Matrice | Lignes `Dim_Technician[team]` ; valeurs `Interventions Cloturees`, `Taux Respect SLA`, `Rework Rate`, `Duree Moyenne Resolution (h)`, `Taux Utilisation`, `Heures Supplementaires` |
| Tableau | `Dim_Technician[technician_id]`, `team`, `level`, `Interventions par Jour Disponible`, `Rework Rate` |

La carte utilise des coordonnées **simulées** autour des villes. Indiquez-le dans le sous-titre du visuel.

### Page 4 : Qualité réseau (NordicDat, bloc indépendant)

N'utilisez pas les segments des pages 1 à 3, puisque cette table n'a aucune relation avec elles. Ajoutez des segments `Fact_QoS[technology]` et `Fact_QoS[operator_label]`.

| Visuel | Champs |
|---|---|
| Cartes | `Debit DL Median (Mbit/s)`, `Debit UL Median (Mbit/s)`, `Latence Mediane (ms)`, `SINR Moyen (dB)`, `Part Sans Service`, `Mesures` |
| Histogramme groupé | Axe `Fact_QoS[sinr_class]` ; légende `technology` ; valeur `Debit DL Median (Mbit/s)` |
| Histogramme groupé | Axe `Fact_QoS[speed_class]` ; légende `technology` ; valeur `Latence Mediane (ms)` |
| Carte | Latitude et longitude `Fact_QoS` ; couleur `Debit DL Median (Mbit/s)` |
| Tableau | `operator_label`, `technology`, `Mesures`, `Debit DL Median (Mbit/s)`, `Latence Mediane (ms)`, `Part Sans Service` |

Ajoutez une zone de texte : « Mesures réelles NordicDat (Finlande, Suède, Norvège), Zenodo 10964584, CC-BY-4.0. Aucun lien avec les interventions simulées. »

### Page 5 : Décision dynamique (extension MDP–ADP)

Ajoutez des segments `Dim_Scenario[scenario_name]` (sélection unique, S1 par défaut) et `Dim_Policy[policy_name]`.

| Visuel | Champs |
|---|---|
| Cartes | `Cout Moyen Politique` (filtre de visuel : P5_ADP), `Improvement vs Best Baseline`, `SLA Compliance by Policy`, `Backlog Moyen Politique`, `CVaR 90 Cout` |
| Histogramme groupé | Axe `Dim_Scenario[scenario_name]` ; légende `Dim_Policy[policy_name]` ; valeur `Cout Moyen Politique` |
| Courbes | Axe `Fact_Daily_State[day]` ; légende `Dim_Policy[policy_name]` ; valeur `Backlog Simule Moyen` |
| Nuage de points | X `Cout Moyen Politique` ; Y `SLA Compliance by Policy` ; légende `Dim_Policy[policy_name]` ; détails `Dim_Scenario[scenario_name]` |
| Histogramme empilé | Axe `Dim_Policy[policy_name]` ; valeurs `late_cost`, `travel_cost`, `backlog_cost`, `overtime_cost` et `rework_cost` de `Fact_Episode_Result` (moyenne) |
| Tableau | `Fact_Policy_Metrics` : politique, `mean_cost`, `ci95_low`, `ci95_high`, `cvar90_cost`, `mean_sla`, `mean_backlog`, `mean_travel_cost` |

Ajoutez une zone de texte : « Résultats expérimentaux de simulation (graines de test). Ce ne sont pas des performances observées. »

## 5. Dépannage

| Symptôme | Correctif |
|---|---|
| L'application TMDL échoue sur une ligne `formatString` | Supprimez la ligne fautive, puis appliquez à nouveau. Le format pourra être remis dans le volet Propriétés |
| Erreur `DataFolder` ou fichier introuvable | Le chemin doit pointer vers `data\processed`, sans barre finale. Les tables de simulation sont lues dans `data\processed\simulation` |
| Dates lues comme du texte (version CSV) | Les requêtes forcent la culture `en-US` pour les nombres et les dates ISO. Vérifiez l'étape `Types` de la requête |
| Relation inactive affichée en pointillés | C'est voulu : elle est utilisée par `USERELATIONSHIP` dans les mesures |
| Pilote PostgreSQL manquant | Installez Npgsql 4.0.x, ou utilisez la version CSV |

Le rapport livré `powerbi/Telecom_Operations.pbix` a été construit de cette façon.
