---
title: "Automatisation des reportings"
subtitle: "Telecom Operations Performance & BI — production, contrôle et diffusion automatiques des rapports"
date: "Décembre 2026"
lang: fr
---

> Les rapports d'exemple portent sur les données **synthétiques** du projet. Les adresses de diffusion sont fictives (domaine réservé `example.com`), et aucun e-mail n'est envoyé sans configuration explicite.

# 1. Objectif

Le tableau de bord Power BI sert à **explorer** les données. Le reporting automatique sert à **pousser** l'information : chaque lundi matin et chaque début de mois, les bonnes personnes reçoivent sans intervention manuelle un rapport fiable. Ce rapport contient :

- les indicateurs clés ;
- leur évolution par rapport à la période précédente ;
- des alertes accompagnées d'une action proposée ;
- la liste des interventions à traiter.

Le module remplace la préparation manuelle d'un fichier Excel hebdomadaire : extraction, copier-coller, mise en forme, envoi.

# 2. Chaîne d'exécution

`python -m src.reporting.run` est appelé par le planificateur et déroule six étapes.

| Étape | Ce qui est fait | Module |
|---|---|---|
| 1. Chargement | CSV de `data/processed/` ou PostgreSQL (`core.*`), au choix dans `config/reporting.yaml` | `data_access.py` |
| 2. Contrôle qualité | Fraîcheur, doublons, cohérence des dates, clés étrangères, présence de l'instantané de backlog, volume par rapport à l'exécution précédente | `quality_gate.py` |
| 3. KPI à date | Période et période précédente, par région et par priorité, sites à risque, liste d'action | `kpis.py` |
| 4. Alertes | 9 règles paramétrables, chacune avec un niveau, un seuil, une action proposée et un responsable | `alerts.py` |
| 5. Sorties | Classeur Excel, synthèse HTML (corps d'e-mail) et PDF | `excel_report.py`, `html_report.py` |
| 6. Diffusion et traçabilité | E-mail avec pièces jointes, manifeste, journal des exécutions, historique des KPI et des alertes | `distribution.py`, `run.py` |

**Si le contrôle qualité bloque**, le rapport est produit quand même, pour permettre le diagnostic. Il est marqué « BLOQUÉ » et n'est adressé **qu'à l'équipe data** : les métiers ne reçoivent jamais de chiffres faux.

# 3. Calcul « à date »

Un rapport daté du dimanche 29/11 n'utilise que ce que l'on savait le 29/11 au soir.

- Le statut de chaque intervention est **reconstitué à partir des horodatages**. Une intervention clôturée le 02/12 était ouverte le 29/11.
- Une reprise n'est comptée que si l'intervention de reprise existait déjà.
- Le backlog de fin de période est recalculé, puis comparé à l'instantané quotidien. L'écart est d'au plus une intervention, parce que l'instantané est pris à 23 h 59.

Conséquence : **un rapport régénéré plus tard donne exactement les mêmes chiffres** que le jour de sa diffusion. Les exécutions sont donc rejouables (rattrapage d'une période manquée, `--backfill`). Un test le vérifie en ajoutant des interventions postérieures à la période.

# 4. Contenu des rapports

**Synthèse HTML**, utilisée comme corps de l'e-mail :

- une phrase-titre ;
- 4 indicateurs avec leur variation, en vert si elle est favorable et en rouge sinon ;
- le tableau des alertes ;
- le tableau par région.

![Synthèse hebdomadaire (semaine 48)](figures/20_reporting_email.png)

**Classeur Excel** (10 onglets) :

| Onglet | Contenu |
|---|---|
| Synthèse | 12 KPI : période, période précédente, variation (les taux en points), tendance ▲ ▼ |
| Alertes | Niveau, indicateur, périmètre, valeur, seuil, action proposée, responsable |
| Régions | KPI par région, échelle de couleurs sur le SLA, graphique en barres |
| Priorités et activités | SLA et backlog par priorité, volumes et coûts par activité |
| Sites à risque | 15 sites qui ont le plus d'interventions en retard |
| À traiter | Interventions ouvertes en retard ou depuis plus de 14 jours, triées par priorité puis par retard (filtres actifs) |
| Équipes | Heures travaillées, heures supplémentaires, utilisation |
| Backlog quotidien | Série quotidienne et graphique |
| Historique | 8 semaines ou 12 mois, avec un graphique de l'évolution du SLA |
| Contrôle qualité | Résultat de chaque contrôle avant diffusion |

**Destinataires.**

- Rapport hebdomadaire : direction des opérations, planification et les 5 responsables régionaux.
- Rapport mensuel : direction des opérations, contrôle de gestion et les responsables régionaux.
- Si l'option `regional_recipients` est désactivée, seuls les responsables des régions en alerte sont ajoutés.

# 5. Règles d'alerte (seuils dans `config/reporting.yaml`)

| Règle | Seuil par défaut | Niveau | Action proposée |
|---|---|---|---|
| SLA global | < 85 % | à surveiller | Revoir la priorisation en revue hebdomadaire |
| SLA des P1 | < 75 % | critique | Vérifier la couverture hors heures ouvrées (astreinte) |
| SLA régional | < 80 % (critique < 70 %) | selon l'écart | Renfort de compétence, réaffectation |
| Charge par technicien (backlog / techniciens de la région) | > 6 | à surveiller | Renfort inter-régions avant 72 h d'attente |
| Utilisation régionale | > 90 % | à surveiller | Lisser la charge planifiée |
| Backlog en retard | ≥ 8 (critique si + 50 % vs période précédente) | selon la hausse | Traiter la liste « À traiter » |
| Ouvertes depuis plus de 14 jours | > 0 | à surveiller | Analyser le blocage |
| Taux de reprise | > 15 % | à surveiller | Recette avant clôture, binômes |
| Sous-utilisation | < 55 % | à surveiller | Avancer le préventif |

Aucune alerte sur un taux n'est déclenchée en dessous de 15 interventions échues, pour éviter les fausses alertes sur de petits effectifs.

# 6. Planification

| Système | Commande |
|---|---|
| Linux / macOS (cron) | `0 7 * * 1 …/scripts/run_reporting.sh weekly` et `30 7 1 * * …/scripts/run_reporting.sh monthly` |
| Windows (Planificateur de tâches) | `schtasks /Create /TN "Reporting hebdo interventions" /SC WEEKLY /D MON /ST 07:00 /TR "…\scripts\run_reporting.bat weekly"` (la commande mensuelle est dans le script) |
| Pipeline complet | `python run_pipeline.py --only reporting` |

Les scripts écrivent un journal par exécution (`reports/automated/logs/`) et renvoient un code d'erreur en cas d'échec, que le planificateur peut signaler. Ils activent automatiquement deux options selon les variables d'environnement :

- `TOB_PG_DSN` : lecture dans PostgreSQL et historisation dans la base ;
- `TOB_SMTP_HOST` : envoi réel des e-mails.

# 7. Traçabilité

| Fichier ou table | Contenu |
|---|---|
| `reports/automated/<fréquence>/<période>/` | Classeur, synthèse HTML, PDF, e-mail `.eml`, `alertes.csv`, `manifest.json` (empreintes SHA-256 des fichiers, destinataires, statut, durée) |
| `reports/automated/run_log.csv` | Une ligne par exécution : date, période, source, contrôle qualité, alertes, diffusion, destinataires, utilisateur |
| `reports/automated/kpi_history.csv` | KPI au format long (période × périmètre × indicateur) : se charge dans Power BI pour suivre les tendances |
| `reports/automated/alert_history.csv` | Toutes les alertes émises, par période |
| PostgreSQL `reporting.kpi_history`, `reporting.report_runs` | Mêmes informations, alimentées avec `--to-db` (mise à jour par clé : une période rejouée remplace ses valeurs) |

Le dépôt contient un historique d'exemple : 12 rapports mensuels (décembre 2025 à novembre 2026) et 13 rapports hebdomadaires (semaines 36 à 48).

# 8. Sécurité et limites

- **Pas d'envoi par défaut.** L'e-mail est écrit dans un fichier `.eml`, que l'on peut ouvrir dans Outlook. L'envoi réel exige `--send` et un serveur SMTP défini par variables d'environnement. Aucun mot de passe n'est stocké dans le code ni dans la configuration.
- **Seuils.** Ce sont des valeurs de départ, à ajuster avec les métiers dans `config/reporting.yaml`.
- **Actualisation de Power BI.** L'actualisation planifiée du rapport Power BI se fait dans le service Power BI (passerelle de données et actualisation programmée), en dehors de ce module. Une évolution possible serait de publier le PDF dans un canal Teams ou SharePoint via Power Automate.
- **Tests** (`tests/test_reporting.py`, 7 tests) :
  - calcul à date ;
  - rapprochement des 12 mois avec le total annuel ;
  - rapport inchangé après l'ajout de données futures ;
  - blocage par le contrôle qualité ;
  - application des seuils ;
  - absence d'envoi en mode test.
