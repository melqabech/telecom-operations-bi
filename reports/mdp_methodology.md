---
title: "Rapport méthodologique MDP–ADP"
subtitle: "Affectation dynamique des interventions télécoms sous incertitude"
date: "Décembre 2026"
lang: fr
---

> **Statut des résultats.** Les chiffres de ce rapport sont des **résultats expérimentaux** obtenus dans un simulateur. Ce simulateur est calibré sur des données opérationnelles synthétiques. Ils ne mesurent pas la performance réelle de CIRCET ni d'aucune autre entreprise. Les pondérations de coût sont des hypothèses, et leur influence est testée (§ 7.3).

# 1. Problème de décision

Chaque matin, le responsable de planification voit le backlog d'interventions ouvertes. Chaque intervention a une priorité P1 à P4, une activité donc une compétence requise, un site donc une région, une échéance SLA et une durée estimée. Il voit aussi les techniciens présents, avec leurs compétences, leur région et leur position. Il décide qui fait quoi et dans quel ordre.

Trois raisons font de ce problème un problème **dynamique**.

- **Ce qui reste en attente aujourd'hui pèse sur demain.** Une intervention reportée se rapproche de son échéance, et un renfort envoyé dans une autre région prive sa région d'origine.
- **La journée est incertaine.** Les durées réelles s'écartent des estimations, des P1 arrivent en cours de journée, des techniciens sont absents et des reprises surviennent.
- **Les arbitrages sont réels.** Il faut choisir entre servir l'urgence et garder de la capacité, et entre envoyer un renfort coûteux et laisser vieillir le backlog.

Une règle fixe (FCFS, EDD, priorité) ignore ces conséquences futures. Un choix **myope** minimise le coût du jour seulement. Le MDP les intègre.

# 2. Environnement de simulation

## 2.1 Calibrage

`src/simulation/transition_model.py` estime les paramètres du simulateur sur l'historique nettoyé du bloc A (`data/processed/sim_parameters.json`) :

- **Arrivées par jour de la semaine et par région.** Elles suivent une loi Poisson-Gamma (binomiale négative). La surdispersion est estimée sur les comptes journaliers.
- **Mélange des demandes.** Le simulateur reproduit la répartition par activité, priorité et site, ainsi que la part des travaux planifiés.
- **Ratio durée réelle / durée estimée par activité.** Trois lois ont été comparées par AIC (log-normale, gamma, Weibull). La log-normale est retenue pour les 5 activités (`reports/tables/sim_duration_fit.csv`).
- **Temps de trajet.** Le simulateur distingue les trajets intra-région et inter-régions (matrice des renforts observés) et le kilométrage.
- **Aléas.** Il tire aussi le taux d'absence journalier, la probabilité de reprise par activité et par niveau, et le délai avant la reprise.
- **Échéances.** Les SLA calendaires sont convertis en jours ouvrés. Pour le réactif, P1 à P4 donnent 1, 2, 4 et 8 jours. Pour le planifié, ils donnent 1, 4, 8 et 14 jours.

## 2.2 Dynamique d'une journée (une période = un jour ouvré)

1. Le matin, le simulateur tire les absences, puis la politique observe le backlog visible.
2. La politique fournit un **plan** : pour chaque technicien, une liste ordonnée d'interventions.
3. Les interventions sont réalisées avec leur durée réelle aléatoire, sur une journée de 9 h trajets compris. Une intervention peut finir en heures supplémentaires dans une limite fixée par priorité (2 h ; 1,5 h ; 0,5 h ; 0,5 h). Sinon, elle déborde sur le lendemain. La position du technicien est suivie : un renfort qui enchaîne deux interventions dans la même région éloignée ne paie le long trajet qu'une fois.
4. Arrivées : 55 % des demandes arrivent en journée. Les P1 de journée sont prises en charge par un technicien compétent de la région qui a encore de la capacité. Cette règle réactive est commune à toutes les politiques. Les autres demandes rejoignent le backlog.
5. Des reprises peuvent apparaître quelques jours plus tard.
6. Les coûts de la journée sont comptés, puis le simulateur passe au jour suivant.

**Validation.** Avec la règle historique (priorité, renfort après 3 jours), le simulateur reproduit l'ordre de grandeur du bloc A : SLA de 88 à 89 % et backlog de 97 à 118, contre 86 % et 93 dans l'historique.

**Nombres aléatoires communs.** Chaque intervention reçoit à sa création sa durée réelle, sa variable de reprise et son trajet. Les arrivées et les absences sont tirées dans des flux séparés. Deux politiques testées avec la même graine affrontent donc exactement les mêmes aléas, ce qui rend les comparaisons appariées (§ 6) beaucoup plus précises.

