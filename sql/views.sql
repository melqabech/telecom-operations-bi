-- =====================================================================
-- Vues analytiques (schéma analytics) : couche sémantique SQL pour Power BI
-- Date d'observation : core.dim_parameter('as_of') remplace CURRENT_TIMESTAMP,
-- car les données sont un extrait figé au 2026-11-30 18:00.
-- =====================================================================

CREATE OR REPLACE VIEW analytics.v_as_of AS
SELECT parameter_value::timestamp AS as_of
FROM core.dim_parameter WHERE parameter_name = 'as_of';

-- 1. Table d'interventions enrichie (une ligne par intervention)
CREATE OR REPLACE VIEW analytics.v_interventions_enriched AS
SELECT i.*,
       s.region, s.city, s.site_type, s.site_name,
       a.activity_name, a.skill_required,
       t.team, t.level AS technician_level, t.technician_name,
       p.priority_label, p.priority_order,
       date_trunc('month', i.created_at)::date AS created_month,
       date_trunc('month', i.sla_deadline)::date AS deadline_month,
       CASE WHEN i.status = 'Annulée' THEN NULL
            WHEN i.status = 'Clôturée' AND i.completed_at <= i.sla_deadline THEN 1
            WHEN i.status = 'Clôturée' THEN 0
            WHEN i.sla_deadline < (SELECT as_of FROM analytics.v_as_of) THEN 0
            ELSE NULL END AS sla_outcome   -- NULL = pas encore échu ou annulé
FROM core.fact_interventions i
JOIN core.dim_site s       ON s.site_id = i.site_id
JOIN core.dim_activity a   ON a.activity_id = i.activity_id
JOIN core.dim_priority p   ON p.priority = i.priority
LEFT JOIN core.dim_technician t ON t.technician_id = i.technician_id;

-- 2. KPI globaux à la date d'observation
CREATE OR REPLACE VIEW analytics.v_kpi_global AS
SELECT
    COUNT(*)                                                     AS total_interventions,
    COUNT(*) FILTER (WHERE status = 'Clôturée')                  AS closed_interventions,
    ROUND(COUNT(*) FILTER (WHERE status = 'Clôturée')::numeric
          / NULLIF(COUNT(*) FILTER (WHERE status <> 'Annulée'), 0), 4) AS closure_rate,
    COUNT(*) FILTER (WHERE is_open)                              AS current_backlog,
    COUNT(*) FILTER (WHERE is_overdue_open)                      AS overdue_backlog,
    ROUND(AVG(sla_outcome)::numeric, 4)                          AS sla_compliance,
    ROUND(AVG(resolution_h) FILTER (WHERE status = 'Clôturée'), 2) AS avg_resolution_h,
    ROUND(AVG(rework_flag::int) FILTER (WHERE status = 'Clôturée'), 4) AS rework_rate,
    ROUND(AVG(cost) FILTER (WHERE status = 'Clôturée'), 2)       AS avg_cost_mad
FROM analytics.v_interventions_enriched;

-- 3. Flux mensuels : créées, clôturées, SLA (période définie par la date limite)
CREATE OR REPLACE VIEW analytics.v_monthly_flow AS
WITH created AS (
    SELECT date_trunc('month', created_at)::date AS month, COUNT(*) AS created
    FROM core.fact_interventions GROUP BY 1),
closed AS (
    SELECT date_trunc('month', completed_at)::date AS month, COUNT(*) AS closed
    FROM core.fact_interventions WHERE status = 'Clôturée' GROUP BY 1),
sla AS (
    SELECT deadline_month AS month, AVG(sla_outcome) AS sla_compliance,
           COUNT(sla_outcome) AS sla_denominator
    FROM analytics.v_interventions_enriched GROUP BY 1)
SELECT c.month, c.created, COALESCE(cl.closed, 0) AS closed,
       SUM(c.created - COALESCE(cl.closed, 0)) OVER (ORDER BY c.month) AS cumulative_net_flow,
       ROUND(s.sla_compliance::numeric, 4) AS sla_compliance, s.sla_denominator
FROM created c
LEFT JOIN closed cl USING (month)
LEFT JOIN sla s USING (month)
WHERE c.month <= (SELECT as_of FROM analytics.v_as_of)
ORDER BY c.month;

-- 4. Performance par région
CREATE OR REPLACE VIEW analytics.v_region_performance AS
SELECT region,
       COUNT(*)                                            AS interventions,
       COUNT(*) FILTER (WHERE is_open)                     AS backlog,
       COUNT(*) FILTER (WHERE is_overdue_open)             AS overdue_backlog,
       ROUND(AVG(sla_outcome)::numeric, 4)                 AS sla_compliance,
       COUNT(*) FILTER (WHERE sla_outcome = 0)             AS late_interventions,
       ROUND(AVG(resolution_h) FILTER (WHERE status='Clôturée'), 1) AS avg_resolution_h,
       ROUND(AVG(rework_flag::int) FILTER (WHERE status='Clôturée'), 4) AS rework_rate,
       ROUND(AVG(cost) FILTER (WHERE status='Clôturée'), 0) AS avg_cost_mad,
       ROUND(AVG(cross_region::int) FILTER (WHERE status='Clôturée'), 4) AS share_cross_region
FROM analytics.v_interventions_enriched
GROUP BY region;

-- 5. Décomposition du délai total par activité (création -> affectation -> début -> clôture)
CREATE OR REPLACE VIEW analytics.v_delay_decomposition AS
SELECT activity_name, priority,
       COUNT(*) AS closed_interventions,
       ROUND(AVG(assignment_delay_h), 2)  AS avg_assignment_delay_h,
       ROUND(AVG(wait_before_start_h), 2) AS avg_wait_before_start_h,
       ROUND(AVG(execution_elapsed_h), 2) AS avg_execution_h,
       ROUND(AVG(resolution_h), 2)        AS avg_resolution_h,
       ROUND(AVG(planned_lead_h), 2)      AS avg_planned_lead_h
