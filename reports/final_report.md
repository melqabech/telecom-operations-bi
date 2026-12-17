---
title: "Telecom Operations Performance & Dynamic Decision Support"
subtitle: "Rapport final : du suivi des interventions à l'aide à la décision dynamique"
date: "Décembre 2026"
lang: fr
---

> **À lire d'abord.** Les données d'interventions (bloc A) sont **synthétiques**. Elles ont été générées par une simulation jour par jour : 12 mois, 5 régions marocaines, 50 sites, 23 techniciens. Elles servent à démontrer une méthode et **ne décrivent ni CIRCET ni aucune autre entreprise**. Les résultats de la partie MDP sont des **résultats expérimentaux de simulation**. Le bloc B (NordicDat) contient des mesures réseau **réelles** collectées en Finlande, en Suède et en Norvège. Il forme un bloc **indépendant** : aucune intervention n'est rattachée à ces mesures.

# Synthèse

| Niveau d'analyse | Question | Réponse principale |
|---|---|---|
| Descriptif | Que s'est-il passé ? | 9 337 interventions, **SLA de 85,7 %**, backlog de 92 interventions ouvertes au 30/11/2026 (dont 5 en retard), résolution moyenne de 88 h, 11 % de reprises |
| Diagnostic | Pourquoi des retards ? | **L'attente avant affectation représente 82 % du délai** (travaux planifiés compris). Fès-Meknès est sous-dotée en compétence Radio (SLA P2 de 45 %). Les P1 créées le week-end respectent le SLA dans 10 % des cas seulement |
| Prédictif | Peut-on anticiper le retard ? | XGBoost sur les informations disponibles à la création : **PR-AUC test 0,87** (taux de retard de 13 %), contre 0,60 pour la logistique |
| Prescriptif | Quelle affectation choisir aujourd'hui ? | Une politique **MDP–ADP** réduit le coût opérationnel simulé de **7 à 14 %** par rapport à la meilleure règle de référence, sur 6 scénarios. Elle a la CVaR la plus basse partout. Former une compétence Radio à Fès réduit le coût de 13 à 14 % de plus |

# 1. Données et architecture

La chaîne de traitement suit six étapes :

1. génération des données en Python, avec un export brut qui contient des défauts ;
2. nettoyage et rapport de qualité ;
3. construction des tables de faits et de dimensions ;
4. chargement dans PostgreSQL (schémas `staging`, `core`, `analytics`, `qos`, `sim`) ;
5. modèle Power BI : Power Query, schéma en étoile, 61 mesures DAX et 5 pages ;
6. en parallèle, un simulateur calibré sur l'historique fait tourner les politiques MDP / ADP. Les résultats sont chargés dans le schéma `sim`, puis affichés dans la page 5 du rapport.

- **Bloc A** : interventions, sites, techniciens, activités, backlog quotidien par site et activité journalière des techniciens. 12 types de défauts sont injectés, puis tous détectés (voir `data_quality_report.pdf`).
- **Bloc B** : NordicDat (Zenodo 10964584, CC-BY-4.0), 91 455 mesures de drive-test LTE / 5G NSA.
- **PostgreSQL** : 5 schémas. Les 11 vues analytiques s'appuient sur une date d'extraction fixe (`analytics.v_as_of`) et non sur `CURRENT_TIMESTAMP`, pour des résultats reproductibles. Le fichier contient 18 requêtes commentées (agrégats, `LAG`, moyennes mobiles, `RANK`, CTE), dont une requête de contrôle qualité dont toutes les valeurs sont nulles.

# 2. Indicateur → constat → analyse → recommandation

## 2.1 Respect du SLA par région et priorité

![SLA par région et priorité](figures/03_sla_region_priorite.png)

- **Constat.** Fès-Meknès a un SLA global de 71,9 %, contre 86 à 90 % ailleurs. Sur les P2, le SLA y tombe à **45 %**.
- **Analyse.** La région a **un seul technicien de compétence Radio pour 866 interventions Radio par an**, contre 211 à 374 par technicien ailleurs. Résultat : 30 % des interventions de la région sont réalisées par des renforts venus d'autres régions, après une attente moyenne de 120 à 136 h et sur 200 à 280 km. La régression logistique (modèle A) confirme cet effet à priorité, activité, type de site, charge et moment de création égaux : **odds ratio de 3,8 pour Fès** (IC 95 % de 3,0 à 4,8) par rapport à Rabat.
- **Recommandation.** Former à la compétence Radio un technicien local, aujourd'hui spécialisé Transmission, ou recruter un profil Radio. Le simulateur chiffre cette mesure (§ 4.4) : **− 12,8 % de coût et un SLA qui passe de 88 à 93 %** avec la règle actuelle.

