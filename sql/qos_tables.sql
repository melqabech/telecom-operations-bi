-- Bloc B : NordicDat (mesures QoS LTE / 5G NSA, Finlande-Suède-Norvège, 2024)
-- Schéma volontairement séparé : aucune clé commune avec les sites simulés du bloc A.
DROP SCHEMA IF EXISTS qos CASCADE;
CREATE SCHEMA qos;
CREATE TABLE qos.fact_qos_measurement (
    measurement_id  INTEGER PRIMARY KEY,
    measured_at     TIMESTAMP NOT NULL,
    date            DATE NOT NULL,
    hour            SMALLINT,
    run_id          INTEGER,
    latitude        NUMERIC(10,6), longitude NUMERIC(10,6), elevation NUMERIC(7,1),
    grid_lat        NUMERIC(7,3), grid_lon NUMERIC(7,3),
    speed_kmh       NUMERIC(6,1), speed_class TEXT,
    rsrp            NUMERIC(6,1), rsrq NUMERIC(6,1), rssi NUMERIC(6,1), sinr NUMERIC(6,1),
    rsrp_class      TEXT, sinr_class TEXT,
    band            TEXT, technology TEXT, serving_cell_id BIGINT, operator_label TEXT,
    service_status  SMALLINT, no_service BOOLEAN,
    delay_ms        NUMERIC(9,1), delay_outlier BOOLEAN,
    dl_mbps         NUMERIC(10,3), ul_mbps NUMERIC(10,3)
);
CREATE INDEX ix_qos_tech ON qos.fact_qos_measurement(technology);
