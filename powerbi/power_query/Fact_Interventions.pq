let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="fact_interventions"]}[Data],
    Selection = Table.SelectColumns(Data, {"intervention_id", "site_id", "technician_id", "activity_id", "priority", "status", "created_at", "assigned_at", "started_at", "completed_at", "sla_deadline", "created_date", "completed_date", "deadline_date", "estimated_duration", "actual_duration", "travel_km", "overtime_h", "cost", "rework_flag", "is_rework", "cross_region", "is_planned_work", "assignment_delay_h", "wait_before_start_h", "execution_elapsed_h", "resolution_h", "lateness_h", "is_open", "is_overdue_open", "sla_status", "backlog_age_days", "backlog_age_bucket", "created_hour", "created_out_of_hours", "region_workload_at_creation", "dq_flags"}),
    Ajout = Table.AddColumn(Selection, "Tranche Retard", each if [lateness_h] = null then "Non clôturée" else if [lateness_h] <= 0 then "Dans les délais" else if [lateness_h] <= 24 then "Retard ≤ 24 h" else if [lateness_h] <= 72 then "Retard 1-3 j" else "Retard > 3 j", type text)
in
    Ajout