# 3. Formulation du MDP

**Temps.** $t = 0, \dots, T-1$ jours ouvrés. Un épisode compte 10 jours de préchauffage, joués avec la règle Priorité, puis 60 jours évalués.

**État.** $S_t = (\mathcal{B}_t, \mathcal{K}_t, d_t)$, avec :

- $\mathcal{B}_t$ : les interventions en attente, chacune décrite par sa priorité, sa compétence, sa région, son échéance, son travail restant et son ancienneté ;
- $\mathcal{K}_t$ : les techniciens, décrits par leur présence, leurs compétences, leur région, leur position et l'intervention en cours reportée de la veille ;
- $d_t$ : le jour de la semaine.

**Action.** Un plan d'affectation $a_t = \{(k, [j_1, j_2, \dots])\}$ réalisable. Il respecte les contraintes suivantes (`src/optimization/constraints.py`) :

- compétence requise ;
- technicien présent ;
- capacité journalière (débordement autorisé seulement pour la dernière intervention commencée avant la fin de journée) ;
- une intervention au plus une fois ;
- renfort hors région seulement si la règle du plan l'autorise.

L'espace des affectations $x_{ij}$ est combinatoire. On travaille donc sur une **famille de 18 plans candidats** construits par une heuristique gloutonne *best-fit* sous contraintes (`assignment_optimizer.py`). La famille croise trois paramètres :

| Paramètre | Valeurs |
|---|---|
| Ordre de la file | `priority` (priorité puis échéance), `edd` (échéance), `urgency` (pénalité évitée par heure de travail) |
| Réserve pour urgences | 0 %, 15 %, 30 % de la capacité interdite aux P3/P4 |
| Renfort hors région | `age3` (après 3 jours d'attente, règle historique), `slack1` (si l'échéance est à 1 jour ou moins) |

**Transition.** $S_{t+1} = f(S_t, a_t, W_{t+1})$. L'aléa $W_{t+1}$ regroupe les durées réelles, les arrivées de jour et de nuit, les absences et les reprises. La fonction $f$ est le simulateur.

**Coût** (`src/mdp/cost_function.py`, en MAD, hypothèses) :

$$C(S_t, a_t, W_{t+1}) = C_{\text{retard}} + C_{\text{backlog}} + C_{\text{déplacement}} + C_{\text{heures sup}} + C_{\text{reprise}}$$

| Composante | Pondération |
|---|---|
| Franchissement d'échéance (une fois) | P1 3 000 · P2 1 500 · P3 600 · P4 300 |
| Retard par jour ouvré | P1 1 000 · P2 500 · P3 200 · P4 100 |
| Détention dans le backlog | 30 par intervention et par jour |
| Déplacement | 230 par heure de trajet + 3,5 par km |
| Heures supplémentaires | 230 × 1,5 par heure |
| Reprise | 1 200 par reprise déclenchée |

**Objectif.** Minimiser le coût actualisé espéré :

$$\min_\pi \; \mathbb{E}\Big[\sum_{t} \gamma^t \, C\big(S_t, \pi(S_t), W_{t+1}\big)\Big]$$

**Équation de Bellman.**

$$V(s) = \min_{a \in \mathcal{A}(s)} \Big\{ \mathbb{E}\big[C(s,a,W) + \gamma \, V(f(s,a,W))\big] \Big\}$$

**Forme post-décision** (Powell). On note $S^x_t = S^M(S_t, a_t)$ l'état juste après le plan et avant les aléas. On a alors

$$V(S_t) = \min_a \big\{ \hat C(S_t, a) + \gamma \, \bar V(S^x_t) \big\}, \qquad \bar V(S^x_t) = \mathbb{E}\big[V(S_{t+1}) \mid S^x_t\big],$$

où $\hat C(S_t, a)$ est le coût immédiat prévisible : trajets planifiés, pénalités des interventions laissées en attente qui franchiront leur échéance, et risque de débordement. Cette forme sort l'espérance du `min`. On compare donc les 18 plans sans simuler 18 futurs.

# 4. Résolution exacte sur une petite instance

`src/mdp/dynamic_programming.py` traite une instance avec une région, 2 techniciens et des interventions unitaires.

