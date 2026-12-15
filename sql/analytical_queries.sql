-- =====================================================================
-- Requêtes analytiques — telecom_operations_db
-- Chaque requête est précédée de « -- name: » (exécutées par src/sql_analysis.py,
-- résultats dans reports/tables/sql_<name>.csv).
-- « Maintenant » = date d'extraction (analytics.v_as_of), pas CURRENT_TIMESTAMP.
-- =====================================================================

-- name: A_interventions_par_region
-- JOIN + GROUP BY
SELECT s.region, COUNT(*) AS total_interventions
FROM core.fact_interventions i
JOIN core.dim_site s ON i.site_id = s.site_id
GROUP BY s.region
ORDER BY total_interventions DESC;

-- name: B_duree_moyenne_par_activite
SELECT a.activity_name,
       ROUND(AVG(i.actual_duration), 2) AS avg_duration_h,
       ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY i.actual_duration)::numeric, 2) AS p90_duration_h
FROM core.fact_interventions i
JOIN core.dim_activity a ON i.activity_id = a.activity_id
WHERE i.status = 'Clôturée'
GROUP BY a.activity_name
ORDER BY avg_duration_h DESC;

-- name: C_retards_par_region
-- retard = clôturée après l'échéance OU encore ouverte avec échéance dépassée
SELECT s.region, COUNT(*) AS late_interventions
FROM core.fact_interventions i
JOIN core.dim_site s ON i.site_id = s.site_id
WHERE i.status <> 'Annulée'
  AND (i.completed_at > i.sla_deadline
       OR (i.completed_at IS NULL AND i.sla_deadline < (SELECT as_of FROM analytics.v_as_of)))
GROUP BY s.region
ORDER BY late_interventions DESC;

-- name: D_taux_sla_region_priorite
-- CASE WHEN + agrégation conditionnelle ; dénominateur = clôturées + ouvertes échues
SELECT s.region, i.priority,
       SUM(CASE WHEN i.status = 'Clôturée' AND i.completed_at <= i.sla_deadline THEN 1 ELSE 0 END) AS on_time,
       SUM(CASE WHEN i.status = 'Clôturée' OR i.sla_deadline < (SELECT as_of FROM analytics.v_as_of)
                THEN 1 ELSE 0 END) AS due,
       ROUND(SUM(CASE WHEN i.status = 'Clôturée' AND i.completed_at <= i.sla_deadline THEN 1 ELSE 0 END)::numeric
             / NULLIF(SUM(CASE WHEN i.status = 'Clôturée'
                                 OR i.sla_deadline < (SELECT as_of FROM analytics.v_as_of) THEN 1 ELSE 0 END), 0), 4) AS sla_rate
FROM core.fact_interventions i
JOIN core.dim_site s USING (site_id)
WHERE i.status <> 'Annulée'
GROUP BY s.region, i.priority
ORDER BY s.region, i.priority;

-- name: E_evolution_mensuelle_lag
-- CTE + fonction de fenêtre LAG : variation mensuelle des créations et du taux SLA
WITH m AS (
    SELECT date_trunc('month', created_at)::date AS month,
           COUNT(*) AS created,
           AVG(CASE WHEN status = 'Clôturée' THEN (completed_at <= sla_deadline)::int END) AS sla_closed
    FROM core.fact_interventions
    GROUP BY 1)
SELECT month, created,
       created - LAG(created) OVER (ORDER BY month) AS delta_created,
       ROUND(100.0 * (created - LAG(created) OVER (ORDER BY month)) / LAG(created) OVER (ORDER BY month), 1) AS pct_change,
       ROUND(sla_closed::numeric, 4) AS sla_closed,
       ROUND((sla_closed - LAG(sla_closed) OVER (ORDER BY month))::numeric, 4) AS delta_sla
FROM m ORDER BY month;

-- name: F_backlog_moyenne_mobile_7j
-- moyenne mobile 7 jours du backlog et du backlog en retard (fenêtre ROWS)
WITH d AS (
    SELECT snapshot_date, SUM(open_interventions) AS backlog, SUM(overdue_interventions) AS overdue
    FROM core.fact_backlog_snapshot GROUP BY snapshot_date)
