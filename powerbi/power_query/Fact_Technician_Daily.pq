let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="fact_technician_daily"]}[Data],
    Selection = Table.SelectColumns(Data, {"technician_id", "date", "work_h", "travel_h", "overtime_h", "available", "capacity_h", "utilisation"})
in
    Selection