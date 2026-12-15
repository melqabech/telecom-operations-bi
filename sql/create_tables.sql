-- =====================================================================
-- telecom_operations_db : schéma physique
--   staging   : fichiers bruts importés tels quels (texte), avant nettoyage Python
--   core      : modèle en étoile nettoyé (dimensions + faits)
--   analytics : vues analytiques consommées par Power BI (voir views.sql)
--   sim       : résultats de l'extension MDP–ADP (scénarios, politiques, épisodes)
-- Base créée par : CREATE DATABASE telecom_operations_db ENCODING 'UTF8';
-- =====================================================================
DROP SCHEMA IF EXISTS analytics CASCADE;
DROP SCHEMA IF EXISTS sim CASCADE;
DROP SCHEMA IF EXISTS core CASCADE;
DROP SCHEMA IF EXISTS staging CASCADE;
CREATE SCHEMA staging;
CREATE SCHEMA core;
CREATE SCHEMA analytics;
CREATE SCHEMA sim;

-- ---------------------------------------------------------------------
-- STAGING : colonnes en TEXT pour accepter les défauts de l'export brut
-- ---------------------------------------------------------------------
CREATE TABLE staging.raw_interventions (
    intervention_id TEXT, site_id TEXT, technician_id TEXT, activity_id TEXT,
    created_at TEXT, assigned_at TEXT, started_at TEXT, completed_at TEXT, cancelled_at TEXT,
    sla_deadline TEXT, priority TEXT, status TEXT, planned_start TEXT,
    estimated_duration TEXT, actual_duration TEXT, travel_km TEXT, travel_h TEXT, overtime_h TEXT,
    cost TEXT, rework_flag TEXT, parent_intervention_id TEXT, cross_region TEXT, updated_at TEXT,
    loaded_at TIMESTAMP DEFAULT now()
);
CREATE TABLE staging.raw_sites (
    site_id TEXT, site_name TEXT, region TEXT, city TEXT, site_type TEXT, latitude TEXT,
    longitude TEXT, complexity TEXT, commissioning_year TEXT, loaded_at TIMESTAMP DEFAULT now()
);

-- ---------------------------------------------------------------------
-- CORE : dimensions
-- ---------------------------------------------------------------------
CREATE TABLE core.dim_parameter (
    parameter_name  TEXT PRIMARY KEY,
    parameter_value TEXT NOT NULL,
    description     TEXT
);

CREATE TABLE core.dim_date (
    date          DATE PRIMARY KEY,
    date_key      INTEGER UNIQUE NOT NULL,
    year          SMALLINT NOT NULL,
    quarter       SMALLINT NOT NULL,
    quarter_label TEXT NOT NULL,
    month         SMALLINT NOT NULL,
    month_label   TEXT NOT NULL,
    year_month    CHAR(7) NOT NULL,
    month_sort    INTEGER NOT NULL,
    week_iso      SMALLINT NOT NULL,
    day_of_week   SMALLINT NOT NULL CHECK (day_of_week BETWEEN 1 AND 7),
    day_name      TEXT NOT NULL,
    is_workday    BOOLEAN NOT NULL,
    is_past       BOOLEAN NOT NULL
);

CREATE TABLE core.dim_site (
    site_id            VARCHAR(10) PRIMARY KEY,
    site_name          TEXT NOT NULL,
    region             TEXT NOT NULL,
    city               TEXT NOT NULL,
    site_type          TEXT NOT NULL,
    latitude           NUMERIC(8,5) CHECK (latitude BETWEEN -90 AND 90),
    longitude          NUMERIC(8,5) CHECK (longitude BETWEEN -180 AND 180),
    complexity         NUMERIC(5,3) CHECK (complexity > 0),
    commissioning_year SMALLINT
);

CREATE TABLE core.dim_technician (
    technician_id       VARCHAR(10) PRIMARY KEY,
    technician_name     TEXT NOT NULL,
    team                TEXT NOT NULL,
    region              TEXT NOT NULL,
    base_city           TEXT NOT NULL,
    base_lat            NUMERIC(8,5),
    base_lon            NUMERIC(8,5),
    level               TEXT NOT NULL CHECK (level IN ('Junior','Confirmé','Senior')),
    skill_primary       TEXT NOT NULL,
    skill_secondary     TEXT NOT NULL,
    daily_capacity_h    NUMERIC(4,1) NOT NULL CHECK (daily_capacity_h > 0),
    hourly_cost_mad     NUMERIC(8,2) NOT NULL,
    duration_multiplier NUMERIC(4,2) NOT NULL,
    hire_date           DATE
);

CREATE TABLE core.dim_activity (
    activity_id             VARCHAR(10) PRIMARY KEY,
    activity_name           TEXT NOT NULL,
    category                TEXT NOT NULL,
    skill_required          TEXT NOT NULL,
    planned_work            BOOLEAN NOT NULL,
    mean_duration_h         NUMERIC(5,2),
    duration_cv             NUMERIC(4,2),
    base_rework_probability NUMERIC(4,3),
    mean_materials_mad      NUMERIC(10,2),
    description             TEXT
);

