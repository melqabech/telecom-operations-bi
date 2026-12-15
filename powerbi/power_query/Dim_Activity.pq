let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="dim_activity"]}[Data],
    Selection = Table.SelectColumns(Data, {"activity_id", "activity_name", "category", "skill_required", "planned_work", "mean_duration_h", "duration_cv", "base_rework_probability", "mean_materials_mad", "description"})
in
    Selection