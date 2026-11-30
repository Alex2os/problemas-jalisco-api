using System.Text.Json.Serialization;

namespace JaliscoProblemsAPI.Models;

public sealed record RoutePoint(
    [property: JsonPropertyName("latitude")] double? Latitude,
    [property: JsonPropertyName("longitude")] double? Longitude);

public sealed record ReportRouteRequest(
    [property: JsonPropertyName("origin")] RoutePoint? Origin,
    [property: JsonPropertyName("destination")] RoutePoint? Destination,
    [property: JsonPropertyName("mode")] string? Mode,
    [property: JsonPropertyName("alternatives")] bool Alternatives = true);

public sealed record RouteCandidate(int Id, string? Title, string Category, double Latitude, double Longitude);

public sealed record RouteGeometry(double[][] Polyline, double DistanceMeters, double DurationSeconds);

public sealed record CorridorReport(
    [property: JsonPropertyName("id")] int Id,
    [property: JsonPropertyName("title")] string? Title,
    [property: JsonPropertyName("category")] string Category,
    [property: JsonPropertyName("latitude")] double Latitude,
    [property: JsonPropertyName("longitude")] double Longitude,
    [property: JsonPropertyName("distance_from_start_m")] int DistanceFromStartMeters,
    [property: JsonPropertyName("distance_to_route_m")] int DistanceToRouteMeters);
