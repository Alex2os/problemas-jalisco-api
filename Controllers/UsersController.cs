using JaliscoProblemsAPI.Data.Repositories;
using JaliscoProblemsAPI.Infrastructure;
using JaliscoProblemsAPI.DTOs.Auth;
using Npgsql;
using JaliscoProblemsAPI.Models;
using JaliscoProblemsAPI.Services;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;

namespace JaliscoProblemsAPI.Controllers;

[ApiController]
[Route("users")]
[ResponseCache(NoStore = true, Location = ResponseCacheLocation.None)]
public sealed class UsersController(UserRepository users, AvatarPresets presets, PasswordService passwords) : ControllerBase
{
    private const int UploadLimit = PhotoImage.MaxBytes + 64 * 1024;

    [Authorize, HttpGet("me")]
    public async Task<IActionResult> Me(CancellationToken cancellationToken)
    {
        if (!TryGetUserId(out var id)) return InvalidSession();
        return Profile(await users.GetProfileAsync(id, cancellationToken), "Perfil obtenido.");
    }

    [Authorize, EnableRateLimiting("write"), HttpPatch("me")]
    public async Task<IActionResult> ChangeUsername(ChangeUsernameRequest request, CancellationToken cancellationToken)
    {
        if (!TryGetUserId(out var id)) return InvalidSession();
        var username = request.Username.Trim();
        if (username.Length < 5 || username.Any(char.IsControl))
            return ApiErrors.Result(400, "Escribe un nombre de usuario de 5 a 20 caracteres en una sola línea.");
        try
        {
            return Profile(await users.ChangeUsernameAsync(id, username, cancellationToken), "Nombre de usuario actualizado.");
        }
        catch (PostgresException error) when (error.SqlState == PostgresErrorCodes.UniqueViolation && error.ConstraintName == "users_username_key")
        {
            return ApiErrors.Result(409, "El nombre de usuario ya está en uso.");
        }
    }

    [Authorize, EnableRateLimiting("auth"), HttpPut("me/password")]
    public async Task<IActionResult> ChangePassword(ChangePasswordRequest request, CancellationToken cancellationToken)
    {
        if (!TryGetUserId(out var id)) return InvalidSession();
        var hash = await users.GetPasswordHashAsync(id, cancellationToken);
        if (!passwords.CheckPassword(request.CurrentPassword, hash))
            return ApiErrors.Result(400, "La contraseña actual es incorrecta.");
        if (request.CurrentPassword == request.NewPassword)
            return ApiErrors.Result(400, "Elige una contraseña distinta de la actual.");
        return await users.ChangePasswordAsync(id, hash!, passwords.HashPassword(request.NewPassword), cancellationToken)
            ? NoContent() : InvalidSession();
    }

    [Authorize, EnableRateLimiting("auth"), HttpDelete("me")]
    public async Task<IActionResult> DeleteAccount(ConfirmPasswordRequest request, CancellationToken cancellationToken)
    {
        if (!TryGetUserId(out var id)) return InvalidSession();
        var hash = await users.GetPasswordHashAsync(id, cancellationToken);
        if (!passwords.CheckPassword(request.CurrentPassword, hash))
            return ApiErrors.Result(400, "La contraseña actual es incorrecta.");
        return await users.DeleteAccountAsync(id, hash!, cancellationToken) ? NoContent() : InvalidSession();
    }

    [Authorize, EnableRateLimiting("write"), HttpPut("me/avatar")]
    [Consumes("multipart/form-data")]
    [RequestSizeLimit(UploadLimit), RequestFormLimits(MultipartBodyLengthLimit = UploadLimit)]
    public async Task<IActionResult> PutAvatar([FromForm] List<IFormFile> avatar, CancellationToken cancellationToken)
    {
        if (!TryGetUserId(out var id)) return InvalidSession();
        if (avatar.Count != 1 || Request.Form.Files.Count != 1)
            return ApiErrors.Result(400, "Adjunta una sola foto en el campo avatar.");

        if (await users.GetProfileAsync(id, cancellationToken) is null) return InvalidSession();
        var jpeg = await PhotoImage.ReadAndNormalizeAsync(avatar[0], cancellationToken, maxEdge: 512);
        if (jpeg.Length > 1024 * 1024) return ApiErrors.Result(400, "La foto procesada supera 1 MB.");
        return Profile(await users.SetAvatarAsync(id, jpeg, cancellationToken), "Foto de perfil actualizada.");
    }

    [Authorize, EnableRateLimiting("write"), HttpDelete("me/avatar")]
    public async Task<IActionResult> DeleteAvatar(CancellationToken cancellationToken)
    {
        if (!TryGetUserId(out var id)) return InvalidSession();
        return Profile(await users.SetAvatarAsync(id, null, cancellationToken), "Se restauró tu ajolote de perfil.");
    }

    [HttpGet("avatar-presets")]
    public IActionResult ListAvatarPresets() => Ok(new
    {
        presets = presets.Ids.Select(id => new { id, url = $"/users/avatar-presets/{id}" })
    });

    [HttpGet("avatar-presets/{id:int}")]
    public IActionResult GetAvatarPreset(int id)
    {
        if (!presets.Ids.Contains(id)) return ApiErrors.Result(404, "El ajolote no está disponible.");
        return PresetImage(id);
    }

    [Authorize, EnableRateLimiting("write"), HttpPut("me/avatar/preset/{id:int}")]
    public async Task<IActionResult> PutAvatarPreset(int id, CancellationToken cancellationToken)
    {
        if (!TryGetUserId(out var userId)) return InvalidSession();
        if (!presets.Ids.Contains(id)) return ApiErrors.Result(400, "Elige un ajolote del catálogo.");
        return Profile(await users.SetAvatarPresetAsync(userId, id, cancellationToken), "Ajolote de perfil actualizado.");
    }

    [HttpGet("{id:int}/avatar")]
    public async Task<IActionResult> GetAvatar(int id, CancellationToken cancellationToken)
    {
        if (id <= 0) return ApiErrors.Result(400, "El identificador de usuario no es válido.");
        var avatar = await users.GetAvatarAsync(id, cancellationToken);
        if (avatar is null) return ApiErrors.Result(404, "La foto de perfil no está disponible.");
        if (avatar.Jpeg is null) return PresetImage(presets.Resolve(id, avatar.Preset));
        Response.Headers.XContentTypeOptions = "nosniff";
        return File(avatar.Jpeg, "image/jpeg");
    }

    private PhysicalFileResult PresetImage(int id)
    {
        Response.Headers.XContentTypeOptions = "nosniff";
        return PhysicalFile(presets.PathFor(id), "image/jpeg");
    }

    private bool TryGetUserId(out int id) => int.TryParse(User.FindFirst("user_id")?.Value, out id) && id > 0;

    private static ObjectResult InvalidSession() => ApiErrors.Result(401, "La sesión no es válida.");

    private IActionResult Profile(UserProfile? profile, string message) => profile is null ? InvalidSession() : Ok(new
    {
        message,
        user = new
        {
            id = profile.Id,
            username = profile.Username,
            email = profile.Email,
            avatar_url = $"/users/{profile.Id}/avatar",
            avatar_preset = presets.Resolve(profile.Id, profile.AvatarPreset),
            has_custom_avatar = profile.HasCustomAvatar
        }
    });
}
