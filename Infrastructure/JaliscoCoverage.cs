using System.Text.Json;

namespace JaliscoProblemsAPI.Infrastructure;

public static partial class JaliscoCoverage
{
    public const string OutsideMessage = "Selecciona una ubicación dentro de Jalisco.";
    private const double BinSize = 0.025;
    private const double EdgeTolerance = 1e-10;
    private static readonly Polygon[] Polygons = Load();
    private static readonly Bounds Extent = new(Polygons.Min(p => p.Outer.Extent.West),
        Polygons.Min(p => p.Outer.Extent.South), Polygons.Max(p => p.Outer.Extent.East), Polygons.Max(p => p.Outer.Extent.North));

    public static string SearchViewbox { get; } =
        FormattableString.Invariant($"{Extent.West},{Extent.North},{Extent.East},{Extent.South}");

    public static bool Contains(double latitude, double longitude)
    {
        var point = new Point(longitude, latitude);
        return Extent.Contains(point) && Contains(Polygons, point);
    }

    private static bool Contains(Polygon[] polygons, Point point)
    {
        foreach (var polygon in polygons)
        {
            var outer = polygon.Outer.Locate(point);
            if (outer == Position.Boundary) return true;
            if (outer == Position.Inside && !polygon.Holes.Any(hole => hole.Locate(point) == Position.Inside)) return true;
        }
        return false;
    }

    private static Polygon[] Load()
    {
        using var stream = typeof(JaliscoCoverage).Assembly.GetManifestResourceStream("JaliscoBoundary")
            ?? throw new InvalidOperationException("Falta la geometría de cobertura de Jalisco.");
        using var json = JsonDocument.Parse(stream);
        return ReadGeometry(json.RootElement.GetProperty("features").EnumerateArray().Single().GetProperty("geometry"));
    }

    private static Polygon[] ReadGeometry(JsonElement geometry)
    {
        if (geometry.GetProperty("type").GetString() != "MultiPolygon")
            throw new InvalidOperationException("La geometría de Jalisco debe ser un MultiPolygon.");
        return geometry.GetProperty("coordinates").EnumerateArray().Select(polygon =>
        {
            var rings = polygon.EnumerateArray().Select(ring => new Ring(ring.EnumerateArray()
                .Select(point => new Point(point[0].GetDouble(), point[1].GetDouble())).ToArray())).ToArray();
            return new Polygon(rings[0], rings[1..]);
        }).ToArray();
    }

    private enum Position { Outside, Inside, Boundary }
    private readonly record struct Point(double X, double Y);
    private readonly record struct Bounds(double West, double South, double East, double North)
    {
        public bool Contains(Point point) =>
            point.X >= West && point.X <= East && point.Y >= South && point.Y <= North;
    }

    private sealed record Polygon(Ring Outer, Ring[] Holes);

    private sealed class Ring
    {
        public Bounds Extent { get; }
        private readonly List<(Point A, Point B)>[] _edges;

        public Ring(Point[] points)
        {
            if (points.Length < 4 || points[0] != points[^1]) throw new InvalidOperationException("El anillo de Jalisco debe estar cerrado.");
            Extent = new Bounds(points.Min(p => p.X), points.Min(p => p.Y), points.Max(p => p.X), points.Max(p => p.Y));
            _edges = Enumerable.Range(0, Bin(Extent.North) + 1).Select(_ => new List<(Point, Point)>()).ToArray();
            for (var i = 1; i < points.Length; i++)
            {
                var a = points[i - 1];
                var b = points[i];
                if (a == b) continue;
                for (var bin = Bin(Math.Min(a.Y, b.Y)); bin <= Bin(Math.Max(a.Y, b.Y)); bin++)
                    _edges[bin].Add((a, b));
            }
        }

        private int Bin(double latitude) => (int)Math.Floor((latitude - Extent.South) / BinSize);

        public Position Locate(Point point)
        {
            if (!Extent.Contains(point)) return Position.Outside;
            var inside = false;
            foreach (var (a, b) in _edges[Bin(point.Y)])
            {
                var dx = b.X - a.X;
                var dy = b.Y - a.Y;
                if (point.X >= Math.Min(a.X, b.X) - EdgeTolerance && point.X <= Math.Max(a.X, b.X) + EdgeTolerance
                    && point.Y >= Math.Min(a.Y, b.Y) - EdgeTolerance && point.Y <= Math.Max(a.Y, b.Y) + EdgeTolerance
                    && Math.Abs(dx * (point.Y - a.Y) - dy * (point.X - a.X)) <= EdgeTolerance * Math.Max(Math.Abs(dx), Math.Abs(dy)))
                    return Position.Boundary;
                if ((a.Y > point.Y) != (b.Y > point.Y) && point.X < a.X + dx * (point.Y - a.Y) / dy)
                    inside = !inside;
            }
            return inside ? Position.Inside : Position.Outside;
        }
    }
}