SELECT snapshot_date, backlog, overdue,
       ROUND(AVG(backlog) OVER (ORDER BY snapshot_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1) AS backlog_ma7,
       ROUND(AVG(overdue) OVER (ORDER BY snapshot_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1) AS overdue_ma7
FROM d ORDER BY snapshot_date;

-- name: G_top3_sites_retard_par_region
-- ROW_NUMBER par région : les 3 sites avec le plus de retards
WITH s AS (
    SELECT st.region, st.site_id, st.site_name, st.site_type,
           COUNT(*) FILTER (WHERE e.sla_outcome = 0) AS late,
           COUNT(e.sla_outcome) AS due,
           ROUND(AVG(e.sla_outcome)::numeric, 3) AS sla_rate
    FROM analytics.v_interventions_enriched e
    JOIN core.dim_site st USING (site_id)
    GROUP BY st.region, st.site_id, st.site_name, st.site_type),
r AS (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY region ORDER BY late DESC, sla_rate) AS rn FROM s)
SELECT * FROM r WHERE rn <= 3 ORDER BY region, rn;

-- name: H_classement_techniciens_rank
-- RANK et DENSE_RANK dans l'équipe, sur une productivité normalisée par la disponibilité
SELECT technician_id, team, level, closed_interventions, available_days, closed_per_available_day,
       estimated_over_actual, rework_rate, rank_in_team,
       DENSE_RANK() OVER (ORDER BY rework_rate) AS rank_quality_global
FROM analytics.v_technician_productivity
ORDER BY team, rank_in_team;

-- name: I_decomposition_delai_activite
-- fonctions de dates : EXTRACT(EPOCH) pour les étapes du délai total
SELECT a.activity_name,
       ROUND(AVG(EXTRACT(EPOCH FROM (i.assigned_at - i.created_at)) / 3600)::numeric, 1) AS creation_to_assignment_h,
       ROUND(AVG(EXTRACT(EPOCH FROM (i.started_at - i.assigned_at)) / 3600)::numeric, 1) AS assignment_to_start_h,
       ROUND(AVG(EXTRACT(EPOCH FROM (i.completed_at - i.started_at)) / 3600)::numeric, 1) AS start_to_close_h,
       ROUND(AVG(EXTRACT(EPOCH FROM (i.completed_at - i.created_at)) / 3600)::numeric, 1) AS total_h
FROM core.fact_interventions i JOIN core.dim_activity a USING (activity_id)
WHERE i.status = 'Clôturée'
GROUP BY a.activity_name ORDER BY total_h DESC;

-- name: J_sla_hors_heures_ouvrees
-- effet du moment de création (week-end / soir) sur le SLA des P1
SELECT CASE WHEN EXTRACT(ISODOW FROM created_at) >= 6 THEN 'Week-end'
            WHEN EXTRACT(HOUR FROM created_at) BETWEEN 8 AND 16 THEN 'Jour ouvré 8h-17h'
            ELSE 'Soir / nuit en semaine' END AS creation_window,
       COUNT(*) AS p1_closed,
       ROUND(AVG((completed_at <= sla_deadline)::int), 4) AS sla_rate,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY resolution_h)::numeric, 1) AS median_resolution_h
FROM core.fact_interventions
WHERE priority = 'P1' AND status = 'Clôturée'
GROUP BY 1 ORDER BY sla_rate;

-- name: K_couverture_competences_region
-- sous-requête corrélée : nombre de techniciens par compétence dans chaque région
SELECT r.region, sk.skill,
       (SELECT COUNT(*) FROM core.dim_technician t
         WHERE t.region = r.region AND (t.skill_primary = sk.skill OR t.skill_secondary = sk.skill)) AS technicians_with_skill,
       (SELECT COUNT(*) FROM core.fact_interventions i JOIN core.dim_site s USING (site_id)
          JOIN core.dim_activity a USING (activity_id)
         WHERE s.region = r.region AND a.skill_required = sk.skill) AS demand_interventions
FROM (SELECT DISTINCT region FROM core.dim_site) r
CROSS JOIN (SELECT DISTINCT skill_required AS skill FROM core.dim_activity) sk
ORDER BY r.region, sk.skill;

-- name: L_renforts_inter_regions
-- part des interventions réalisées par un technicien d'une autre région, et leur coût
SELECT s.region AS site_region, t.region AS technician_region,
       COUNT(*) AS interventions,
       ROUND(AVG(i.travel_km), 1) AS avg_travel_km,
       ROUND(AVG(i.cost), 0) AS avg_cost_mad,
       ROUND(AVG(i.assignment_delay_h), 1) AS avg_assignment_delay_h
