let
    Source = Csv.Document(File.Contents(DataFolder & "\simulation\dim_scenario.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"scenario_id", "scenario_name", "hypothesis", "arrival_mult", "absence_p", "duration_mult", "duration_cv_mult", "urgent_share_mult", "scenario_order"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"scenario_id", type text}, {"scenario_name", type text}, {"hypothesis", type text}, {"arrival_mult", type number}, {"absence_p", type number}, {"duration_mult", type number}, {"duration_cv_mult", type number}, {"urgent_share_mult", type number}, {"scenario_order", Int64.Type}}, "en-US")
in
    Types