let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="sim", Item="fact_episode_result"]}[Data],
    Selection = Table.SelectColumns(Data, {"policy_id", "scenario_id", "episode", "split", "total_cost", "discounted_cost", "sla_compliance", "avg_backlog", "avg_overdue_backlog", "avg_resolution_days", "travel_cost", "overtime_cost", "late_cost", "backlog_cost", "rework_cost", "workload_imbalance", "urgent_sla"})
in
    Selection