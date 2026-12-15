let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="sim", Item="fact_decision"]}[Data],
    Selection = Table.SelectColumns(Data, {"policy_id", "scenario_id", "episode", "day", "job_id", "technician_id", "activity_id", "priority", "job_region", "tech_region", "slack_days", "planned_hours", "candidate_plan"})
in
    Selection