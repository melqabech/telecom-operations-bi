let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="sim", Item="dim_policy"]}[Data],
    Selection = Table.SelectColumns(Data, {"policy_id", "policy_name", "decision_rule", "policy_order"})
in
    Selection