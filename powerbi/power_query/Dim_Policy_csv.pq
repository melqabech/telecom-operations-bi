let
    Source = Csv.Document(File.Contents(DataFolder & "\simulation\dim_policy.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"policy_id", "policy_name", "decision_rule", "policy_order"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"policy_id", type text}, {"policy_name", type text}, {"decision_rule", type text}, {"policy_order", Int64.Type}}, "en-US")
in
    Types