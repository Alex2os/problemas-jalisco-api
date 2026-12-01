using System.IO.Compression;
using System.Text.Json;

namespace JaliscoProblemsAPI.Infrastructure;

public static partial class JaliscoCoverage
{
    public sealed record Municipality(string Id, string Name);

    private sealed record MunicipalArea(Municipality Municipality, Bounds Extent, Polygon[] Polygons);
    private static readonly Lazy<IReadOnlyDictionary<string, MunicipalArea>> MunicipalAreas = new(LoadMunicipalities);

    public static IEnumerable<Municipality> Municipalities => MunicipalAreas.Value.Values.Select(area => area.Municipality);

    public static (double West, double South, double East, double North)? MunicipalityExtent(string id) =>
        MunicipalAreas.Value.TryGetValue(id, out var area)
            ? (area.Extent.West, area.Extent.South, area.Extent.East, area.Extent.North) : null;

    public static bool IsInMunicipality(string id, double latitude, double longitude) =>
        MunicipalAreas.Value.TryGetValue(id, out var area)
        && area.Extent.Contains(new Point(longitude, latitude))
        && Contains(area.Polygons, new Point(longitude, latitude));

    private static IReadOnlyDictionary<string, MunicipalArea> LoadMunicipalities()
    {
        using var stream = typeof(JaliscoCoverage).Assembly.GetManifestResourceStream("JaliscoMunicipalities")
            ?? throw new InvalidOperationException("Falta el Marco Geoestadístico municipal.");
        using var decompressed = new GZipStream(stream, CompressionMode.Decompress);
        using var json = JsonDocument.Parse(decompressed);
        return json.RootElement.GetProperty("features").EnumerateArray().Select(feature =>
        {
            var properties = feature.GetProperty("properties");
            var municipality = new Municipality(properties.GetProperty("cvegeo").GetString()!,
                properties.GetProperty("nomgeo").GetString()!);
            var polygons = ReadGeometry(feature.GetProperty("geometry"));
            var bounds = new Bounds(polygons.Min(p => p.Outer.Extent.West), polygons.Min(p => p.Outer.Extent.South),
                polygons.Max(p => p.Outer.Extent.East), polygons.Max(p => p.Outer.Extent.North));
            return new MunicipalArea(municipality, bounds, polygons);
        }).ToDictionary(area => area.Municipality.Id, StringComparer.Ordinal);
    }
}
