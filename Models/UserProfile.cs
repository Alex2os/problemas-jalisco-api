namespace JaliscoProblemsAPI.Models;

public sealed record UserProfile(int Id, string Username, string Email, bool HasCustomAvatar, int? AvatarPreset);

public sealed record UserAvatar(byte[]? Jpeg, int? Preset);
