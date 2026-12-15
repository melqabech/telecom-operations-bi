-- =====================================================================
-- Chargement manuel avec psql (équivalent de src/database_loader.py)
-- Exécuter depuis la racine du projet :
--   createdb -U postgres telecom_operations_db
--   psql -U postgres -d telecom_operations_db -f sql/create_tables.sql
--   psql -U postgres -d telecom_operations_db -f sql/data_loading.sql
--   psql -U postgres -d telecom_operations_db -f sql/views.sql
-- =====================================================================
\copy staging.raw_interventions (intervention_id, site_id, technician_id, activity_id, created_at, assigned_at, started_at, completed_at, cancelled_at, sla_deadline, priority, status, planned_start, estimated_duration, actual_duration, travel_km, travel_h, overtime_h, cost, rework_flag, parent_intervention_id, cross_region, updated_at) FROM 'data/synthetic/raw_interventions.csv' WITH (FORMAT csv, HEADER true)
\copy staging.raw_sites (site_id, site_name, region, city, site_type, latitude, longitude, complexity, commissioning_year) FROM 'data/synthetic/raw_sites.csv' WITH (FORMAT csv, HEADER true)

INSERT INTO core.dim_parameter VALUES
 ('as_of', '2026-11-30 18:00:00', 'Date d''extraction des données (remplace CURRENT_TIMESTAMP)'),
 ('period_start', '2025-12-01', 'Début de la période simulée'),
 ('period_end', '2026-11-30', 'Fin de la période simulée');

-- Tables nettoyées par Python (src/data_cleaning.py, src/feature_engineering.py)
\copy core.dim_date FROM 'data/processed/dim_date.csv' WITH (FORMAT csv, HEADER true)
\copy core.dim_site FROM 'data/processed/dim_site.csv' WITH (FORMAT csv, HEADER true)
\copy core.dim_technician FROM 'data/processed/dim_technician.csv' WITH (FORMAT csv, HEADER true)
\copy core.dim_activity FROM 'data/processed/dim_activity.csv' WITH (FORMAT csv, HEADER true)
\copy core.dim_priority FROM 'data/processed/dim_priority.csv' WITH (FORMAT csv, HEADER true)
\copy core.dim_status FROM 'data/processed/dim_status.csv' WITH (FORMAT csv, HEADER true)
\copy core.fact_interventions FROM 'data/processed/fact_interventions.csv' WITH (FORMAT csv, HEADER true)
\copy core.fact_backlog_snapshot FROM 'data/processed/fact_backlog_snapshot.csv' WITH (FORMAT csv, HEADER true)
\copy core.fact_technician_daily FROM 'data/processed/fact_technician_daily.csv' WITH (FORMAT csv, HEADER true)
\copy core.sim_parameters FROM 'data/processed/sim_parameters.csv' WITH (FORMAT csv, HEADER true)

-- Contrôles de chargement : staging vs core
SELECT (SELECT COUNT(*) FROM staging.raw_interventions) AS staging_rows,
       (SELECT COUNT(*) FROM core.fact_interventions)    AS core_rows,
       (SELECT COUNT(DISTINCT intervention_id) FROM staging.raw_interventions) AS staging_distinct_ids;
