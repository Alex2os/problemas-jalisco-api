namespace JaliscoProblemsAPI.Services;

public sealed class AvatarPresets
{
    private const string Folder = "ajolote_imagenes";
    private readonly string root = Path.Combine(AppContext.BaseDirectory, Folder);
    public IReadOnlyList<int> Ids { get; } = Array.AsReadOnly(Enumerable.Range(1, 8).ToArray());

    public int ForNewUser() => Ids[Random.Shared.Next(Ids.Count)];

    public int Resolve(int userId, int? selected) =>
        selected is int id && Ids.Contains(id) ? id : Ids[(userId - 1) % Ids.Count];

    public string PathFor(int id) => Path.Combine(root, $"ajolote_perfil_{id}.jpeg");
}