- **État.** $(u, f, l, k)$ : urgences en attente, interventions normales fraîches, interventions normales dues ou en retard, et capacité $k \in \{0, 2, 4\}$ selon les absences. Cela donne **735 états** et 1 225 états post-décision.
- **Action.** $(x_u, x_l, x_f)$. La capacité non utilisée est une **réserve** pour les urgences de la journée.
- **Aléas.** Urgences de nuit $\mathcal{P}(0{,}6)$, urgences de jour $\mathcal{P}(0{,}8)$, demandes normales $\mathcal{P}(1{,}8)$, absence de chaque technicien avec $p = 0{,}1$.
- **Coûts et actualisation.** Service 200, retard urgence 1 500 par jour, retard normal 400 par jour, urgence de jour non servie 1 500, détention 30, saturation 3 000 ; $\gamma = 0{,}95$.

**Vérifications.**

- *Value Iteration* converge en **490 itérations** (tolérance $10^{-6}$).
- *Policy Iteration*, partie de la règle Priorité, converge en **3 itérations**.
- Les deux méthodes donnent la même action dans les **735/735 états**, avec un écart de valeur maximal de $5 \times 10^{-7}$.

**Politique optimale.** Elle sert d'abord les interventions dues ou en retard. Elle garde ensuite **une réserve de capacité tant que le backlog est faible** (4 slots de réserve quand tout est vide, 1 quand $l = 3$) et n'y renonce que lorsque le backlog dû sature la capacité (`dp_optimal_policy_structure.csv`). Aucune règle fixe ne reproduit ce comportement dépendant de l'état.

**Évaluation exacte** (coût moyen par jour sous la distribution stationnaire, `dp_small_instance_policies.csv`) :

| Politique | Coût moyen / jour | Écart à l'optimum |
|---|---:|---:|
| Optimale (VI = PI) | 1 980 | — |
| Priorité (u, l, f) | 2 044 | + 3,2 % |
| **ADP linéaire** | **2 089** | **+ 5,5 %** |
| EDD (l, u, f) | 2 500 | + 26,3 % |
| FCFS (l, f, u) | 3 048 | + 53,9 % |
| Myopic | 4 112 | + 107,7 % |

Sur cette instance, l'ADP linéaire n'est **pas** meilleure que la règle Priorité, qui est déjà presque optimale. Elle reste à 5,5 % de l'optimum, ce qui valide la chaîne d'apprentissage (caractéristiques, cible Monte-Carlo, régression, politique gloutonne) avant son passage à l'échelle. La politique **myope** est la pire. Elle ne garde jamais de réserve, puisque la réserve n'a de valeur que pour le futur. C'est l'argument central du MDP.

# 5. Approximate Dynamic Programming (simulateur complet)

## 5.1 Approximation de la valeur

$$\bar V(S^x) \approx \theta^\top \phi(S^x)$$

Les 12 caractéristiques de l'état post-décision (`src/mdp/state.py`) sont :

| Caractéristique | Description |
|---|---|
| `const` | constante |
| `backlog_n` | nombre d'interventions laissées en attente |
| `overdue_pen` | pénalité journalière déjà due par les interventions en retard |
| `due_tomorrow_pen` | pénalité des interventions qui franchissent l'échéance demain |
| `due_2_3_pen` | pénalité des interventions qui la franchissent dans 2 à 3 jours |
| `work_days` | travail restant en jours-technicien |
| `work_days_sq` | travail restant au carré (non-linéarité de la saturation) |
| `bottleneck` | tension maximale compétence × région (travail / capacité) |
| `free_capacity` | capacité laissée libre pour les urgences |
| `radio_reserve_min` | réserve Radio minimale par région |
| `expected_arrivals` | demande attendue le lendemain |
| `carry_hours` | heures reportées sur le lendemain |

## 5.2 Algorithme : itération de politique approchée

1. **Collecte.** On simule des épisodes avec la politique courante et une exploration $\varepsilon$-greedy ($\varepsilon = 0{,}2$). Les scénarios d'apprentissage mélangent S1 à S6 (35 % de normal) sur les **graines TRAIN** (1000–2999).
2. **Cible Monte-Carlo tronquée** pour chaque état post-décision. Avec $H = 30$ jours :
   $$y_t = \frac{c_t - \hat C_t}{\gamma} + \sum_{k=1}^{H} \gamma^{k-1} c_{t+k}$$
   Ainsi $\hat C_t + \gamma y_t$ est le coût actualisé réalisé depuis la décision.
3. **Régression ridge** ($\lambda = 10$) sur variables standardisées, avec les données cumulées de toutes les itérations.
4. **Lissage** $\theta_k = (1-\alpha)\,\theta_{k-1} + \alpha\,\hat\theta_k$ avec $\alpha = 0{,}5$, puis mise à jour de la politique gloutonne
   $$\pi_\theta(s) = \arg\min_{a \in \text{candidats}} \hat C(s,a) + \gamma\,\theta^\top\phi(S^x(s,a)).$$
