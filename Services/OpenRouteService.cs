using System.Text;
using System.Text.Json;
using JaliscoProblemsAPI.Models;

namespace JaliscoProblemsAPI.Services;

public sealed class RoutingException(int status, string message, int? retryAfter = null) : Exception(message)
{
    public int Status { get; } = status;
    public int? RetryAfter { get; } = retryAfter;
}

public sealed class OpenRouteService(IHttpClientFactory clients, IConfiguration config, TimeProvider clock)
{
    private const int MaxBytes = 2_000_000;
    private const string Unavailable = "No se pudo calcular la ruta. Intenta más tarde.";
    public const int AlternativeLimitMeters = 100_000;
    public const int RouteLimitMeters = 150_000;
    private readonly string? _key = config["Routing:ApiKey"]?.Trim();
    private readonly int _minuteLimit = Math.Clamp(config.GetValue("Routing:PerMinute", 35), 1, 40);
    private readonly int _dayLimit = Math.Clamp(config.GetValue("Routing:PerDay", 1800), 1, 2000);
    private readonly Queue<DateTimeOffset> _minute = new();
    private readonly Queue<DateTimeOffset> _day = new();
    private readonly object _budget = new();

    public async Task<(List<RouteGeometry> Routes, bool AlternativesLimited)> FindAsync(
        double[] a, double[] b, string profile, bool alternatives, CancellationToken ct)
    {
        if (string.IsNullOrEmpty(_key)) throw new RoutingException(503, "El cálculo de rutas no está disponible.");
        ct.ThrowIfCancellationRequested();
        var useAlternatives = alternatives && RouteCorridor.Distance(a[1], a[0], b[1], b[0]) <= AlternativeLimitMeters;
        var limited = alternatives && !useAlternatives;
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(ct);
        deadline.CancelAfter(TimeSpan.FromSeconds(8));
        try
        {
            var response = await RequestAsync(a, b, profile, useAlternatives, deadline.Token);
            if (useAlternatives && response is null)
            {
                response = await RequestAsync(a, b, profile, false, deadline.Token);
                limited = true;
            }
            if (response is null) throw new RoutingException(422, "La ruta supera el alcance del servicio.");
            return (response, limited);
        }
        catch (Exception error) when (!ct.IsCancellationRequested &&
            error is (HttpRequestException or IOException or JsonException or InvalidOperationException or OperationCanceledException))
        {
            throw new RoutingException(503, Unavailable);
        }
    }

