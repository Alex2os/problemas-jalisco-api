using JaliscoProblemsAPI.Infrastructure;
using JaliscoProblemsAPI.Models;
using Npgsql;
using NpgsqlTypes;

namespace JaliscoProblemsAPI.Data.Repositories;

public sealed partial class ReportRepository
{
    public async Task<bool> IsModeratorAsync(int userId, CancellationToken ct)
    {
        await using var cmd = dataSource.CreateCommand("SELECT EXISTS(SELECT 1 FROM report_moderators WHERE user_id=$1)");
        cmd.Parameters.AddWithValue(userId);
        return (bool)(await cmd.ExecuteScalarAsync(ct))!;
    }

    public async Task FlagAsync(int id, int userId, string reason, string? note, CancellationToken ct)
    {
        await using var conn = await dataSource.OpenConnectionAsync(ct);
        await using var tx = await conn.BeginTransactionAsync(ct);
        var state = await ReadModerationStateAsync(id, conn, tx, ct);
        if (state is null || state.Value.Hidden) throw new ReportOperationException(404, "El reporte no existe.");

        await using var flag = new NpgsqlCommand("""
            INSERT INTO report_flags(report_id,user_id,reason,note) VALUES($1,$2,$3,$4)
            ON CONFLICT (report_id,user_id) DO NOTHING
            """, conn, tx);
        flag.Parameters.AddWithValue(id);
        flag.Parameters.AddWithValue(userId);
        flag.Parameters.AddWithValue(reason);
        flag.Parameters.AddWithValue(NpgsqlDbType.Varchar, (object?)note ?? DBNull.Value);
        if (await flag.ExecuteNonQueryAsync(ct) > 0)
        {
            await using var version = new NpgsqlCommand("UPDATE reports SET moderation_version=moderation_version+1 WHERE id=$1", conn, tx);
            version.Parameters.AddWithValue(id);
            await version.ExecuteNonQueryAsync(ct);
        }
        await tx.CommitAsync(ct);
    }

    public async Task<List<ModerationQueueItem>> GetModerationQueueAsync(int? beforeId, int limit, CancellationToken ct)
    {
        await using var cmd = dataSource.CreateCommand("""
            SELECT r.id,r.title,r.type,r.moderation_hidden,COALESCE(f.total,0)
            FROM reports r LEFT JOIN (
                SELECT report_id,count(*) AS total FROM report_flags WHERE reviewed_at IS NULL GROUP BY report_id
            ) f ON f.report_id=r.id
            WHERE (r.moderation_hidden OR f.total > 0) AND ($1::integer IS NULL OR r.id < $1)
            ORDER BY r.id DESC LIMIT $2
            """);
        cmd.Parameters.AddWithValue(NpgsqlDbType.Integer, (object?)beforeId ?? DBNull.Value);
        cmd.Parameters.AddWithValue(limit);
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        var items = new List<ModerationQueueItem>();
        while (await reader.ReadAsync(ct))
            items.Add(new(reader.GetInt32(0), reader.IsDBNull(1) ? null : reader.GetString(1),
                reader.GetString(2), reader.GetBoolean(3), reader.GetInt64(4)));
        return items;
    }

    public async Task<(bool Hidden, int Version)?> GetModerationStateAsync(int id, CancellationToken ct)
    {
        await using var conn = await dataSource.OpenConnectionAsync(ct);
        return await ReadModerationStateAsync(id, conn, null, ct);
    }

    private static async Task<(bool Hidden, int Version)?> ReadModerationStateAsync(
        int id, NpgsqlConnection conn, NpgsqlTransaction? tx, CancellationToken ct)
    {
        const string sql = "SELECT moderation_hidden,moderation_version FROM reports WHERE id=$1";
        await using var cmd = new NpgsqlCommand(tx is null ? sql : sql + " FOR UPDATE", conn, tx);
        cmd.Parameters.AddWithValue(id);
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        return await reader.ReadAsync(ct) ? (reader.GetBoolean(0), reader.GetInt32(1)) : null;
    }

    public async Task<List<ModerationFlag>> GetModerationFlagsAsync(int id, CancellationToken ct)
    {
        await using var cmd = dataSource.CreateCommand("""
            SELECT reason,note,created_at,reviewed_at IS NOT NULL FROM report_flags WHERE report_id=$1
            ORDER BY reviewed_at IS NOT NULL,created_at DESC,user_id DESC LIMIT 100
            """);
        cmd.Parameters.AddWithValue(id);
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        var flags = new List<ModerationFlag>();
        while (await reader.ReadAsync(ct)) flags.Add(new(reader.GetString(0),
            reader.IsDBNull(1) ? null : reader.GetString(1), reader.GetDateTime(2), reader.GetBoolean(3)));
        return flags;
    }

    public async Task<List<ModerationDecision>> GetModerationHistoryAsync(int id, CancellationToken ct)
    {
        await using var cmd = dataSource.CreateCommand("""
            SELECT h.decision,h.reason,u.username,h.created_at FROM report_moderation_history h
            LEFT JOIN users u ON u.id=h.moderator_id WHERE h.report_id=$1 ORDER BY h.id DESC LIMIT 20
            """);
        cmd.Parameters.AddWithValue(id);
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        var history = new List<ModerationDecision>();
        while (await reader.ReadAsync(ct)) history.Add(new(reader.GetString(0), reader.GetString(1),
            reader.IsDBNull(2) ? null : reader.GetString(2), reader.GetDateTime(3)));
        return history;
    }

    public async Task ModerateAsync(int id, int moderator, string decision, string reason, int version, CancellationToken ct)
    {
        await using var conn = await dataSource.OpenConnectionAsync(ct);
        await using var tx = await conn.BeginTransactionAsync(ct);
        var state = await ReadModerationStateAsync(id, conn, tx, ct);
        if (state is null) throw new ReportOperationException(404, "El reporte no existe.");
        if (state.Value.Version != version) throw new ReportOperationException(409, "El caso cambió. Actualízalo antes de decidir.");
        if ((decision == "restore" && !state.Value.Hidden) || (decision == "hide" && state.Value.Hidden))
            throw new ReportOperationException(409, "El reporte ya tiene esa visibilidad.");

        await using var review = new NpgsqlCommand("UPDATE report_flags SET reviewed_at=clock_timestamp() WHERE report_id=$1 AND reviewed_at IS NULL", conn, tx);
        review.Parameters.AddWithValue(id);
        if (await review.ExecuteNonQueryAsync(ct) == 0 && decision != "restore")
            throw new ReportOperationException(409, "No hay denuncias pendientes para decidir.");

        await using var update = new NpgsqlCommand("UPDATE reports SET moderation_hidden=$2,moderation_version=moderation_version+1 WHERE id=$1", conn, tx);
        update.Parameters.AddWithValue(id);
        update.Parameters.AddWithValue(decision == "hide" || (decision == "dismiss" && state.Value.Hidden));
        await update.ExecuteNonQueryAsync(ct);

        await using var audit = new NpgsqlCommand("""
            INSERT INTO report_moderation_history(report_id,moderator_id,decision,reason) VALUES($1,$2,$3,$4)
            """, conn, tx);
        audit.Parameters.AddWithValue(id);
        audit.Parameters.AddWithValue(moderator);
        audit.Parameters.AddWithValue(decision);
        audit.Parameters.AddWithValue(reason);
        await audit.ExecuteNonQueryAsync(ct);
        await tx.CommitAsync(ct);
    }
}
