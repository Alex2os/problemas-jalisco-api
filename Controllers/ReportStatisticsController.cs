using System.ComponentModel.DataAnnotations;
using JaliscoProblemsAPI.Data.Repositories;
using JaliscoProblemsAPI.Infrastructure;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.Extensions.Caching.Memory;

namespace JaliscoProblemsAPI.Controllers;

[ApiController]
[Route("reports/statistics")]
[AllowAnonymous]
[EnableRateLimiting("statistics")]
[ResponseCache(NoStore = true, Location = ResponseCacheLocation.None)]
public sealed class ReportStatisticsController(ReportRepository reports, IMemoryCache cache) : ControllerBase
{
    [HttpGet]
    public async Task<IActionResult> Get([FromQuery] int months = 6,
        [FromQuery, StringLength(5)] string? municipality = null, CancellationToken cancellationToken = default)
    {
        if (months is not (3 or 6 or 12)) return ApiErrors.Result(400, "Elige un periodo de 3, 6 o 12 meses.");
        if (municipality is not null && JaliscoCoverage.MunicipalityExtent(municipality) is null)
            return ApiErrors.Result(400, "Elige un municipio de Jalisco.");

        var now = DateTime.UtcNow;
        var bucket = now.Ticks / TimeSpan.FromMinutes(2).Ticks;
        var aggregate = await cache.GetOrCreateAsync(("statistics", months, municipality, bucket), async entry =>
        {
            entry.AbsoluteExpirationRelativeToNow = TimeSpan.FromMinutes(2);
            return await reports.GetStatisticsAsync(months, municipality, now, cancellationToken);
        });
        return Ok(new { municipalities = JaliscoCoverage.Municipalities, statistics = aggregate });
    }
}
