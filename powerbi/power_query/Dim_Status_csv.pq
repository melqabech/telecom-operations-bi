let
    Source = Csv.Document(File.Contents(DataFolder & "\dim_status.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"status", "status_order", "is_open"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({"is_open"}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"status", type text}, {"status_order", Int64.Type}, {"is_open", type logical}}, "en-US")
in
    Types