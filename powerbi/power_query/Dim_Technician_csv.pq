let
    Source = Csv.Document(File.Contents(DataFolder & "\dim_technician.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"technician_id", "technician_name", "team", "region", "base_city", "level", "skill_primary", "skill_secondary", "daily_capacity_h", "hourly_cost_mad"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"technician_id", type text}, {"technician_name", type text}, {"team", type text}, {"region", type text}, {"base_city", type text}, {"level", type text}, {"skill_primary", type text}, {"skill_secondary", type text}, {"daily_capacity_h", type number}, {"hourly_cost_mad", Int64.Type}}, "en-US")
in
    Types