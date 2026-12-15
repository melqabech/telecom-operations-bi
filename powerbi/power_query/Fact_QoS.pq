let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="qos", Item="fact_qos_measurement"]}[Data],
    Selection = Table.SelectColumns(Data, {"measurement_id", "measured_at", "date", "hour", "run_id", "latitude", "longitude", "grid_lat", "grid_lon", "speed_kmh", "speed_class", "rsrp", "rsrq", "rssi", "sinr", "rsrp_class", "sinr_class", "band", "technology", "operator_label", "no_service", "delay_ms", "delay_outlier", "dl_mbps", "ul_mbps"})
in
    Selection