using JaliscoProblemsAPI.Models;

namespace JaliscoProblemsAPI.Services;

public static class ReportHotspots
{
    private const double EarthRadius = 6_371_008.8;
    private const double NeighborDistance = 300;
    private const int MinimumPoints = 3;
    private const int Noise = -1;

    public static IReadOnlyList<ReportHotspot> Find(IReadOnlyList<HotspotCandidate> candidates, DateTime now, CancellationToken ct)
    {
        var cells = new Dictionary<(int X, int Y, int Z), List<int>>();
        var coordinates = candidates.Select(c => Cell(c.Point)).ToArray();
        for (var i = 0; i < candidates.Count; i++)
        {
            if (!cells.TryGetValue(coordinates[i], out var bucket)) cells[coordinates[i]] = bucket = [];
            bucket.Add(i);
        }

        List<int> Neighbors(int index)
        {
            ct.ThrowIfCancellationRequested();
            var (x, y, z) = coordinates[index];
            var result = new List<int>();
            for (var dx = -1; dx <= 1; dx++)
            for (var dy = -1; dy <= 1; dy++)
            for (var dz = -1; dz <= 1; dz++)
            {
                if (!cells.TryGetValue((x + dx, y + dy, z + dz), out var bucket)) continue;
                foreach (var other in bucket)
                    if (Distance(candidates[index].Point, candidates[other].Point) <= NeighborDistance)
                        result.Add(other);
            }
            return result;
        }

        // Zero denotes unseen. Each queued index is assigned once, including points previously marked as noise.
        var labels = new int[candidates.Count];
        var result = new List<ReportHotspot>();
        for (var i = 0; i < candidates.Count; i++)
        {
            if (labels[i] != 0) continue;
            var neighbors = Neighbors(i);
            if (neighbors.Count < MinimumPoints)
            {
                labels[i] = Noise;
                continue;
            }

            var label = result.Count + 1;
            labels[i] = label;
            var members = new List<HotspotCandidate> { candidates[i] };
            var queue = new Queue<int>();
            void AddNeighbors(List<int> nearby)
            {
                foreach (var index in nearby)
                {
                    if (labels[index] > 0) continue;
                    if (labels[index] == 0) queue.Enqueue(index);
                    labels[index] = label;
                    members.Add(candidates[index]);
                }
            }

            AddNeighbors(neighbors);
            while (queue.TryDequeue(out var index))
            {
                var nearby = Neighbors(index);
                if (nearby.Count >= MinimumPoints) AddNeighbors(nearby);
            }

            var points = members.Select(c => c.Point).OrderBy(p => p.Id).ToArray();
            var center = new HotspotPoint(points[0].Id, points.Average(p => p.Latitude), points.Average(p => p.Longitude));
            var category = members.GroupBy(c => c.Category).OrderByDescending(g => g.Count())
                .ThenBy(g => g.Key, StringComparer.Ordinal).First().Key;
            var score = members.Sum(c => 1 + (c.CreatedAt is { } date ? Math.Clamp((now - date).TotalDays / 30, 0, 1) : 0));
            result.Add(new ReportHotspot(center.Id, center.Latitude, center.Longitude,
                (int)Math.Ceiling(points.Max(p => Distance(center, p))), points.Length, category,
                members.Min(c => c.CreatedAt), Math.Round(score, 2), points));
        }

        return result.OrderByDescending(zone => zone.Score).ThenBy(zone => zone.Id).ToArray();
    }

    private static (int, int, int) Cell(HotspotPoint point)
    {
        // A chord within NeighborDistance can only reach the current Cartesian cell or its neighbors.
        var latitude = Radians(point.Latitude);
        var longitude = Radians(point.Longitude);
        var scale = EarthRadius / NeighborDistance;
        return ((int)Math.Floor(scale * Math.Cos(latitude) * Math.Cos(longitude)),
            (int)Math.Floor(scale * Math.Cos(latitude) * Math.Sin(longitude)),
            (int)Math.Floor(scale * Math.Sin(latitude)));
    }

    private static double Distance(HotspotPoint a, HotspotPoint b)
    {
        var latitude = Math.Sin(Radians(b.Latitude - a.Latitude) / 2);
        var longitude = Math.Sin(Radians(b.Longitude - a.Longitude) / 2);
        var h = latitude * latitude + Math.Cos(Radians(a.Latitude)) * Math.Cos(Radians(b.Latitude)) * longitude * longitude;
        return 2 * EarthRadius * Math.Asin(Math.Sqrt(Math.Clamp(h, 0, 1)));
    }

    private static double Radians(double value) => value * Math.PI / 180;
}