## 2.2 Moment de création des P1

![SLA des P1 selon le moment de création](figures/05_p1_moment_creation.png)

- **Constat.** Les P1 créées le week-end respectent le SLA dans **9,7 %** des cas, contre 77,6 % le soir en semaine et 79,0 % en journée.
- **Analyse.** L'organisation simulée n'a pas d'astreinte. Un incident critique du samedi attend le lundi. La création hors heures ouvrées a un odds ratio de 2,3 dans le modèle A.
- **Recommandation.** Mettre en place une astreinte P1 le week-end, avec un technicien Radio par grande zone. Il faut l'arbitrer entre son coût et les pénalités SLA évitées : 175 P1 de week-end par an dans ces données.

## 2.3 Décomposition du délai

![Décomposition du délai par activité](figures/04_decomposition_delai.png)

- **Constat.** De la création à la clôture, l'attente avant affectation pèse 82 % du délai cumulé, l'attente avant démarrage 8 % et l'exécution 10 %. Ce total inclut les travaux planifiés, dont l'attente est programmée (1,4 % de retards seulement) ; sur les interventions non planifiées en retard, l'attente avant affectation pèse 71 % du délai.
- **Analyse.** Pour les travaux planifiés (préventif, installation, fibre), une partie de cette attente est voulue : ils ont une date de démarrage prévue. Sur le correctif et les réparations, l'attente d'affectation (24 à 32 h) reste la première composante, devant l'exécution (7 à 9 h).
- **Recommandation.** Agir sur l'**ordonnancement et l'affectation** plutôt que sur la durée d'intervention. C'est l'objet de la partie MDP (§ 4).

## 2.4 Charge régionale et retard

![Taux de retard par quintile de charge](figures/08_retard_charge.png)

- **Constat.** Le taux de retard passe de 11,0 % au quintile de charge le plus bas à 16,8 % au plus haut. La charge est mesurée en interventions ouvertes par technicien de la région au moment de la création.
- **Recommandation.** Suivre un seuil d'alerte de charge par région, avec la mesure DAX `Charge par Technicien` et une mise en forme conditionnelle. Déclencher les renforts avant 72 h d'attente plutôt qu'après.

## 2.5 Reprises

![Taux de reprise par activité et niveau](figures/07_reprises_niveau.png)

- **Constat.** Sur la maintenance corrective, le taux de reprise est de 21 % chez les juniors contre 7 % chez les seniors. L'écart existe pour toutes les activités.
- **Recommandation.** Former des binômes junior / senior sur le correctif et la fibre, et utiliser une check-list de recette avant clôture.

# 3. Modèles statistiques et prédictifs

**Régression logistique (statsmodels)** sur les 9 075 interventions échues. Le modèle A n'utilise que l'information disponible à la création. Le modèle B ajoute le délai d'affectation, à titre de diagnostic seulement, puisque ce délai n'est pas connu à la création.

| Facteur (modèle A) | Odds ratio | IC 95 % |
|---|---:|---:|
| Priorité P1 (vs P3) | 8,9 | 6,9 – 11,4 |
| Priorité P2 (vs P3) | 6,9 | 5,5 – 8,6 |
| Région Fès-Meknès (vs Rabat) | 3,8 | 3,0 – 4,8 |
| Small cell (vs macro site) | 2,6 | 2,1 – 3,3 |
| Création hors heures ouvrées | 2,3 | 2,0 – 2,7 |
| Durée estimée (par heure) | 2,3 | 1,8 – 2,9 |
| Charge régionale (par intervention ouverte / technicien) | 1,16 | 1,11 – 1,22 |

Le pseudo-R² est de 0,32 pour le modèle A et de 0,54 pour le modèle B.