5. **Sélection.** Pour $\gamma \in \{0{,}8;\ 0{,}9;\ 0{,}95\}$ et 4 itérations, chaque politique est évaluée sur 18 **graines VALID** (5000–5099). On retient le couple de plus faible coût moyen de validation : **$\gamma = 0{,}8$, itération 1** (2,73 M MAD sur 60 jours, contre 2,79 à 2,99 M pour les autres).

## 5.3 Constat honnête sur la convergence

Le coût de validation **n'a pas diminué au-delà de la première itération** avec $\gamma = 0{,}8$ (2,73 puis 2,90, 2,99 et 2,99 M). Il est resté à peu près plat avec $\gamma = 0{,}9$ et $0{,}95$, et le $R^2$ d'apprentissage reste entre 0,93 et 0,96. Plusieurs variantes ont été essayées sans changer ce constat :

- fenêtre de données limitée aux 2 ou 3 dernières itérations ;
- données cumulées ;
- départ depuis la règle Priorité plutôt que depuis le myope.

C'est le phénomène classique d'**oscillation** (*chattering*) de l'itération de politique approchée avec une approximation linéaire. Chaque nouvelle politique visite d'autres états, où la régression extrapole mal. La politique retenue est donc **une étape d'amélioration de politique** à partir de la politique de collecte, choisie sur la validation. C'est une ADP modeste mais correctement sélectionnée. Ses performances de test (§ 7) ne profitent d'aucune sélection sur les graines de test.

Plusieurs pistes d'amélioration restent ouvertes : caractéristiques par région, approximation non linéaire (arbres, réseau), *rollout* sur la politique de base, ou pas d'apprentissage décroissant de type Robbins-Monro.

# 6. Protocole expérimental

