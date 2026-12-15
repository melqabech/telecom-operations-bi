let
    Source = Csv.Document(File.Contents(DataFolder & "\dim_date.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"date", "date_key", "year", "quarter", "quarter_label", "month", "month_label", "year_month", "month_sort", "week_iso", "day_of_week", "day_name", "is_workday", "is_past"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({"is_workday", "is_past"}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"date", type datetime}, {"date_key", Int64.Type}, {"year", Int64.Type}, {"quarter", Int64.Type}, {"quarter_label", type text}, {"month", Int64.Type}, {"month_label", type text}, {"year_month", type text}, {"month_sort", Int64.Type}, {"week_iso", Int64.Type}, {"day_of_week", Int64.Type}, {"day_name", type text}, {"is_workday", type logical}, {"is_past", type logical}}, "en-US")
in
    Types