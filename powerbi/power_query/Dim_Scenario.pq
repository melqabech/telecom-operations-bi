let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="sim", Item="dim_scenario"]}[Data],
    Selection = Table.SelectColumns(Data, {"scenario_id", "scenario_name", "hypothesis", "arrival_mult", "absence_p", "duration_mult", "duration_cv_mult", "urgent_share_mult", "scenario_order"})
in
    Selection