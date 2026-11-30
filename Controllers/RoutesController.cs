using System.Globalization;
using JaliscoProblemsAPI.Data.Repositories;
using JaliscoProblemsAPI.Infrastructure;
using JaliscoProblemsAPI.Models;
using JaliscoProblemsAPI.Services;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;

namespace JaliscoProblemsAPI.Controllers;

[ApiController, Authorize, Route("routes")]
[ResponseCache(NoStore = true, Location = ResponseCacheLocation.None)]
public sealed class RoutesController(ReportRepository reports, OpenRouteService routing) : ControllerBase
{
    [HttpPost("reports"), RequestSizeLimit(4096), EnableRateLimiting("routing")]
    public async Task<IActionResult> GetReportsForRoute(ReportRouteRequest request, CancellationToken ct)
    {
        if (!int.TryParse(User.FindFirst("user_id")?.Value, out var userId) || userId <= 0
            || !await reports.UserExistsAsync(userId, ct))
            return ApiErrors.Result(401, "Inicia sesión para calcular una ruta.");

        var profile = request.Mode switch { "car" => "driving-car", "bike" => "cycling-regular", "walk" => "foot-walking", _ => null };
        if (profile is null) return ApiErrors.Result(400, "Selecciona un modo de viaje válido.");
        if (!WithinCoverage(request.Origin) || !WithinCoverage(request.Destination))
            return ApiErrors.Result(400, "Selecciona un origen y un destino dentro de Jalisco.");
        var a = new[] { request.Origin!.Longitude!.Value, request.Origin.Latitude!.Value };
        var b = new[] { request.Destination!.Longitude!.Value, request.Destination.Latitude!.Value };
        var direct = RouteCorridor.Distance(a[1], a[0], b[1], b[0]);
        if (direct < 10 || direct > OpenRouteService.RouteLimitMeters)
            return ApiErrors.Result(400, "Elige dos puntos distintos, separados entre 10 m y 150 km.");

        try
        {
            var (routes, limited) = await routing.FindAsync(a, b, profile, request.Alternatives, ct);
            var points = routes.SelectMany(route => route.Polyline).ToArray();
            const int maxCandidates = 10_000;
            const double pad = .001;
            var candidates = await reports.GetRouteCandidatesAsync(points.Min(p => p[0]) - pad, points.Min(p => p[1]) - pad,
                points.Max(p => p[0]) + pad, points.Max(p => p[1]) + pad, maxCandidates + 1, ct);
            if (candidates.Count > maxCandidates)
                return ApiErrors.Result(422, "Hay demasiados reportes para comparar este trayecto. Prueba con un tramo más corto.");

            var result = routes.Select((route, index) =>
            {
                var (matches, score) = RouteCorridor.Match(route, candidates, request.Mode!, ct);
                return new
                {
                    id = index + 1,
                    polyline = route.Polyline,
                    distance_m = route.DistanceMeters,
                    duration_s = route.DurationSeconds,
                    score,
                    reports = matches,
                    summary_by_category = matches.GroupBy(report => report.Category, StringComparer.Ordinal)
                        .OrderBy(group => group.Key, StringComparer.Ordinal).ToDictionary(group => group.Key, group => group.Count())
                };
            }).ToArray();
            return Ok(new { message = "Se calcularon los trayectos.", alternatives_limited = limited, routes = result });
        }
        catch (RoutingException error)
        {
            if (error.RetryAfter is { } retryAfter)
                Response.Headers.RetryAfter = retryAfter.ToString(CultureInfo.InvariantCulture);
            return ApiErrors.Result(error.Status, error.Message);
        }
    }

    private static bool WithinCoverage(RoutePoint? point) =>
        point is { Latitude: double latitude, Longitude: double longitude } && JaliscoCoverage.Contains(latitude, longitude);
}
