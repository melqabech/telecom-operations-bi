let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="dim_technician"]}[Data],
    Selection = Table.SelectColumns(Data, {"technician_id", "technician_name", "team", "region", "base_city", "level", "skill_primary", "skill_secondary", "daily_capacity_h", "hourly_cost_mad"})
in
    Selection