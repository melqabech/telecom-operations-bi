let
    Source = Csv.Document(File.Contents(DataFolder & "\simulation\fact_daily_state.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"policy_id", "scenario_id", "episode", "day", "backlog", "urgent_backlog", "overdue_backlog", "near_deadline", "available_techs", "arrivals", "completed", "utilisation", "cost_total", "cost_late", "cost_backlog", "cost_travel", "cost_overtime", "cost_rework"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"policy_id", type text}, {"scenario_id", type text}, {"episode", Int64.Type}, {"day", Int64.Type}, {"backlog", Int64.Type}, {"urgent_backlog", Int64.Type}, {"overdue_backlog", Int64.Type}, {"near_deadline", Int64.Type}, {"available_techs", Int64.Type}, {"arrivals", Int64.Type}, {"completed", Int64.Type}, {"utilisation", type number}, {"cost_total", type number}, {"cost_late", type number}, {"cost_backlog", type number}, {"cost_travel", type number}, {"cost_overtime", type number}, {"cost_rework", type number}}, "en-US")
in
    Types