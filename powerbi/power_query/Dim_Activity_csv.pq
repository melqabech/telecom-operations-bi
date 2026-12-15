let
    Source = Csv.Document(File.Contents(DataFolder & "\dim_activity.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"activity_id", "activity_name", "category", "skill_required", "planned_work", "mean_duration_h", "duration_cv", "base_rework_probability", "mean_materials_mad", "description"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({"planned_work"}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"activity_id", type text}, {"activity_name", type text}, {"category", type text}, {"skill_required", type text}, {"planned_work", type logical}, {"mean_duration_h", type number}, {"duration_cv", type number}, {"base_rework_probability", type number}, {"mean_materials_mad", Int64.Type}, {"description", type text}}, "en-US")
in
    Types