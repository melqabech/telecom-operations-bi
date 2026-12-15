let
    Source = PostgreSQL.Database(PG_Server, PG_Database),
    Data = Source{[Schema="core", Item="dim_site"]}[Data],
    Selection = Table.SelectColumns(Data, {"site_id", "site_name", "region", "city", "site_type", "latitude", "longitude", "complexity", "commissioning_year"}),
    Ajout = Table.AddColumn(Selection, "Region Courte", each Text.BeforeDelimiter([region], "-"), type text)
in
    Ajout