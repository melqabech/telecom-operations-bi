let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="sim", Item="fact_daily_state"]}[Data],
    Selection = Table.SelectColumns(Data, {"policy_id", "scenario_id", "episode", "day", "backlog", "urgent_backlog", "overdue_backlog", "near_deadline", "available_techs", "arrivals", "completed", "utilisation", "cost_total", "cost_late", "cost_backlog", "cost_travel", "cost_overtime", "cost_rework"})
in
    Selection