    private async Task<List<RouteGeometry>?> RequestAsync(double[] a, double[] b, string profile, bool alternatives, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        ReserveRequest();
        using var client = clients.CreateClient("Routing");
        using var request = new HttpRequestMessage(HttpMethod.Post, $"directions/{profile}/geojson");
        request.Headers.TryAddWithoutValidation("Authorization", _key);
        var payload = alternatives
            ? (object)new { coordinates = new[] { a, b }, instructions = false, alternative_routes = new { target_count = 2 } }
            : new { coordinates = new[] { a, b }, instructions = false };
        request.Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");

        using var response = await client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, ct);
        if ((int)response.StatusCode == 429)
        {
            var retry = response.Headers.RetryAfter;
            var seconds = retry?.Delta?.TotalSeconds ?? (retry?.Date - clock.GetUtcNow())?.TotalSeconds ?? 60;
            throw new RoutingException(429, "El servicio de rutas está ocupado. Intenta más tarde.", (int)Math.Clamp(Math.Ceiling(seconds), 1, 86_400));
        }
        if (!response.IsSuccessStatusCode && (int)response.StatusCode is not (400 or 404)) throw new RoutingException(503, Unavailable);
        await response.Content.LoadIntoBufferAsync(MaxBytes, ct);
        await using var stream = await response.Content.ReadAsStreamAsync(ct);
        using var document = await JsonDocument.ParseAsync(stream, cancellationToken: ct);
        var root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object) throw new RoutingException(503, Unavailable);
        if (!response.IsSuccessStatusCode)
        {
            if (root.TryGetProperty("error", out var error) && error.ValueKind == JsonValueKind.Object &&
                error.TryGetProperty("code", out var value) && value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out var code))
            {
                if (code == 2004) return null;
                if (code is 2009 or 2010 or 2013 or 2014 or 2015 or 2016)
                    throw new RoutingException(422, "No se encontró una ruta entre esos puntos para este modo.");
            }
            throw new RoutingException(503, Unavailable);
        }

        if (!root.TryGetProperty("features", out var features) || features.ValueKind != JsonValueKind.Array ||
            features.GetArrayLength() is < 1 or > 3) throw new RoutingException(503, Unavailable);
        var routes = new List<RouteGeometry>();
        foreach (var feature in features.EnumerateArray().Take(alternatives ? 2 : 1))
        {
            if (!feature.TryGetProperty("geometry", out var geometry) || !geometry.TryGetProperty("type", out var type) ||
                type.GetString() != "LineString" || !geometry.TryGetProperty("coordinates", out var coordinates) ||
                coordinates.ValueKind != JsonValueKind.Array || coordinates.GetArrayLength() is < 2 or > 20_000 ||
                !feature.TryGetProperty("properties", out var properties) || !properties.TryGetProperty("summary", out var summary) ||
                !ReadNumber(summary, "distance", out var distance) || distance <= 0 ||
                !ReadNumber(summary, "duration", out var duration) || duration <= 0 || duration > 604_800)
                throw new RoutingException(503, Unavailable);
            if (distance > RouteLimitMeters) continue;

            var points = new double[coordinates.GetArrayLength()][];
            var index = 0;
            var total = 0d;
            foreach (var point in coordinates.EnumerateArray())
            {
                if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2 ||
                    !ReadNumber(point[0], out var longitude) || !ReadNumber(point[1], out var latitude) ||
                    Math.Abs(latitude) > 90 || Math.Abs(longitude) > 180)
                    throw new RoutingException(503, Unavailable);
                if (index > 0) total += RouteCorridor.Distance(points[index - 1][1], points[index - 1][0], latitude, longitude);
                points[index++] = [longitude, latitude];
            }
            if (total <= 0 || total > RouteLimitMeters + 1000 ||
                RouteCorridor.Distance(a[1], a[0], points[0][1], points[0][0]) > 400 ||
                RouteCorridor.Distance(b[1], b[0], points[^1][1], points[^1][0]) > 400)
                throw new RoutingException(503, Unavailable);
            routes.Add(new RouteGeometry(points, distance, duration));
        }
        if (routes.Count == 0) throw new RoutingException(422, "El trayecto supera el límite de 150 km.");
        return routes;
    }

    private static bool ReadNumber(JsonElement objectValue, string name, out double number)
    {
        number = 0;
        return objectValue.TryGetProperty(name, out var value) && ReadNumber(value, out number);
    }

    private static bool ReadNumber(JsonElement value, out double number)
    {
        number = 0;
        return value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out number) && double.IsFinite(number);
    }

    private void ReserveRequest()
    {
        lock (_budget)
        {
            var now = clock.GetUtcNow();
            static void Prune(Queue<DateTimeOffset> entries, DateTimeOffset before)
            {
                while (entries.TryPeek(out var first) && first <= before) entries.Dequeue();
            }
            Prune(_minute, now.AddMinutes(-1));
            Prune(_day, now.AddDays(-1));
            var minuteWait = _minute.Count >= _minuteLimit ? _minute.Peek().AddMinutes(1) - now : TimeSpan.Zero;
            var dayWait = _day.Count >= _dayLimit ? _day.Peek().AddDays(1) - now : TimeSpan.Zero;
            var wait = Math.Max(minuteWait.TotalSeconds, dayWait.TotalSeconds);
            if (wait > 0) throw new RoutingException(429, "Se alcanzó el límite de consultas de rutas. Intenta más tarde.", (int)Math.Ceiling(wait));
            _minute.Enqueue(now);
            _day.Enqueue(now);
        }
    }
}