Les odds ratios très élevés du correctif et des réparations (26 à 50 par rapport au préventif, avec des IC larges) traduisent surtout la différence de délai SLA entre activités planifiées et réactives. Il ne faut pas les lire comme un effet propre de l'activité.

**Modèles prédictifs** : découpage **temporel** (apprentissage de décembre 2025 à juillet 2026, validation en août-septembre, test en octobre-novembre). Les hyperparamètres sont choisis sur la validation, et le test n'est utilisé qu'une fois.

| Modèle | ROC-AUC test | PR-AUC test | Brier test |
|---|---:|---:|---:|
| Logistique régularisée (L1 / L2 / elastic-net, α choisi sur validation) | 0,932 | 0,604 | 0,069 |
| Random Forest | 0,963 | 0,824 | 0,054 |
| **XGBoost** | **0,968** | **0,874** | **0,043** |

![Importance par permutation (XGBoost, test)](figures/09_importance_permutation.png)

- **Variables les plus utiles.** Le jour de création et le délai SLA dominent, ce qui est cohérent avec l'effet week-end. L'heure de création, l'activité et la région suivent.
- **Prudence 1.** Le taux de retard est plus bas sur la période de test (13 % contre 20 % en validation). Les scores de test sont donc plus élevés que ceux de validation.
- **Prudence 2.** Sur données synthétiques, les modèles retrouvent en partie les règles du générateur. Ces scores ne sont pas transposables tels quels.
- **Régularisation.** La grille L1 / L2 / elastic-net donne la même PR-AUC de validation (0,638) pour tous les α testés. Avec 6 000 observations et 20 variables, la régularisation n'est pas contraignante ici.

# 4. Extension prescriptive : MDP et ADP

Le détail est dans `mdp_methodology.pdf`. Voici l'essentiel.

## 4.1 Formulation

- **Période** : un jour ouvré.
- **État** : backlog (priorité, compétence, région, échéance, travail restant) et techniciens (présence, compétences, région, position).
- **Action** : un plan d'affectation réalisable, choisi parmi 18 plans candidats qui croisent l'ordre de la file, une réserve pour urgences et une règle de renfort hors région.
- **Aléas** : durées, arrivées de jour et de nuit, absences, reprises.
- **Coût** : retards pondérés par priorité, détention dans le backlog, déplacements, heures supplémentaires, reprises.

## 4.2 Vérification sur une petite instance (735 états)

Value Iteration et Policy Iteration donnent **la même politique dans 735 états sur 735**. La politique optimale garde une **réserve de capacité pour les urgences** tant que le backlog est faible. La politique myope ne le fait jamais et coûte 108 % de plus que l'optimum. L'ADP linéaire est à **+ 5,5 %** de l'optimum, et la règle Priorité à + 3,2 %.