| Élément | Choix |
|---|---|
| Politiques | P1 FCFS, P2 EDD, P3 Priorité (règle historique), P4 Myopic (mêmes 18 candidats, coût immédiat seul), P5 ADP |
| Scénarios | S1 normal · S2 forte demande (+25 %) · S3 ressources réduites (15 % d'absences) · S4 interventions complexes (durées +25 %, variabilité +30 %) · S5 forte urgence (P1/P2 × 1,6) · S6 combiné |
| Graines | TRAIN 1000–2999 (apprentissage) · VALID 5000–5099 (sélection) · **TEST 9000–9199 (évaluation seule)**, ensembles disjoints (testé) |
| Épisodes | 40 épisodes de 60 jours par scénario et par politique, mêmes graines pour toutes les politiques |
| Indicateurs | Coût total, SLA, backlog moyen, backlog en retard, délai de résolution, coût de déplacement, déséquilibre de charge (coefficient de variation des heures) |
| Statistiques | Moyenne, IC 95 %, **CVaR 90 %** (moyenne des 10 % pires épisodes), différences appariées ADP − meilleure référence (IC t apparié + test de Wilcoxon) |
| Sensibilité | Pondérations : retards × 2, retards × 0,5, déplacements (km) × 2 ; 20 épisodes chacune |
| What-if | Un technicien de Fès-Meknès formé à la compétence Radio (recommandation n° 1 de la partie BI) |

Le gain est mesuré par $\text{Gain} = (C_{\text{référence}} - C_{\text{ADP}}) / C_{\text{référence}}$, où la référence est la meilleure des quatre politiques de référence, **choisie scénario par scénario** sur le test. C'est la comparaison la plus défavorable à l'ADP.

# 7. Résultats (graines de test)

## 7.1 Coût moyen sur 60 jours (M MAD)

| Scénario | FCFS | EDD | Priorité | Myopic | **ADP** | Gain ADP vs meilleure référence |
|---|---:|---:|---:|---:|---:|---:|
| S1 normal | 4,54 | 2,31 | 2,12 | 2,73 | **1,98** | − 6,6 % (vs Priorité) |
| S2 forte demande | 12,06 | 8,51 | 4,71 | 4,47 | **3,83** | − 14,4 % (vs Myopic) |
| S3 ressources réduites | 7,17 | 4,41 | 2,81 | 3,09 | **2,48** | − 11,7 % (vs Priorité) |
| S4 complexes | 8,69 | 6,01 | 3,46 | 3,29 | **2,83** | − 14,0 % (vs Myopic) |
| S5 forte urgence | 4,89 | 2,34 | 2,13 | 2,51 | **1,98** | − 6,9 % (vs Priorité) |
| S6 combiné | 13,29 | 10,06 | 5,16 | 4,48 | **4,10** | − 8,6 % (vs Myopic) |

Les IC 95 % appariés de la différence excluent 0 dans les 6 scénarios, et le test de Wilcoxon donne $p \le 6 \times 10^{-6}$. L'ADP fait mieux que la meilleure référence dans 82,5 % (S1) à 100 % (S2, S4, S6) des épisodes. **L'ADP a aussi la CVaR 90 % la plus basse dans chaque scénario** : elle est plus robuste dans les mauvais épisodes, pas seulement en moyenne.

## 7.2 D'où vient le gain ? (arbitrage explicite)

| S1 normal, M MAD / 60 j | Retards | Backlog | Déplacements | Heures sup | Reprises | SLA |
|---|---:|---:|---:|---:|---:|---:|
| Priorité (P3) | 0,21 | 0,21 | 1,37 | 0,03 | 0,29 | 88,2 % |
| Myopic (P4) | 1,52 | 0,46 | 0,48 | 0,02 | 0,25 | 76,1 % |
| ADP (P5) | 0,63 | 0,31 | 0,74 | 0,03 | 0,27 | 84,2 % |

Le gain de l'ADP **ne vient pas d'un meilleur SLA dans tous les cas**.

- **En régime normal**, elle accepte un peu plus de retard (SLA de 84,2 % contre 88,2 % pour Priorité) pour presque **diviser par deux les renforts inter-régions coûteux**. Elle choisit surtout `slack1`, qui n'envoie un renfort que si l'échéance est proche, plutôt que `age3`. Le myope va trop loin dans ce sens : il économise les trajets mais laisse filer les retards.
- **Sous tension** (S2, S4, S6), l'ADP gagne **à la fois** en coût et en SLA. En forte demande, son SLA est de 70,3 % contre 55,6 % pour Priorité et 62,0 % pour Myopic.

Ce résultat dépend des pondérations. Un décideur qui jugerait le SLA de S1 non négociable devrait relever le coût des retards, ce que le § 7.3 teste.

## 7.3 Sensibilité aux pondérations (S1, 20 épisodes)

| Pondérations | Priorité | Myopic | ADP | Rang ADP |
|---|---:|---:|---:|---:|
| Retards × 2 | 2,21 | 3,85 | **1,89** | 1 / 5 |
| Retards × 0,5 | 1,95 | 1,97 | **1,73** | 1 / 5 |
| Déplacements × 2 | 2,70 | 2,95 | **2,54** | 1 / 5 |

La fonction de valeur n'a pas été réapprise : la politique ADP de base est simplement réévaluée avec d'autres coûts. Elle reste la moins coûteuse dans les trois cas.

## 7.4 What-if : former un technicien Radio à Fès-Meknès

| S1 normal | Coût 60 j | SLA | Backlog moyen |
|---|---:|---:|---:|
| Priorité, situation actuelle | 2,12 M | 88 % | 118 |
| Priorité + renfort Radio Fès | 1,85 M (− 12,8 %) | 93 % | 99 |
| ADP, situation actuelle | 1,98 M | 84 % | 173 |
| ADP + renfort Radio Fès | 1,70 M (− 14,2 %) | 88 % | 146 |

La recommandation issue de l'analyse BI, former une compétence Radio locale, a **un effet du même ordre que le changement de politique d'affectation**, et les deux se cumulent. C'est le lien voulu entre la partie BI (diagnostic) et la partie MDP (prescription).

# 8. Limites

- **Simulateur synthétique.** Les gains mesurés valent pour ce simulateur, calibré sur des données elles-mêmes simulées. Sur données réelles, il faudrait recalibrer et valider les transitions, en particulier les durées et les renforts.
- **Espace d'actions restreint** aux 18 plans candidats. L'ADP choisit le meilleur plan de cette famille, pas l'affectation optimale globale.
- **ADP à une étape d'amélioration** (§ 5.3). Le gain est réel et validé hors échantillon, mais l'apprentissage n'est pas convergent.
- **Pondérations de coût fixées par hypothèse.** La sensibilité est testée sur 3 jeux de pondérations seulement.
- **La règle réactive P1 en journée** est commune à toutes les politiques et n'est pas optimisée.

# 9. Reproduire

```bash
python run_pipeline.py --only calibrate dp_small adp policies   # étapes longues (dizaines de minutes)
python run_pipeline.py --only db_load                           # tables sim.* dans PostgreSQL
pytest -q tests                                                 # VI = PI, contraintes des plans, graines disjointes
```

Tables produites : `data/processed/simulation/` (dim_scenario, dim_policy, fact_daily_state, fact_decision, fact_episode_result, fact_policy_metrics), chargées dans le schéma `sim`. Elles sont visualisées par la page 5 « Décision dynamique » du rapport Power BI.
