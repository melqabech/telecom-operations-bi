let
    Source = Csv.Document(File.Contents(DataFolder & "\simulation\fact_episode_result.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"policy_id", "scenario_id", "episode", "split", "total_cost", "discounted_cost", "sla_compliance", "avg_backlog", "avg_overdue_backlog", "avg_resolution_days", "travel_cost", "overtime_cost", "late_cost", "backlog_cost", "rework_cost", "workload_imbalance", "urgent_sla"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"policy_id", type text}, {"scenario_id", type text}, {"episode", Int64.Type}, {"split", type text}, {"total_cost", type number}, {"discounted_cost", type number}, {"sla_compliance", type number}, {"avg_backlog", type number}, {"avg_overdue_backlog", type number}, {"avg_resolution_days", type number}, {"travel_cost", type number}, {"overtime_cost", type number}, {"late_cost", type number}, {"backlog_cost", type number}, {"rework_cost", type number}, {"workload_imbalance", type number}, {"urgent_sla", type number}}, "en-US")
in
    Types