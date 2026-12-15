let
    Source = Csv.Document(File.Contents(DataFolder & "\fact_backlog_snapshot.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"snapshot_date", "site_id", "open_interventions", "overdue_interventions", "open_high_priority", "unassigned_interventions", "avg_age_days", "age_0_2", "age_3_7", "age_8_14", "age_15_plus"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"snapshot_date", type datetime}, {"site_id", type text}, {"open_interventions", Int64.Type}, {"overdue_interventions", Int64.Type}, {"open_high_priority", Int64.Type}, {"unassigned_interventions", Int64.Type}, {"avg_age_days", type number}, {"age_0_2", Int64.Type}, {"age_3_7", Int64.Type}, {"age_8_14", Int64.Type}, {"age_15_plus", Int64.Type}}, "en-US")
in
    Types