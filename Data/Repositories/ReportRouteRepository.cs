using JaliscoProblemsAPI.Models;

namespace JaliscoProblemsAPI.Data.Repositories;

public sealed partial class ReportRepository
{
    public async Task<List<RouteCandidate>> GetRouteCandidatesAsync(double west, double south, double east,
        double north, int limit, CancellationToken ct)
    {
        await using var command = dataSource.CreateCommand("""
            SELECT id, title, type, latitude, longitude
            FROM reports
            WHERE NOT moderation_hidden AND status IN ('reported', 'still_present')
                AND longitude BETWEEN $1 AND $3 AND latitude BETWEEN $2 AND $4
            ORDER BY id LIMIT $5
            """);
        command.Parameters.AddWithValue(west);
        command.Parameters.AddWithValue(south);
        command.Parameters.AddWithValue(east);
        command.Parameters.AddWithValue(north);
        command.Parameters.AddWithValue(limit);
        await using var reader = await command.ExecuteReaderAsync(ct);
        var candidates = new List<RouteCandidate>();
        while (await reader.ReadAsync(ct))
        {
            var type = reader.GetString(2).Trim().ToLowerInvariant();
            var category = type switch
            {
                "accidente" => "baches",
                "corte-de-servicios" => "alumbrado",
                "robo-asalto" => "seguridad",
                _ => ReportCategories.IsActive(type) ? type : "otro"
            };
            candidates.Add(new RouteCandidate(reader.GetInt32(0), reader.IsDBNull(1) ? null : reader.GetString(1),
                category, reader.GetDouble(3), reader.GetDouble(4)));
        }
        return candidates;
    }
}