FROM analytics.v_interventions_enriched
WHERE status = 'Clôturée'
GROUP BY activity_name, priority;

-- 6. Backlog quotidien (somme des photographies par jour)
CREATE OR REPLACE VIEW analytics.v_backlog_daily AS
SELECT b.snapshot_date, s.region,
       SUM(open_interventions) AS open_interventions,
       SUM(overdue_interventions) AS overdue_interventions,
       SUM(open_high_priority) AS open_high_priority,
       SUM(unassigned_interventions) AS unassigned_interventions,
       SUM(age_0_2) AS age_0_2, SUM(age_3_7) AS age_3_7,
       SUM(age_8_14) AS age_8_14, SUM(age_15_plus) AS age_15_plus
FROM core.fact_backlog_snapshot b
JOIN core.dim_site s USING (site_id)
GROUP BY b.snapshot_date, s.region;

-- 7. Backlog actuel par ancienneté
CREATE OR REPLACE VIEW analytics.v_backlog_aging_current AS
SELECT region, activity_name, priority, backlog_age_bucket,
       COUNT(*) AS open_interventions,
       COUNT(*) FILTER (WHERE is_overdue_open) AS overdue
FROM analytics.v_interventions_enriched
WHERE is_open
GROUP BY region, activity_name, priority, backlog_age_bucket;

-- 8. Performance des équipes (avec utilisation issue du bloc C)
CREATE OR REPLACE VIEW analytics.v_team_performance AS
WITH util AS (
    SELECT t.team, SUM(d.work_h) / NULLIF(SUM(d.capacity_h), 0) AS utilisation,
           SUM(d.overtime_h) AS overtime_h,
           1 - AVG(d.available::numeric) AS absence_rate
    FROM core.fact_technician_daily d JOIN core.dim_technician t USING (technician_id)
    GROUP BY t.team)
SELECT e.team,
       COUNT(*) AS closed_interventions,
       ROUND(AVG(e.actual_duration), 2) AS avg_work_duration_h,
       ROUND(AVG(e.resolution_h), 1) AS avg_resolution_h,
       ROUND(AVG(e.sla_outcome)::numeric, 4) AS sla_compliance,
       ROUND(AVG(e.rework_flag::int), 4) AS rework_rate,
       ROUND(AVG(e.duration_gap_h), 2) AS avg_gap_vs_estimate_h,
       ROUND(u.utilisation::numeric, 3) AS utilisation,
       ROUND(u.overtime_h::numeric, 1) AS overtime_h,
       ROUND(u.absence_rate::numeric, 4) AS absence_rate
FROM analytics.v_interventions_enriched e
JOIN util u USING (team)
WHERE e.status = 'Clôturée'
GROUP BY e.team, u.utilisation, u.overtime_h, u.absence_rate;

-- 9. Productivité des techniciens, normalisée par la charge estimée et la disponibilité
CREATE OR REPLACE VIEW analytics.v_technician_productivity AS
WITH days AS (
    SELECT technician_id, SUM(available) AS available_days, SUM(work_h) AS work_h
    FROM core.fact_technician_daily GROUP BY technician_id)
SELECT t.technician_id, t.technician_name, t.team, t.level,
       COUNT(i.intervention_id) AS closed_interventions,
       d.available_days,
       ROUND(COUNT(i.intervention_id)::numeric / NULLIF(d.available_days, 0), 3) AS closed_per_available_day,
       ROUND(SUM(i.estimated_duration) / NULLIF(SUM(i.actual_duration), 0), 3) AS estimated_over_actual,
       ROUND(AVG(i.rework_flag::int), 4) AS rework_rate,
       RANK() OVER (PARTITION BY t.team ORDER BY COUNT(i.intervention_id)::numeric / NULLIF(d.available_days, 0) DESC) AS rank_in_team
FROM core.dim_technician t
JOIN days d USING (technician_id)
LEFT JOIN core.fact_interventions i
       ON i.technician_id = t.technician_id AND i.status = 'Clôturée'
GROUP BY t.technician_id, t.technician_name, t.team, t.level, d.available_days;

-- 10. Performance par site (classement des sites à surveiller)
CREATE OR REPLACE VIEW analytics.v_site_performance AS
SELECT site_id, site_name, region, city, site_type,
       COUNT(*) AS interventions,
       COUNT(*) FILTER (WHERE sla_outcome = 0) AS late_interventions,
       ROUND(AVG(sla_outcome)::numeric, 4) AS sla_compliance,
       ROUND(AVG(rework_flag::int) FILTER (WHERE status='Clôturée'), 4) AS rework_rate,
       ROUND(AVG(resolution_h) FILTER (WHERE status='Clôturée'), 1) AS avg_resolution_h,
       COUNT(*) FILTER (WHERE is_open) AS backlog,
       RANK() OVER (ORDER BY COUNT(*) FILTER (WHERE sla_outcome = 0) DESC) AS rank_late
FROM analytics.v_interventions_enriched
GROUP BY site_id, site_name, region, city, site_type;

-- 11. Reprises par activité et niveau de technicien
CREATE OR REPLACE VIEW analytics.v_rework AS
SELECT activity_name, technician_level,
       COUNT(*) AS closed_interventions,
       SUM(rework_flag::int) AS reworks,
       ROUND(AVG(rework_flag::int), 4) AS rework_rate,
       ROUND(AVG(cost), 0) AS avg_cost_mad
FROM analytics.v_interventions_enriched
WHERE status = 'Clôturée'
GROUP BY activity_name, technician_level;
