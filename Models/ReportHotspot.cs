using System.Text.Json.Serialization;

namespace JaliscoProblemsAPI.Models;

public sealed record HotspotPoint(
    [property: JsonPropertyName("id")] int Id,
    [property: JsonPropertyName("latitude")] double Latitude,
    [property: JsonPropertyName("longitude")] double Longitude);

public sealed record HotspotCandidate(HotspotPoint Point, string Category, DateTime? CreatedAt);

public sealed record ReportHotspot(
    [property: JsonPropertyName("id")] int Id,
    [property: JsonPropertyName("latitude")] double Latitude,
    [property: JsonPropertyName("longitude")] double Longitude,
    [property: JsonPropertyName("radius_m")] int RadiusMeters,
    [property: JsonPropertyName("unresolved_count")] int UnresolvedCount,
    [property: JsonPropertyName("dominant_category")] string DominantCategory,
    [property: JsonPropertyName("oldest_reported_at")] DateTime? OldestReportedAt,
    [property: JsonPropertyName("score")] double Score,
    [property: JsonPropertyName("points")] IReadOnlyList<HotspotPoint> Points);
