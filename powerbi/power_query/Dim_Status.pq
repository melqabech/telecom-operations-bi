let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="dim_status"]}[Data],
    Selection = Table.SelectColumns(Data, {"status", "status_order", "is_open"})
in
    Selection