namespace JaliscoProblemsAPI.Services;

public interface IReportPhotoStorage
{
    Task<StoredPhoto> SaveAsync(IFormFile file, CancellationToken cancellationToken);
    string PathFor(string key);
    void Delete(string key);
}
public sealed record StoredPhoto(string Key, int Size);

// Store only freshly encoded JPEG pixels: filenames, metadata and uploaded bytes are never served.
public sealed class ReportPhotoStorage : IReportPhotoStorage
{
    public const int MaxBytes = PhotoImage.MaxBytes;
    private readonly string root;
    private readonly ILogger<ReportPhotoStorage> logger;
    public ReportPhotoStorage(IConfiguration config, IWebHostEnvironment environment, ILogger<ReportPhotoStorage> logger)
    {
        this.logger = logger;
        var configured = config["PhotoStorage:RootPath"];
        if (string.IsNullOrWhiteSpace(configured) && !environment.IsDevelopment())
            throw new InvalidOperationException("Configure PhotoStorage:RootPath to a persistent, writable absolute directory.");
        root = string.IsNullOrWhiteSpace(configured)
            ? Path.Combine(environment.ContentRootPath, "App_Data", "report-photos")
            : configured;
        if (!Path.IsPathFullyQualified(root)) throw new InvalidOperationException("PhotoStorage:RootPath must be absolute.");
        Directory.CreateDirectory(root);
    }
    public string PathFor(string key)
    {
        if (key.Length != 36 || !key.EndsWith(".jpg", StringComparison.Ordinal) || !Guid.TryParseExact(key[..32], "N", out _))
            throw new InvalidOperationException("Invalid internal storage key.");
        return Path.Combine(root, key);
    }
    public void Delete(string key)
    {
        try { File.Delete(PathFor(key)); }
        catch (IOException error) { logger.LogWarning(error, "Photo cleanup failed for {StorageKey}", key); }
        catch (UnauthorizedAccessException error) { logger.LogWarning(error, "Photo cleanup permission failure for {StorageKey}", key); }
    }
    public static byte[] Normalize(byte[] bytes) => PhotoImage.Normalize(bytes);

    public async Task<StoredPhoto> SaveAsync(IFormFile file, CancellationToken cancellationToken)
    {
        var encoded = await PhotoImage.ReadAndNormalizeAsync(file, cancellationToken);
        var key = Guid.NewGuid().ToString("N") + ".jpg";
        try { await File.WriteAllBytesAsync(PathFor(key), encoded, cancellationToken); }
        catch { Delete(key); throw; }
        return new StoredPhoto(key, encoded.Length);
    }
}
