using System.Text.Json.Serialization;

namespace JaliscoProblemsAPI.Models;

public sealed record ModerationQueueItem(
    [property: JsonPropertyName("report_id")] int ReportId,
    [property: JsonPropertyName("title")] string? Title,
    [property: JsonPropertyName("type")] string Type,
    [property: JsonPropertyName("hidden")] bool Hidden,
    [property: JsonPropertyName("pending_flags")] long PendingFlags);

public sealed record ModerationFlag(
    [property: JsonPropertyName("reason")] string Reason,
    [property: JsonPropertyName("note")] string? Note,
    [property: JsonPropertyName("created_at")] DateTime CreatedAt,
    [property: JsonPropertyName("reviewed")] bool Reviewed);

public sealed record ModerationDecision(
    [property: JsonPropertyName("decision")] string Decision,
    [property: JsonPropertyName("reason")] string Reason,
    [property: JsonPropertyName("moderator")] string? Moderator,
    [property: JsonPropertyName("created_at")] DateTime CreatedAt);
