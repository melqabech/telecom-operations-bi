let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="sim", Item="fact_policy_metrics"]}[Data],
    Selection = Table.SelectColumns(Data, {"policy_id", "scenario_id", "n_episodes", "mean_cost", "std_cost", "ci95_low", "ci95_high", "cvar90_cost", "mean_sla", "mean_backlog", "mean_overdue", "mean_resolution_days", "mean_travel_cost", "mean_imbalance", "improvement_vs_best_baseline"})
in
    Selection