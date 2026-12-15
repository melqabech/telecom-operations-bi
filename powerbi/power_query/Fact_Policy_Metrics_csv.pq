let
    Source = Csv.Document(File.Contents(DataFolder & "\simulation\fact_policy_metrics.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"policy_id", "scenario_id", "n_episodes", "mean_cost", "std_cost", "ci95_low", "ci95_high", "cvar90_cost", "mean_sla", "mean_backlog", "mean_overdue", "mean_resolution_days", "mean_travel_cost", "mean_imbalance", "improvement_vs_best_baseline"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"policy_id", type text}, {"scenario_id", type text}, {"n_episodes", Int64.Type}, {"mean_cost", type number}, {"std_cost", type number}, {"ci95_low", type number}, {"ci95_high", type number}, {"cvar90_cost", type number}, {"mean_sla", type number}, {"mean_backlog", type number}, {"mean_overdue", type number}, {"mean_resolution_days", type number}, {"mean_travel_cost", type number}, {"mean_imbalance", type number}, {"improvement_vs_best_baseline", type number}}, "en-US")
in
    Types