let
    Source = Csv.Document(File.Contents(DataFolder & "\dim_site.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"site_id", "site_name", "region", "city", "site_type", "latitude", "longitude", "complexity", "commissioning_year"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"site_id", type text}, {"site_name", type text}, {"region", type text}, {"city", type text}, {"site_type", type text}, {"latitude", type number}, {"longitude", type number}, {"complexity", type number}, {"commissioning_year", Int64.Type}}, "en-US"),
    Ajout = Table.AddColumn(Types, "Region Courte", each Text.BeforeDelimiter([region], "-"), type text)
in
    Ajout