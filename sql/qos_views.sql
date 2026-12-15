CREATE OR REPLACE VIEW qos.v_qos_by_technology AS
SELECT technology,
       COUNT(*) AS measurements,
       ROUND(AVG(dl_mbps), 2) AS dl_mean_mbps,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY dl_mbps)::numeric, 2) AS dl_median_mbps,
       ROUND(AVG(ul_mbps), 2) AS ul_mean_mbps,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ul_mbps)::numeric, 2) AS ul_median_mbps,
       ROUND(AVG(delay_ms) FILTER (WHERE NOT delay_outlier), 1) AS delay_mean_ms_excl_outliers,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY delay_ms)::numeric, 1) AS delay_median_ms,
       ROUND(AVG(sinr), 2) AS sinr_mean_db,
       ROUND(AVG(no_service::int), 4) AS share_no_service
FROM qos.fact_qos_measurement
GROUP BY technology;

CREATE OR REPLACE VIEW qos.v_qos_by_operator_band AS
SELECT operator_label, band, technology, COUNT(*) AS measurements,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY dl_mbps)::numeric, 2) AS dl_median_mbps,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY delay_ms)::numeric, 1) AS delay_median_ms,
       ROUND(AVG(no_service::int), 4) AS share_no_service
FROM qos.fact_qos_measurement
GROUP BY operator_label, band, technology
HAVING COUNT(*) >= 100;

CREATE OR REPLACE VIEW qos.v_qos_grid AS
SELECT grid_lat, grid_lon, technology, COUNT(*) AS measurements,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY dl_mbps)::numeric, 2) AS dl_median_mbps,
       ROUND(AVG(sinr), 1) AS sinr_mean_db,
       ROUND(AVG(no_service::int), 4) AS share_no_service
FROM qos.fact_qos_measurement
GROUP BY grid_lat, grid_lon, technology;

CREATE OR REPLACE VIEW qos.v_qos_sinr_distribution AS
SELECT technology, sinr_class, COUNT(*) AS measurements,
       ROUND(COUNT(*)::numeric / SUM(COUNT(*)) OVER (PARTITION BY technology), 4) AS share,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY dl_mbps)::numeric, 2) AS dl_median_mbps
FROM qos.fact_qos_measurement
GROUP BY technology, sinr_class;