CREATE TABLE core.dim_priority (
    priority           VARCHAR(2) PRIMARY KEY,
    priority_label     TEXT NOT NULL,
    sla_hours_reactive NUMERIC(6,1) NOT NULL,
    sla_hours_planned  NUMERIC(6,1) NOT NULL,
    priority_order     SMALLINT NOT NULL
);

CREATE TABLE core.dim_status (
    status       TEXT PRIMARY KEY,
    status_order SMALLINT NOT NULL,
    is_open      BOOLEAN NOT NULL
);

-- ---------------------------------------------------------------------
-- CORE : faits
-- ---------------------------------------------------------------------
CREATE TABLE core.fact_interventions (
    intervention_id        VARCHAR(12) PRIMARY KEY,
    site_id                VARCHAR(10) NOT NULL REFERENCES core.dim_site(site_id),
    technician_id          VARCHAR(10) REFERENCES core.dim_technician(technician_id),
    activity_id            VARCHAR(10) NOT NULL REFERENCES core.dim_activity(activity_id),
    created_at             TIMESTAMP NOT NULL,
    assigned_at            TIMESTAMP,
    started_at             TIMESTAMP,
    completed_at           TIMESTAMP,
    cancelled_at           TIMESTAMP,
    sla_deadline           TIMESTAMP NOT NULL,
    priority               VARCHAR(2) NOT NULL REFERENCES core.dim_priority(priority),
    status                 TEXT NOT NULL REFERENCES core.dim_status(status),
    planned_start          TIMESTAMP,
    estimated_duration     NUMERIC(6,2) CHECK (estimated_duration > 0),
    actual_duration        NUMERIC(6,2) CHECK (actual_duration >= 0),
    travel_km              NUMERIC(7,1),
    travel_h               NUMERIC(5,2),
    overtime_h             NUMERIC(5,2),
    cost                   NUMERIC(10,2),
    rework_flag            BOOLEAN NOT NULL,
    parent_intervention_id VARCHAR(12),
    cross_region           BOOLEAN NOT NULL,
    updated_at             TIMESTAMP,
    dq_flags               TEXT,
    is_planned_work        BOOLEAN,
    assignment_delay_h     NUMERIC(8,2),
    planned_lead_h         NUMERIC(8,2),
    wait_before_start_h    NUMERIC(8,2),
    execution_elapsed_h    NUMERIC(8,2),
    resolution_h           NUMERIC(8,2),
    lateness_h             NUMERIC(8,2),
    duration_gap_h         NUMERIC(8,2),
    sla_hours              NUMERIC(7,1),
    is_open                BOOLEAN,
    is_overdue_open        BOOLEAN,
    is_late                BOOLEAN,
    sla_met                BOOLEAN,
    sla_status             TEXT,
    backlog_age_days       NUMERIC(8,2),
    backlog_age_bucket     TEXT,
    n_rework_children      SMALLINT,
    is_rework              BOOLEAN,
    created_hour           SMALLINT,
    created_dow            SMALLINT,
    created_out_of_hours   BOOLEAN,
    region_workload_at_creation NUMERIC(7,3),
    created_date           DATE NOT NULL REFERENCES core.dim_date(date),
    completed_date         DATE REFERENCES core.dim_date(date),
    deadline_date          DATE REFERENCES core.dim_date(date),
    -- règles de cohérence (cf. plan §3.1)
    CONSTRAINT chk_assign_after_create CHECK (assigned_at IS NULL OR assigned_at >= created_at),
    CONSTRAINT chk_start_after_assign  CHECK (started_at IS NULL OR started_at >= assigned_at),
    CONSTRAINT chk_close_after_start   CHECK (completed_at IS NULL OR completed_at >= started_at),
    CONSTRAINT chk_closed_has_date     CHECK ((status = 'Clôturée') = (completed_at IS NOT NULL))
);
CREATE INDEX ix_fi_site ON core.fact_interventions(site_id);
CREATE INDEX ix_fi_tech ON core.fact_interventions(technician_id);
CREATE INDEX ix_fi_created ON core.fact_interventions(created_at);
CREATE INDEX ix_fi_status ON core.fact_interventions(status);
CREATE INDEX ix_fi_parent ON core.fact_interventions(parent_intervention_id);

-- Photographie quotidienne du backlog (grain : jour x site)
CREATE TABLE core.fact_backlog_snapshot (
    snapshot_date            DATE NOT NULL REFERENCES core.dim_date(date),
    site_id                  VARCHAR(10) NOT NULL REFERENCES core.dim_site(site_id),
    open_interventions       INTEGER NOT NULL,
    overdue_interventions    INTEGER NOT NULL,
    open_high_priority       INTEGER NOT NULL,
    unassigned_interventions INTEGER NOT NULL,
    avg_age_days             NUMERIC(8,2),
    age_0_2                  INTEGER NOT NULL,
    age_3_7                  INTEGER NOT NULL,
    age_8_14                 INTEGER NOT NULL,
    age_15_plus              INTEGER NOT NULL,
    PRIMARY KEY (snapshot_date, site_id),
    CHECK (overdue_interventions <= open_interventions)
);

