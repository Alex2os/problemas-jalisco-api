using System.Text.Json.Serialization;

namespace JaliscoProblemsAPI.Models;

public sealed class CommentWithUsername : Comment
{
    [JsonPropertyName("username")]
    public string Username { get; set; } = string.Empty;
    [JsonPropertyName("avatar_url")]
    public string? AvatarUrl { get; set; }

    [JsonPropertyName("can_delete")]
    public bool CanDelete { get; set; }
}
