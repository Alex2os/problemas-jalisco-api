using JaliscoProblemsAPI.Models;
using Npgsql;
using NpgsqlTypes;

namespace JaliscoProblemsAPI.Data.Repositories;

public enum CreateUserResult { Created, EmailExists, UsernameExists }

public sealed partial class UserRepository(NpgsqlDataSource dataSource)
{
    public async Task<CreateUserResult> CreateUserAsync(User user, int avatarPreset, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand("INSERT INTO users (username, email, passwordhash, avatar_preset) VALUES ($1, $2, $3, $4)");
        command.Parameters.AddWithValue(user.Username);
        command.Parameters.AddWithValue(user.Email);
        command.Parameters.AddWithValue(user.PasswordHash);
        command.Parameters.AddWithValue(NpgsqlDbType.Smallint, (short)avatarPreset);
        try
        {
            await command.ExecuteNonQueryAsync(cancellationToken);
            return CreateUserResult.Created;
        }
        catch (PostgresException exception) when (exception.SqlState == PostgresErrorCodes.UniqueViolation
            && exception.ConstraintName is "users_email_key" or "users_username_key")
        {
            return exception.ConstraintName == "users_email_key" ? CreateUserResult.EmailExists : CreateUserResult.UsernameExists;
        }
    }

    public async Task<User?> GetByEmailAsync(string email, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand("SELECT id, username, email, passwordhash, session_version FROM users WHERE email = $1");
        command.Parameters.AddWithValue(email);
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        if (!await reader.ReadAsync(cancellationToken)) return null;
        return new User
        {
            Id = reader.GetInt32(0), Username = reader.GetString(1),
            Email = reader.GetString(2), PasswordHash = reader.GetString(3), SessionVersion = reader.GetInt32(4)
        };
    }

    public async Task<UserProfile?> GetProfileAsync(int id, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand(
            "SELECT id, username, email, avatar_jpeg IS NOT NULL, avatar_preset FROM users WHERE id = $1");
        command.Parameters.AddWithValue(id);
        return await ReadProfileAsync(command, cancellationToken);
    }

    public async Task<UserProfile?> SetAvatarAsync(int id, byte[]? avatar, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand(
            "UPDATE users SET avatar_jpeg = $2 WHERE id = $1 RETURNING id, username, email, avatar_jpeg IS NOT NULL, avatar_preset");
        command.Parameters.AddWithValue(id);
        command.Parameters.AddWithValue(NpgsqlDbType.Bytea, (object?)avatar ?? DBNull.Value);
        return await ReadProfileAsync(command, cancellationToken);
    }

    public async Task<UserProfile?> SetAvatarPresetAsync(int id, int preset, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand(
            "UPDATE users SET avatar_preset = $2, avatar_jpeg = NULL WHERE id = $1 RETURNING id, username, email, avatar_jpeg IS NOT NULL, avatar_preset");
        command.Parameters.AddWithValue(id);
        command.Parameters.AddWithValue(NpgsqlDbType.Smallint, (short)preset);
        return await ReadProfileAsync(command, cancellationToken);
    }

    public async Task<UserAvatar?> GetAvatarAsync(int id, CancellationToken cancellationToken)
    {
        await using var command = dataSource.CreateCommand("SELECT avatar_jpeg, avatar_preset FROM users WHERE id = $1");
        command.Parameters.AddWithValue(id);
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken)
            ? new UserAvatar(reader.IsDBNull(0) ? null : reader.GetFieldValue<byte[]>(0), reader.IsDBNull(1) ? null : reader.GetInt16(1))
            : null;
    }

    private static async Task<UserProfile?> ReadProfileAsync(NpgsqlCommand command, CancellationToken cancellationToken)
    {
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken)
            ? new UserProfile(reader.GetInt32(0), reader.GetString(1), reader.GetString(2), reader.GetBoolean(3), reader.IsDBNull(4) ? null : reader.GetInt16(4))
            : null;
    }
}
