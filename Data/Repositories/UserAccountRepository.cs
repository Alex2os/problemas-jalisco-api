using JaliscoProblemsAPI.Models;
using Npgsql;

namespace JaliscoProblemsAPI.Data.Repositories;

public sealed partial class UserRepository
{
    public async Task<bool> HasSessionAsync(int id, int version, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand("SELECT EXISTS (SELECT 1 FROM users WHERE id = $1 AND session_version = $2)");
        command.Parameters.AddWithValue(id);
        command.Parameters.AddWithValue(version);
        return await command.ExecuteScalarAsync(cancellationToken) is true;
    }

    public async Task<string?> GetPasswordHashAsync(int id, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand("SELECT passwordhash FROM users WHERE id = $1");
        command.Parameters.AddWithValue(id);
        return await command.ExecuteScalarAsync(cancellationToken) as string;
    }

    public async Task<UserProfile?> ChangeUsernameAsync(int id, string username, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand("""
            UPDATE users SET username = $2 WHERE id = $1
            RETURNING id, username, email, avatar_jpeg IS NOT NULL, avatar_preset
            """);
        command.Parameters.AddWithValue(id);
        command.Parameters.AddWithValue(username);
        return await ReadProfileAsync(command, cancellationToken);
    }

    public async Task<bool> ChangePasswordAsync(int id, string currentHash, string newHash, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand("""
            UPDATE users SET passwordhash = $3, session_version = session_version + 1
            WHERE id = $1 AND passwordhash = $2
            """);
        command.Parameters.AddWithValue(id);
        command.Parameters.AddWithValue(currentHash);
        command.Parameters.AddWithValue(newHash);
        return await command.ExecuteNonQueryAsync(cancellationToken) == 1;
    }

    public async Task<bool> DeleteAccountAsync(int id, string currentHash, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        // Lock the parent rows before removing their children so concurrent inserts cannot leave new dependencies.
        await using var account = new NpgsqlCommand(
            "SELECT id FROM users WHERE id = $1 AND passwordhash = $2 FOR UPDATE", connection, transaction);
        account.Parameters.AddWithValue(id);
        account.Parameters.AddWithValue(currentHash);
        if (await account.ExecuteScalarAsync(cancellationToken) is null) return false;

        await using var reports = new NpgsqlCommand(
            "SELECT id FROM reports WHERE user_id = $1 ORDER BY id FOR UPDATE", connection, transaction);
        reports.Parameters.AddWithValue(id);
        var reportIds = new List<int>();
        await using (var reader = await reports.ExecuteReaderAsync(cancellationToken))
        {
            while (await reader.ReadAsync(cancellationToken)) reportIds.Add(reader.GetInt32(0));
        }

        await using var command = new NpgsqlCommand("""
            WITH removed_photos AS (
                DELETE FROM report_images WHERE user_id = @user_id OR report_id = ANY(@report_ids) RETURNING storage_key
            )
            INSERT INTO account_photo_cleanup (storage_key) SELECT storage_key FROM removed_photos ON CONFLICT DO NOTHING;
            DELETE FROM likes WHERE user_id = @user_id OR report_id = ANY(@report_ids);
            DELETE FROM comments WHERE user_id = @user_id OR report_id = ANY(@report_ids);
            DELETE FROM report_status_history WHERE report_id = ANY(@report_ids);
            UPDATE report_status_history SET actor_id = NULL WHERE actor_id = @user_id;
            DELETE FROM report_moderation_history WHERE report_id = ANY(@report_ids);
            DELETE FROM reports WHERE user_id = @user_id;
            DELETE FROM users WHERE id = @user_id;
            """, connection, transaction);
        command.Parameters.AddWithValue("user_id", id);
        command.Parameters.AddWithValue("report_ids", reportIds.ToArray());
        await command.ExecuteNonQueryAsync(cancellationToken);
        await transaction.CommitAsync(cancellationToken);
        return true;
    }
}
