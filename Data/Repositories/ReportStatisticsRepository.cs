using System.Globalization;
using JaliscoProblemsAPI.Infrastructure;
using JaliscoProblemsAPI.Models;

namespace JaliscoProblemsAPI.Data.Repositories;

public sealed partial class ReportRepository
{
    private static readonly TimeZoneInfo StatisticsTimeZone = TimeZoneInfo.FindSystemTimeZoneById("America/Mexico_City");

    public async Task<object> GetStatisticsAsync(int months, string? municipality, DateTime now, CancellationToken ct)
    {
        var localNow = TimeZoneInfo.ConvertTimeFromUtc(now, StatisticsTimeZone);
        var firstMonth = new DateTime(localNow.Year, localNow.Month, 1).AddMonths(1 - months);
        var from = TimeZoneInfo.ConvertTimeToUtc(firstMonth, StatisticsTimeZone);
        var published = new int[months];
        var resolved = new int[months];
        var categories = ReportCategories.ActiveCategories.ToDictionary(category => category.Id, _ => 0);
        var durations = new List<double>();
        var extent = municipality is null ? null : JaliscoCoverage.MunicipalityExtent(municipality);

        await using var command = dataSource.CreateCommand("""
            WITH closures AS (
                SELECT DISTINCT ON (h.report_id) h.report_id, h.changed_at
                FROM report_status_history h
                WHERE h.source = 'updated' AND h.status = 'resolved'
                    AND h.previous_status IS DISTINCT FROM 'resolved'
                    AND h.changed_at BETWEEN $1 AND $2
                ORDER BY h.report_id, h.version DESC
            )
            SELECT CASE WHEN $3 THEN r.latitude END, CASE WHEN $3 THEN r.longitude END,
                lower(trim(r.type)), r.created_at::timestamptz, closure.changed_at
            FROM reports r
            LEFT JOIN closures closure ON closure.report_id = r.id AND r.status = 'resolved'
            WHERE NOT r.moderation_hidden
                AND (NOT $3 OR (r.longitude BETWEEN $4 AND $5 AND r.latitude BETWEEN $6 AND $7))
                AND ((r.created_at::timestamptz >= $1 AND r.created_at::timestamptz <= $2)
                  OR closure.changed_at IS NOT NULL)
            """);
        command.Parameters.AddWithValue(from);
        command.Parameters.AddWithValue(now);
        command.Parameters.AddWithValue(extent.HasValue);
        command.Parameters.AddWithValue(extent?.West ?? 0);
        command.Parameters.AddWithValue(extent?.East ?? 0);
        command.Parameters.AddWithValue(extent?.South ?? 0);
        command.Parameters.AddWithValue(extent?.North ?? 0);

        int MonthIndex(DateTime utc)
        {
            var date = TimeZoneInfo.ConvertTimeFromUtc(utc, StatisticsTimeZone);
            return (date.Year - firstMonth.Year) * 12 + date.Month - firstMonth.Month;
        }

        await using var reader = await command.ExecuteReaderAsync(ct);
        while (await reader.ReadAsync(ct))
        {
            if (municipality is not null && !JaliscoCoverage.IsInMunicipality(municipality, reader.GetDouble(0), reader.GetDouble(1)))
                continue;

            DateTime? created = reader.IsDBNull(3) ? null : reader.GetDateTime(3);
            if (created >= from && created <= now)
            {
                published[MonthIndex(created.Value)]++;
                var category = reader.GetString(2) switch
                {
                    "accidente" => "baches", "corte-de-servicios" => "alumbrado", "robo-asalto" => "seguridad",
                    var value when ReportCategories.IsActive(value) => value,
                    _ => "otro"
                };
                categories[category]++;
            }
            if (reader.IsDBNull(4)) continue;
            var changed = reader.GetDateTime(4);
            if (changed < from || changed > now) continue;
            resolved[MonthIndex(changed)]++;
            if (created.HasValue && created <= changed) durations.Add((changed - created.Value).TotalDays);
        }

        durations.Sort();
        var count = durations.Count;
        return new
        {
            months = Enumerable.Range(0, months).Select(i => new
            {
                month = firstMonth.AddMonths(i).ToString("yyyy-MM", CultureInfo.InvariantCulture),
                published = published[i], resolved = resolved[i]
            }).ToArray(),
            categories = categories.Select(item => new { category = item.Key, count = item.Value }).ToArray(),
            resolution = new
            {
                count,
                average_days = count == 0 ? (double?)null : Math.Round(durations.Average(), 2),
                median_days = count == 0 ? (double?)null : Math.Round((durations[(count - 1) / 2] + durations[count / 2]) / 2, 2)
            }
        };
    }
}
