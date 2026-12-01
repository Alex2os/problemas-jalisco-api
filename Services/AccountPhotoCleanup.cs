using Npgsql;

namespace JaliscoProblemsAPI.Services;

public sealed class AccountPhotoCleanup(
    NpgsqlDataSource dataSource, IReportPhotoStorage storage, ILogger<AccountPhotoCleanup> logger) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(5));
        try
        {
            while (await timer.WaitForNextTickAsync(stoppingToken))
            {
                try { await RemoveBatchAsync(stoppingToken); }
                catch (Exception error) when (error is NpgsqlException or TimeoutException)
                {
                    logger.LogWarning(error, "Account photo cleanup will retry.");
                }
            }
        }
        catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested) { }
    }

    private async Task RemoveBatchAsync(CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        await using var select = new NpgsqlCommand("""
            SELECT storage_key FROM account_photo_cleanup WHERE retry_after <= CURRENT_TIMESTAMP
            ORDER BY retry_after, storage_key LIMIT 50 FOR UPDATE SKIP LOCKED
            """, connection, transaction);
        var keys = new List<string>();
        await using (var reader = await select.ExecuteReaderAsync(cancellationToken))
        {
            while (await reader.ReadAsync(cancellationToken)) keys.Add(reader.GetString(0));
        }

        foreach (var key in keys)
        {
            var removed = false;
            try
            {
                // File.Delete succeeds when a previous attempt already removed the file.
                File.Delete(storage.PathFor(key));
                removed = true;
            }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException or InvalidOperationException)
            {
                logger.LogWarning(error, "Could not remove an account photo. Cleanup will retry.");
            }
            await using var finish = new NpgsqlCommand(removed
                ? "DELETE FROM account_photo_cleanup WHERE storage_key = $1"
                : "UPDATE account_photo_cleanup SET retry_after = CURRENT_TIMESTAMP + interval '5 minutes' WHERE storage_key = $1",
                connection, transaction);
            finish.Parameters.AddWithValue(key);
            await finish.ExecuteNonQueryAsync(cancellationToken);
        }
        await transaction.CommitAsync(cancellationToken);
    }
}