FROM core.fact_interventions i
JOIN core.dim_site s USING (site_id)
JOIN core.dim_technician t USING (technician_id)
WHERE i.status = 'Clôturée' AND s.region <> t.region
GROUP BY s.region, t.region ORDER BY interventions DESC;

-- name: M_reprises_par_activite_niveau
SELECT activity_name, technician_level, closed_interventions, reworks, rework_rate
FROM analytics.v_rework ORDER BY activity_name, technician_level;

-- name: N_charge_vs_retard
-- NTILE : retard selon la charge régionale au moment de la création (quintiles)
WITH q AS (
    SELECT i.*, NTILE(5) OVER (ORDER BY region_workload_at_creation) AS workload_quintile
    FROM core.fact_interventions i WHERE status = 'Clôturée')
SELECT workload_quintile,
       ROUND(MIN(region_workload_at_creation), 2) AS min_load, ROUND(MAX(region_workload_at_creation), 2) AS max_load,
       COUNT(*) AS n, ROUND(AVG((completed_at > sla_deadline)::int), 4) AS late_rate,
       ROUND(AVG(assignment_delay_h), 1) AS avg_assignment_delay_h
FROM q GROUP BY workload_quintile ORDER BY workload_quintile;

-- name: O_utilisation_hebdo_equipes
-- date_trunc semaine + agrégats bloc C
SELECT date_trunc('week', d.date)::date AS week, t.team,
       ROUND(SUM(d.work_h) / NULLIF(SUM(d.capacity_h), 0), 3) AS utilisation,
       SUM(d.capacity_h) AS capacity_h, ROUND(SUM(d.overtime_h), 1) AS overtime_h
FROM core.fact_technician_daily d JOIN core.dim_technician t USING (technician_id)
GROUP BY 1, 2 ORDER BY 1, 2;

-- name: P_backlog_actuel_anciennete
SELECT backlog_age_bucket, priority, COUNT(*) AS open_interventions,
       SUM(is_overdue_open::int) AS overdue
FROM core.fact_interventions WHERE is_open
GROUP BY backlog_age_bucket, priority ORDER BY backlog_age_bucket, priority;

-- name: Q_cout_par_composante
SELECT a.activity_name,
       ROUND(AVG(i.cost), 0) AS avg_cost_mad,
       ROUND(AVG(i.travel_km * 3.5), 0) AS avg_km_cost_mad,
       ROUND(SUM(i.cost) / 1e6, 2) AS total_cost_mmad,
       ROUND(100.0 * SUM(i.cost) / SUM(SUM(i.cost)) OVER (), 1) AS pct_total_cost
FROM core.fact_interventions i JOIN core.dim_activity a USING (activity_id)
WHERE i.status = 'Clôturée' AND i.cost IS NOT NULL
GROUP BY a.activity_name ORDER BY total_cost_mmad DESC;

-- name: R_controle_qualite_sql
-- contrôles de cohérence rejoués côté base (doivent tous renvoyer 0)
SELECT 'clôture avant création' AS controle, COUNT(*) AS anomalies
FROM core.fact_interventions WHERE completed_at < created_at
UNION ALL SELECT 'clôturée sans date de clôture', COUNT(*) FROM core.fact_interventions
WHERE status = 'Clôturée' AND completed_at IS NULL
UNION ALL SELECT 'non clôturée avec date de clôture', COUNT(*) FROM core.fact_interventions
WHERE status <> 'Clôturée' AND completed_at IS NOT NULL
UNION ALL SELECT 'durée négative', COUNT(*) FROM core.fact_interventions WHERE actual_duration < 0
UNION ALL SELECT 'technicien inexistant', COUNT(*) FROM core.fact_interventions i
WHERE technician_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM core.dim_technician t WHERE t.technician_id = i.technician_id)
UNION ALL SELECT 'doublons d''identifiant', COUNT(*) - COUNT(DISTINCT intervention_id) FROM core.fact_interventions
UNION ALL SELECT 'snapshot : backlog fin de période ≠ statut actuel',
       ABS((SELECT SUM(open_interventions) FROM core.fact_backlog_snapshot
             WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM core.fact_backlog_snapshot))
           - (SELECT COUNT(*) FROM core.fact_interventions WHERE is_open));
