using JaliscoProblemsAPI.Models;

namespace JaliscoProblemsAPI.Data.Repositories;

public sealed partial class ReportRepository
{
    public async Task<List<HotspotCandidate>> GetHotspotCandidatesAsync(double west, double south, double east,
        double north, string? category, int limit, CancellationToken ct)
    {
        await using var command = dataSource.CreateCommand("""
            SELECT id, latitude, longitude, category, created_at::timestamptz FROM (
                SELECT id, latitude, longitude, created_at, CASE lower(trim(type))
                    WHEN 'accidente' THEN 'baches'
                    WHEN 'corte-de-servicios' THEN 'alumbrado'
                    WHEN 'robo-asalto' THEN 'seguridad'
                    WHEN 'otros' THEN 'otro'
                    WHEN 'bloqueo' THEN 'otro'
                    WHEN 'transporte-publico' THEN 'otro'
                    ELSE CASE WHEN lower(trim(type)) = ANY($7) THEN lower(trim(type)) ELSE 'otro' END
                END AS category
                FROM reports
                WHERE NOT moderation_hidden AND status IN ('reported', 'still_present')
                    AND longitude BETWEEN $1 AND $3 AND latitude BETWEEN $2 AND $4
            ) AS candidates
            WHERE ($5 = '' OR category = $5)
            ORDER BY id LIMIT $6
            """);
        command.Parameters.AddWithValue(west);
        command.Parameters.AddWithValue(south);
        command.Parameters.AddWithValue(east);
        command.Parameters.AddWithValue(north);
        command.Parameters.AddWithValue(category ?? "");
        command.Parameters.AddWithValue(limit);
        command.Parameters.AddWithValue(ReportCategories.ActiveCategories.Select(c => c.Id).ToArray());
        await using var reader = await command.ExecuteReaderAsync(ct);
        var points = new List<HotspotCandidate>();
        while (await reader.ReadAsync(ct))
        {
            points.Add(new HotspotCandidate(new HotspotPoint(reader.GetInt32(0), reader.GetDouble(1), reader.GetDouble(2)),
                reader.GetString(3),
                reader.IsDBNull(4) ? null : reader.GetDateTime(4)));
        }
        return points;
    }
}
