-- Vues de l'extension MDP–ADP (schéma sim)
CREATE OR REPLACE VIEW sim.v_policy_comparison AS
SELECT m.scenario_id, s.scenario_name, m.policy_id, p.policy_name,
       ROUND(m.mean_cost, 0) AS mean_cost, ROUND(m.ci95_low, 0) AS ci95_low, ROUND(m.ci95_high, 0) AS ci95_high,
       ROUND(m.cvar90_cost, 0) AS cvar90_cost, ROUND(m.mean_sla, 4) AS sla, ROUND(m.mean_backlog, 1) AS backlog,
       ROUND(m.improvement_vs_best_baseline, 4) AS improvement_vs_best_baseline,
       RANK() OVER (PARTITION BY m.scenario_id ORDER BY m.mean_cost) AS cost_rank
FROM sim.fact_policy_metrics m
JOIN sim.dim_scenario s USING (scenario_id)
JOIN sim.dim_policy p USING (policy_id);

CREATE OR REPLACE VIEW sim.v_backlog_trajectory AS
SELECT scenario_id, policy_id, day,
       ROUND(AVG(backlog), 2) AS avg_backlog, ROUND(AVG(overdue_backlog), 2) AS avg_overdue,
       ROUND(AVG(cost_total), 0) AS avg_daily_cost
FROM sim.fact_daily_state
GROUP BY scenario_id, policy_id, day;

CREATE OR REPLACE VIEW sim.v_worst_scenario AS
SELECT policy_id, MAX(mean_cost) AS worst_scenario_cost, MAX(cvar90_cost) AS worst_cvar90
FROM sim.fact_policy_metrics
WHERE scenario_id NOT LIKE 'W%'
GROUP BY policy_id;
