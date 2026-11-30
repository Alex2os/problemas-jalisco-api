using System.ComponentModel.DataAnnotations;
using System.Text.Json.Serialization;
using JaliscoProblemsAPI.Data.Repositories;
using JaliscoProblemsAPI.Infrastructure;
using JaliscoProblemsAPI.Services;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;

namespace JaliscoProblemsAPI.Controllers;

[ApiController, Authorize, Route("moderation")]
[ResponseCache(NoStore = true, Location = ResponseCacheLocation.None)]
public sealed class ModerationController(ReportRepository reports, IReportPhotoStorage photos) : ControllerBase
{
    [HttpPost("~/reports/{id:int}/flags"), EnableRateLimiting("write")]
    public async Task<IActionResult> Flag([Range(1, int.MaxValue)] int id, FlagRequest request, CancellationToken ct)
    {
        if (!TryGetUserId(out var user) || !await reports.UserExistsAsync(user, ct))
            return ApiErrors.Result(401, "La sesión no es válida.");
        if (request.Reason is not ("spam" or "duplicate" or "personal_data" or "offensive" or "other"))
            return ApiErrors.Result(400, "Selecciona un motivo de denuncia.");
        await reports.FlagAsync(id, user, request.Reason, string.IsNullOrWhiteSpace(request.Note) ? null : request.Note.Trim(), ct);
        return Ok(new { message = "Denuncia recibida." });
    }

    [HttpGet("access")]
    public async Task<IActionResult> Access(CancellationToken ct)
    {
        return Ok(new { can_moderate = TryGetUserId(out var user) && await reports.IsModeratorAsync(user, ct) });
    }

    [HttpGet("reports")]
    public async Task<IActionResult> Queue([FromQuery, Range(1, int.MaxValue)] int? beforeId, CancellationToken ct)
    {
        await RequireModeratorAsync(ct);
        const int pageSize = 25;
        var items = await reports.GetModerationQueueAsync(beforeId, pageSize + 1, ct);
        var more = items.Count > pageSize;
        if (more) items.RemoveAt(pageSize);
        return Ok(new { reports = items, next_before_id = more ? (int?)items[^1].ReportId : null });
    }

    [HttpGet("reports/{id:int}")]
    public async Task<IActionResult> Case([Range(1, int.MaxValue)] int id, CancellationToken ct)
    {
        await RequireModeratorAsync(ct);
        // Read the version first, so any concurrent flag or decision invalidates this review.
        var state = await reports.GetModerationStateAsync(id, ct);
        var report = await reports.GetByIdAsync(id, null, ct, includeHidden: true);
        if (state is null || report is null) return ApiErrors.Result(404, "El reporte no existe.");
        return Ok(new
        {
            report, hidden = state.Value.Hidden, version = state.Value.Version,
            flags = await reports.GetModerationFlagsAsync(id, ct),
            decisions = await reports.GetModerationHistoryAsync(id, ct)
        });
    }

    [HttpGet("reports/{id:int}/photos/{photoId:int}")]
    public async Task<IActionResult> Photo([Range(1, int.MaxValue)] int id, [Range(1, int.MaxValue)] int photoId, CancellationToken ct)
    {
        await RequireModeratorAsync(ct);
        var key = await reports.GetPhotoKeyAsync(id, photoId, ct, includeHidden: true);
        if (key is null) return ApiErrors.Result(404, "La foto no está disponible.");
        try
        {
            var stream = new FileStream(photos.PathFor(key), FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete);
            Response.Headers.XContentTypeOptions = "nosniff";
            return File(stream, "image/jpeg");
        }
        catch (FileNotFoundException) { return ApiErrors.Result(404, "La foto no está disponible."); }
        catch (DirectoryNotFoundException) { return ApiErrors.Result(404, "La foto no está disponible."); }
    }

    [HttpPut("reports/{id:int}/decision"), EnableRateLimiting("write")]
    public async Task<IActionResult> Decide([Range(1, int.MaxValue)] int id, DecisionRequest request, CancellationToken ct)
    {
        var moderator = await RequireModeratorAsync(ct);
        if (request.Decision is not ("dismiss" or "hide" or "restore") || string.IsNullOrWhiteSpace(request.Reason))
            return ApiErrors.Result(400, "Selecciona una decisión y escribe el motivo.");
        await reports.ModerateAsync(id, moderator, request.Decision, request.Reason.Trim(), request.ExpectedVersion!.Value, ct);
        return Ok(new { message = "Decisión guardada." });
    }

    private bool TryGetUserId(out int user) => int.TryParse(User.FindFirst("user_id")?.Value, out user) && user > 0;

    private async Task<int> RequireModeratorAsync(CancellationToken ct)
    {
        if (!TryGetUserId(out var user)) throw new ReportOperationException(401, "La sesión no es válida.");
        if (!await reports.IsModeratorAsync(user, ct)) throw new ReportOperationException(403, "No tienes permiso para moderar.");
        return user;
    }

    public sealed class FlagRequest
    {
        [Required, StringLength(20)]
        public string Reason { get; init; } = string.Empty;

        [StringLength(500)]
        public string? Note { get; init; }
    }

    public sealed class DecisionRequest
    {
        [Required, StringLength(20)]
        public string Decision { get; init; } = string.Empty;

        [Required, StringLength(500)]
        public string Reason { get; init; } = string.Empty;

        [Required, Range(0, int.MaxValue), JsonPropertyName("expected_version")]
        public int? ExpectedVersion { get; init; }
    }
}
