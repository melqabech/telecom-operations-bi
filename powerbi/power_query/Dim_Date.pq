let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="dim_date"]}[Data],
    Selection = Table.SelectColumns(Data, {"date", "date_key", "year", "quarter", "quarter_label", "month", "month_label", "year_month", "month_sort", "week_iso", "day_of_week", "day_name", "is_workday", "is_past"})
in
    Selection