-- Bloc C : activité quotidienne des techniciens (grain : jour ouvré x technicien)
CREATE TABLE core.fact_technician_daily (
    technician_id VARCHAR(10) NOT NULL REFERENCES core.dim_technician(technician_id),
    date          DATE NOT NULL REFERENCES core.dim_date(date),
    work_h        NUMERIC(6,2) NOT NULL,
    travel_h      NUMERIC(6,2) NOT NULL,
    overtime_h    NUMERIC(6,2) NOT NULL,
    available     SMALLINT NOT NULL CHECK (available IN (0,1)),
    capacity_h    NUMERIC(4,1) NOT NULL,
    utilisation   NUMERIC(6,3),
    PRIMARY KEY (technician_id, date)
);

-- Bloc C : paramètres de simulation estimés sur l'historique (transition_model.py)
CREATE TABLE core.sim_parameters (
    parameter_group TEXT NOT NULL,
    key             TEXT NOT NULL,
    parameter       TEXT NOT NULL,
    value           DOUBLE PRECISION,
    PRIMARY KEY (parameter_group, key, parameter)
);

-- ---------------------------------------------------------------------
-- SIM : extension MDP–ADP (grain explicite pour chaque table de faits)
-- ---------------------------------------------------------------------
CREATE TABLE sim.dim_scenario (
    scenario_id   VARCHAR(40) PRIMARY KEY,
    scenario_name TEXT NOT NULL,
    hypothesis    TEXT NOT NULL,
    arrival_mult  NUMERIC(4,2), absence_p NUMERIC(4,3), duration_mult NUMERIC(4,2),
    duration_cv_mult NUMERIC(4,2), urgent_share_mult NUMERIC(4,2), scenario_order SMALLINT
);
CREATE TABLE sim.dim_policy (
    policy_id   VARCHAR(20) PRIMARY KEY,
    policy_name TEXT NOT NULL,
    decision_rule TEXT NOT NULL,
    policy_order SMALLINT
);
-- grain : politique x scénario x épisode x jour
CREATE TABLE sim.fact_daily_state (
    policy_id VARCHAR(20) REFERENCES sim.dim_policy, scenario_id VARCHAR(40) REFERENCES sim.dim_scenario,
    episode INTEGER, day INTEGER,
    backlog INTEGER, urgent_backlog INTEGER, overdue_backlog INTEGER, near_deadline INTEGER,
    available_techs INTEGER, arrivals INTEGER, completed INTEGER, utilisation NUMERIC(6,3),
    cost_total NUMERIC(12,2), cost_late NUMERIC(12,2), cost_backlog NUMERIC(12,2),
    cost_travel NUMERIC(12,2), cost_overtime NUMERIC(12,2), cost_rework NUMERIC(12,2),
    PRIMARY KEY (policy_id, scenario_id, episode, day)
);
-- grain : politique x scénario x épisode x jour x affectation (échantillon d'épisodes)
CREATE TABLE sim.fact_decision (
    policy_id VARCHAR(20), scenario_id VARCHAR(40), episode INTEGER, day INTEGER,
    job_id INTEGER, technician_id VARCHAR(20), activity_id VARCHAR(20), priority VARCHAR(2),
    job_region TEXT, tech_region TEXT, slack_days NUMERIC(6,2), planned_hours NUMERIC(6,2),
    candidate_plan TEXT
);
-- grain : politique x scénario x épisode
CREATE TABLE sim.fact_episode_result (
    policy_id VARCHAR(20) REFERENCES sim.dim_policy, scenario_id VARCHAR(40) REFERENCES sim.dim_scenario,
    episode INTEGER, split TEXT, total_cost NUMERIC(14,2), discounted_cost NUMERIC(14,2),
    sla_compliance NUMERIC(6,4), avg_backlog NUMERIC(8,2), avg_overdue_backlog NUMERIC(8,2),
    avg_resolution_days NUMERIC(8,3), travel_cost NUMERIC(12,2), overtime_cost NUMERIC(12,2),
    late_cost NUMERIC(12,2), backlog_cost NUMERIC(12,2), rework_cost NUMERIC(12,2),
    workload_imbalance NUMERIC(8,4), urgent_sla NUMERIC(6,4),
    PRIMARY KEY (policy_id, scenario_id, episode, split)
);
-- grain : politique x scénario (agrégats sur les épisodes de test)
CREATE TABLE sim.fact_policy_metrics (
    policy_id VARCHAR(20) REFERENCES sim.dim_policy, scenario_id VARCHAR(40) REFERENCES sim.dim_scenario,
    n_episodes INTEGER, mean_cost NUMERIC(14,2), std_cost NUMERIC(14,2), ci95_low NUMERIC(14,2),
    ci95_high NUMERIC(14,2), cvar90_cost NUMERIC(14,2), mean_sla NUMERIC(6,4), mean_backlog NUMERIC(8,2),
    mean_overdue NUMERIC(8,2), mean_resolution_days NUMERIC(8,3), mean_travel_cost NUMERIC(12,2),
    mean_imbalance NUMERIC(8,4), improvement_vs_best_baseline NUMERIC(8,4),
    PRIMARY KEY (policy_id, scenario_id)
);
