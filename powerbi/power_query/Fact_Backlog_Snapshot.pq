let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="fact_backlog_snapshot"]}[Data],
    Selection = Table.SelectColumns(Data, {"snapshot_date", "site_id", "open_interventions", "overdue_interventions", "open_high_priority", "unassigned_interventions", "avg_age_days", "age_0_2", "age_3_7", "age_8_14", "age_15_plus"})
in
    Selection