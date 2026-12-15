let
    Source = Csv.Document(File.Contents(DataFolder & "\fact_technician_daily.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selection = Table.SelectColumns(Entetes, {"technician_id", "date", "work_h", "travel_h", "overtime_h", "available", "capacity_h", "utilisation"}),
    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),
    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), each List.Contains({}, _)), each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),
    Types = Table.TransformColumnTypes(Booleens, {{"technician_id", type text}, {"date", type datetime}, {"work_h", type number}, {"travel_h", type number}, {"overtime_h", type number}, {"available", Int64.Type}, {"capacity_h", type number}, {"utilisation", type number}}, "en-US")
in
    Types