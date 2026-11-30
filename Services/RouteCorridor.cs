using JaliscoProblemsAPI.Models;

namespace JaliscoProblemsAPI.Services;

public static class RouteCorridor
{
    private const double EarthRadius = 6_371_008.8;
    private const double CellSize = 500;

    public static double Distance(double latA, double lonA, double latB, double lonB)
    {
        const double radians = Math.PI / 180;
        var a = Math.Sin((latB - latA) * radians / 2);
        var b = Math.Sin((lonB - lonA) * radians / 2);
        return 2 * EarthRadius * Math.Asin(Math.Sqrt(Math.Clamp(a * a + Math.Cos(latA * radians) * Math.Cos(latB * radians) * b * b, 0, 1)));
    }

    public static (IReadOnlyList<CorridorReport> Reports, int Score) Match(RouteGeometry route,
        IReadOnlyList<RouteCandidate> candidates, string mode, CancellationToken ct)
    {
        var margin = mode switch { "car" => 50, "bike" => 35, _ => 30 };
        var origin = route.Polyline[0];
        const double metersPerDegree = EarthRadius * Math.PI / 180;
        var lonScale = metersPerDegree * Math.Cos(origin[1] * Math.PI / 180);
        (double X, double Y) Project(double lon, double lat) => ((lon - origin[0]) * lonScale, (lat - origin[1]) * metersPerDegree);
        static int Cell(double value) => (int)Math.Floor(value / CellSize);

        var indexed = new Dictionary<(int X, int Y), List<Segment>>();
        var previous = Project(origin[0], origin[1]);
        var distanceFromStart = 0d;
        foreach (var point in route.Polyline.Skip(1))
        {
            ct.ThrowIfCancellationRequested();
            var next = Project(point[0], point[1]);
            var dx = next.X - previous.X;
            var dy = next.Y - previous.Y;
            var length = Math.Sqrt(dx * dx + dy * dy);
            if (length == 0) continue;
            // Subdivide long segments before indexing so a diagonal never fills its entire bounding rectangle.
            var parts = (int)Math.Ceiling(length / CellSize);
            for (var part = 0; part < parts; part++)
            {
                var segment = new Segment(previous.X + dx * part / parts, previous.Y + dy * part / parts,
                    dx / parts, dy / parts, length / parts, distanceFromStart + length * part / parts);
                for (var x = Cell(Math.Min(segment.X, segment.X + segment.Dx) - margin);
                    x <= Cell(Math.Max(segment.X, segment.X + segment.Dx) + margin); x++)
                for (var y = Cell(Math.Min(segment.Y, segment.Y + segment.Dy) - margin);
                    y <= Cell(Math.Max(segment.Y, segment.Y + segment.Dy) + margin); y++)
                {
                    if (!indexed.TryGetValue((x, y), out var cell)) indexed[(x, y)] = cell = [];
                    cell.Add(segment);
                }
            }
            distanceFromStart += length;
            previous = next;
        }

        var matched = new List<CorridorReport>();
        foreach (var candidate in candidates)
        {
            ct.ThrowIfCancellationRequested();
            var (x, y) = Project(candidate.Longitude, candidate.Latitude);
            if (!indexed.TryGetValue((Cell(x), Cell(y)), out var segments)) continue;
            var closest = double.PositiveInfinity;
            var progress = 0d;
            foreach (var segment in segments)
            {
                var fraction = Math.Clamp(((x - segment.X) * segment.Dx + (y - segment.Y) * segment.Dy) /
                    (segment.Length * segment.Length), 0, 1);
                var dx = x - segment.X - fraction * segment.Dx;
                var dy = y - segment.Y - fraction * segment.Dy;
                var squared = dx * dx + dy * dy;
                if (squared >= closest) continue;
                closest = squared;
                progress = segment.Offset + fraction * segment.Length;
            }
            if (closest <= margin * margin)
                matched.Add(new CorridorReport(candidate.Id, candidate.Title, candidate.Category, candidate.Latitude,
                    candidate.Longitude, (int)Math.Round(progress), (int)Math.Round(Math.Sqrt(closest))));
        }
        return (matched.OrderBy(item => item.DistanceFromStartMeters).ThenBy(item => item.Id).ToArray(),
            matched.Sum(item => Weight(item.Category, mode)));
    }

    private static int Weight(string category, string mode) => (category, mode) switch
    {
        ("baches", "bike") => 4,
        ("baches", "car") => 2,
        ("semaforos", "car" or "bike") => 3,
        ("agua", "bike" or "walk") => 2,
        ("alumbrado" or "arboles", "walk") => 2,
        _ => 1
    };

    private sealed record Segment(double X, double Y, double Dx, double Dy, double Length, double Offset);
}
