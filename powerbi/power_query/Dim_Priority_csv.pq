let
    Source = Csv.Document(File.Contents(DataFolder & "\dim_priority.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"priority", "priority_label", "sla_hours_reactive", "sla_hours_planned", "priority_order"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"priority", type text}, {"priority_label", type text}, {"sla_hours_reactive", Int64.Type}, {"sla_hours_planned", Int64.Type}, {"priority_order", Int64.Type}}, "en-US")
in
    Types