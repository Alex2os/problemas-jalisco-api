using System.ComponentModel.DataAnnotations;
using System.Text.Json.Serialization;
using JaliscoProblemsAPI.Infrastructure;

namespace JaliscoProblemsAPI.DTOs.Auth;

public sealed class ChangeUsernameRequest
{
    [Required, MaxLength(20)]
    public string Username { get; set; } = "";
}

public class ConfirmPasswordRequest
{
    [JsonPropertyName("current_password")]
    [Required, MinLength(8), MaxLength(100)]
    public string CurrentPassword { get; set; } = "";
}

public sealed class ChangePasswordRequest : ConfirmPasswordRequest
{
    [JsonPropertyName("new_password")]
    [Required, MinLength(8), MaxLength(100), Utf8PasswordLength]
    public string NewPassword { get; set; } = "";
}