![Petite instance : écart à l'optimum](figures/11_dp_petite_instance.png)

## 4.3 Comparaison des politiques (graines de test, 40 épisodes × 60 jours par scénario)

![Coût par politique et scénario](figures/12_cout_politiques_scenarios.png)

| Scénario | Meilleure référence | Gain ADP | IC 95 % apparié de la différence (k MAD) |
|---|---|---:|---:|
| S1 normal | Priorité | − 6,6 % | − 192 à − 86 |
| S2 forte demande | Myopic | − 14,4 % | − 690 à − 602 |
| S3 ressources réduites | Priorité | − 11,7 % | − 391 à − 268 |
| S4 interventions complexes | Myopic | − 14,0 % | − 498 à − 423 |
| S5 forte urgence | Priorité | − 6,9 % | − 182 à − 112 |
| S6 combiné | Myopic | − 8,6 % | − 433 à − 333 |

![Gain de l'ADP et CVaR](figures/15_gain_adp.png)

Points d'interprétation :

- **En régime normal**, l'ADP réduit de moitié environ les renforts inter-régions coûteux (0,74 M contre 1,37 M MAD de déplacements sur 60 jours) au prix d'un SLA un peu plus bas (84,2 % contre 88,2 %). C'est un **arbitrage dicté par les pondérations de coût**. Avec des retards pondérés deux fois plus, l'ADP reste la moins coûteuse.
- **Sous tension**, l'ADP améliore **à la fois** le coût et le SLA (forte demande : 70,3 % contre 55,6 % pour Priorité).
- L'ADP retenue correspond à une étape d'amélioration de politique, choisie sur des graines de validation. Les itérations suivantes n'ont pas amélioré la validation (oscillation classique de l'ADP linéaire). Ce point est documenté.

## 4.4 What-if : former un technicien Radio à Fès-Meknès

| Politique | Coût 60 j (actuel → renfort) | SLA |
|---|---:|---:|
| Priorité | 2,12 M → 1,85 M (− 12,8 %) | 88 % → 93 % |
| ADP | 1,98 M → 1,70 M (− 14,2 %) | 84 % → 88 % |

La recommandation BI et le changement de politique d'affectation ont des effets **du même ordre, et ils se cumulent**.

# 5. Qualité réseau : NordicDat (bloc indépendant)

![Distributions de débit et de latence](figures/17_qos_distributions.png)

| Indicateur | 5G NSA | LTE |
|---|---:|---:|
| Mesures | 46 911 | 44 544 |
| Débit descendant médian | **72,2 Mbit/s** | 23,5 Mbit/s |
| Débit montant médian | 2,37 Mbit/s | 0,61 Mbit/s |
| Latence médiane | **55 ms** | 103 ms |
| Mesures sans service | 0,17 % | 1,27 % |

**Rapport ajusté.** Une régression du log-débit contrôle le SINR, la vitesse, l'opérateur et la bande, avec des erreurs-types groupées par trajet (29 grappes). Elle donne un rapport 5G / LTE de **2,65** (IC 95 % de 1,43 à 4,89).

Ce rapport reste une association observée sur des trajets particuliers, pas un effet causal. L'IC est large parce qu'il n'y a que 29 trajets, et le R² est faible (0,10), car le débit dépend beaucoup de la charge des cellules, qui n'est pas observée. Les opérateurs sont anonymisés. L'opérateur 4 n'a que 104 mesures et ne doit pas être interprété.

# 6. Livrables Power BI

- **Modèle.** Schéma en étoile de 16 tables et 20 relations, avec trois dates de rôle (création, clôture, échéance) gérées par `USERELATIONSHIP`. Le kit contient 61 mesures DAX documentées (`powerbi/measures_catalog.csv`) et des requêtes Power Query, en version PostgreSQL et en version CSV.
- **Pages.** Le rapport compte cinq pages : Vue d'ensemble, Performance opérationnelle, Sites et équipes, Qualité réseau, Décision dynamique.
- **Fichier .pbix.** Le rapport terminé est livré dans `dashboard/Telecom_Operations.pbix` (5 pages, 55 visuels, source CSV). Il a été assemblé dans Power BI Desktop à partir du modèle TMDL (`semantic_model_csv_v2.tmdl`). Le guide `powerbi/BUILD_GUIDE.md` explique comment reconstruire le modèle, par exemple sur PostgreSQL.

# 7. Automatisation des reportings

Un module Python produit chaque semaine et chaque mois, sans intervention manuelle, des rapports destinés aux métiers.

- **Contenu.** Un classeur Excel, une synthèse HTML envoyée par e-mail et un PDF.
- **Contrôle qualité.** Il est exécuté avant chaque diffusion.
- **Calcul.** Les KPI sont calculés à date et comparés à la période précédente.
- **Alertes.** Elles proposent une action, par exemple : SLA P1 de 68 % en semaine 48, sous le seuil de 75 % ; backlog en retard de 18.
- **Liste d'action.** Elle recense les interventions à traiter.
- **Traçabilité.** Elle passe par un journal et un historique des KPI.

Le détail est dans `automatisation_reportings.pdf`.

# 8. Limites générales

1. **Données synthétiques.** Les constats du bloc A sont ceux qu'a produits un générateur, réaliste mais construit par hypothèses. Ils démontrent la chaîne d'analyse, pas une réalité de terrain.
2. **Simulateur MDP.** Il est calibré sur ces mêmes données : les gains de politique sont internes au simulateur.
3. **Pondérations de coût.** Ce sont des hypothèses. La sensibilité est testée sur 3 jeux de pondérations seulement.
4. **NordicDat.** Les mesures sont nordiques, le nombre de trajets est limité et les opérateurs sont anonymisés. Aucun lien avec les interventions n'est établi.
