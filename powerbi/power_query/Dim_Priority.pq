let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="dim_priority"]}[Data],
    Selection = Table.SelectColumns(Data, {"priority", "priority_label", "sla_hours_reactive", "sla_hours_planned", "priority_order"})
in
    Selection