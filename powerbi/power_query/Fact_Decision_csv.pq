let
    Source = Csv.Document(File.Contents(DataFolder & "\simulation\fact_decision.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"policy_id", "scenario_id", "episode", "day", "job_id", "technician_id", "activity_id", "priority", "job_region", "tech_region", "slack_days", "planned_hours", "candidate_plan"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"policy_id", type text}, {"scenario_id", type text}, {"episode", Int64.Type}, {"day", Int64.Type}, {"job_id", Int64.Type}, {"technician_id", type text}, {"activity_id", type text}, {"priority", type text}, {"job_region", type text}, {"tech_region", type text}, {"slack_days", Int64.Type}, {"planned_hours", type number}, {"candidate_plan", type text}}, "en-US")
in
    Types