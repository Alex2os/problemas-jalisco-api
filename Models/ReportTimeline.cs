using System.Text.Json.Serialization;

namespace JaliscoProblemsAPI.Models;

public sealed record ReportTimelineEvent(
    [property: JsonPropertyName("at")] DateTime At,
    [property: JsonPropertyName("resolved")] bool Resolved,
    [property: JsonPropertyName("version")] int Version);

public sealed record ReportTimelineEntry(
    [property: JsonPropertyName("id")] int Id,
    [property: JsonPropertyName("latitude")] double Latitude,
    [property: JsonPropertyName("longitude")] double Longitude,
    [property: JsonPropertyName("category")] string Category,
    [property: JsonPropertyName("created_at")] DateTime CreatedAt,
    [property: JsonPropertyName("tracked_from")] DateTime TrackedFrom,
    [property: JsonPropertyName("initially_resolved")] bool InitiallyResolved,
    [property: JsonPropertyName("changes")] List<ReportTimelineEvent> Changes)
{
    [JsonPropertyName("resolved_at")]
    public DateTime? ResolvedAt => Changes.Count > 0 && Changes[^1].Resolved ? Changes[^1].At : null;
}
