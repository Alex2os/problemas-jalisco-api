using JaliscoProblemsAPI.Models;

namespace JaliscoProblemsAPI.Data.Repositories;

public sealed partial class ReportRepository
{
    public async Task<List<ReportTimelineEntry>?> GetTimelineAsync(DateTime start, DateTime end, string? category,
        int reportLimit, int rowLimit, CancellationToken ct)
    {
        await using var command = dataSource.CreateCommand("""
            WITH candidates AS (
                SELECT r.id, r.latitude, r.longitude, r.created_at::timestamptz AS created_at,
                    CASE lower(trim(r.type))
                        WHEN 'accidente' THEN 'baches'
                        WHEN 'corte-de-servicios' THEN 'alumbrado'
                        WHEN 'robo-asalto' THEN 'seguridad'
                        ELSE CASE WHEN lower(trim(r.type)) = ANY($6) THEN lower(trim(r.type)) ELSE 'otro' END
                    END AS category
                FROM reports r
                WHERE NOT r.moderation_hidden AND r.created_at::timestamptz < $2
            ), window_reports AS (
                SELECT c.*, CASE WHEN first.source = 'backfill' THEN GREATEST(c.created_at, first.changed_at)
                    ELSE c.created_at END AS tracked_from,
                    COALESCE(prior.status, first.status) = 'resolved' AS initially_resolved
                FROM candidates c
                JOIN LATERAL (
                    SELECT h.source, h.changed_at, h.status
                    FROM report_status_history h WHERE h.report_id = c.id
                    ORDER BY h.version LIMIT 1
                ) first ON true
                LEFT JOIN LATERAL (
                    SELECT h.status FROM report_status_history h
                    WHERE h.report_id = c.id AND h.source = 'updated' AND h.changed_at < $1
                    ORDER BY h.changed_at DESC, h.version DESC LIMIT 1
                ) prior ON true
                WHERE ($3 = '' OR c.category = $3)
                    AND (first.source <> 'backfill' OR first.changed_at < $2)
                    AND (COALESCE(prior.status, first.status) <> 'resolved' OR EXISTS (
                        SELECT 1 FROM report_status_history h
                        WHERE h.report_id = c.id AND h.source = 'updated' AND h.status <> 'resolved'
                            AND h.changed_at >= $1 AND h.changed_at < $2
                    ))
                ORDER BY c.created_at, c.id LIMIT $4
            )
            SELECT w.id, w.latitude, w.longitude, w.category, w.created_at, w.tracked_from, w.initially_resolved,
                h.changed_at, h.status = 'resolved', h.version
            FROM window_reports w
            LEFT JOIN report_status_history h ON h.report_id = w.id AND h.source = 'updated'
                AND h.changed_at >= GREATEST($1, w.tracked_from) AND h.changed_at < $2
                AND (h.status = 'resolved') IS DISTINCT FROM (h.previous_status = 'resolved')
            ORDER BY w.created_at, w.id, h.changed_at, h.version LIMIT $5
            """);
        command.Parameters.AddWithValue(start);
        command.Parameters.AddWithValue(end);
        command.Parameters.AddWithValue(category ?? "");
        command.Parameters.AddWithValue(reportLimit + 1);
        command.Parameters.AddWithValue(rowLimit + 1);
        command.Parameters.AddWithValue(ReportCategories.ActiveCategories.Select(c => c.Id).ToArray());
        await using var reader = await command.ExecuteReaderAsync(ct);
        var reports = new List<ReportTimelineEntry>();
        var rows = 0;
        while (await reader.ReadAsync(ct))
        {
            if (++rows > rowLimit) return null;
            var id = reader.GetInt32(0);
            if (reports.Count == 0 || reports[^1].Id != id)
            {
                if (reports.Count == reportLimit) return null;
                reports.Add(new ReportTimelineEntry(id, reader.GetDouble(1), reader.GetDouble(2), reader.GetString(3),
                    reader.GetDateTime(4), reader.GetDateTime(5), reader.GetBoolean(6), []));
            }
            if (!reader.IsDBNull(7)) reports[^1].Changes.Add(
                new ReportTimelineEvent(reader.GetDateTime(7), reader.GetBoolean(8), reader.GetInt32(9)));
        }
        return reports;
    }
}
