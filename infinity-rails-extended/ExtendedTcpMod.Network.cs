using System;
using System.Collections.Generic;

public partial class ExtendedTcpMod
{
    // Export both physical ports and the route selected by the simulation.
    static object Port(NetEnd end)
    {
        if (end == null)
            return null;
        var other = end.Connected;
        var rail = other == null ? null : other.Rail;
        return new { port = end.Order, link = other == null ? (long?)null : other.Order,
                     next = rail == null ? null : rail.LegacyId, first = other != null && other.IsFirstPoint,
                     blocked = end.Inactive || end.WheelStop ||
                               (other != null && (other.Inactive || other.WheelStop)) };
    }

    static object DetectorData(RailNetwork net, TrainManager manager)
    {
        var contacts = new List<object>();
        var registry = new List<object>();
        var unknown = new List<string>();
        foreach (var rail in net.Rails)
        {
            if (rail == null || rail.Removed)
                continue;
            if (rail.Axels == null)
            {
                unknown.Add(rail.LegacyId);
                continue;
            }
            foreach (var axle in rail.Axels)
            {
                var car = axle == null ? null : axle.TrainEntity;
                if (car == null || car.Data == null)
                {
                    unknown.Add(rail.LegacyId);
                    continue;
                }
                contacts.Add(new { path = rail.LegacyId, id = car.Data.TrainId.ToString() });
            }
        }
        foreach (var car in manager.AllEntityDatas)
        {
            if (car == null || car.Rigidized)
                continue;
            registry.Add(new { id = car.TrainId.ToString(), paths = new[] { car.Axel1Path, car.Axel2Path } });
        }
        return new { contacts, registry, unknown };
    }

    static object Devices()
    {
        var devices = new List<object>();
        foreach (var chunk in WorldHolder.World.ChunkObjects.Values)
        {
            if (chunk == null || chunk.worldObjects == null)
                continue;
            foreach (var obj in chunk.worldObjects)
            {
                if (obj == null || !ObjectTypeExtensions.IsTrainDetector(obj.ObjectType))
                    continue;
                var meta = TrackSectionService.DetectorData(obj);
                if (meta == null)
                    continue;
                var p = obj.LocalPosition;
                devices.Add(new { id = meta.DetectorID.ToString(), section = meta.Section,
                                  x = obj.ChunkX * 128.0 + p.x, y = p.y, z = obj.ChunkY * 128.0 + p.z });
            }
        }
        return devices;
    }

    static object Wrecks(TrainManager manager, RailNetwork net)
    {
        var sets = new List<object>();
        foreach (var train in manager.RigidizedTrainSets)
        {
            if (train == null || train.TrainEntities == null || train.TrainEntities.Count == 0)
                return null;
            var cars = new List<object>();
            foreach (var car in train.TrainEntities)
            {
                if (car == null || car.Data == null || !car.Data.Rigidized || !(car.lenght > 0))
                    return null;
                var p = RailNetworkService.FromFrame(car.ObstaclePosition);
                double radius = car.lenght / 2.0 + 10;
                var paths = new List<string>();
                foreach (var rail in net.Rails)
                {
                    if (rail == null || rail.Removed)
                        continue;
                    double length = rail.Length * Math.Abs(rail.Scale);
                    if (!(length > 0) || Double.IsInfinity(length))
                        return null;
                    // A point on the rail cannot be farther than its arc length
                    // from the first end. Sample nearby curves every two metres.
                    var end = rail.FirstEnd.Position;
                    if (Math.Abs(end.X - p.X) > length + radius + 2 ||
                        Math.Abs(end.Z - p.Z) > length + radius + 2)
                        continue;
                    int steps = Math.Max(1, (int)Math.Ceiling(length / 2));
                    for (int i = 0; i <= steps; i++)
                    {
                        var q = rail.PointAt(rail.Length * ((float)i / steps), false);
                        double dx = p.X - q.X, dz = p.Z - q.Z;
                        double distance = dx * dx + dz * dz;
                        if (Double.IsNaN(distance) || Double.IsInfinity(distance))
                            return null;
                        if (distance <= (radius + 1) * (radius + 1))
                        {
                            paths.Add(rail.LegacyId);
                            break;
                        }
                    }
                }
                cars.Add(new { id = car.Data.TrainId.ToString(), reason = car.Data.DerailReason.ToString(),
                               x = p.X, z = p.Z, radius, paths });
            }
            sets.Add(cars);
        }
        return sets;
    }

    static object Network(TrainManager manager)
    {
        if (!RailNetworkService.IsBuilt)
            return null;
        var net = RailNetworkService.Current;
        if (net == null)
            return null;
        var tracks = new List<object>();
        foreach (var r in net.Rails)
        {
            if (r == null || r.Removed)
                continue;
            var piece = r.Piece == null ? null : r.Piece.Trackpiece;
            string group =
                piece != null && piece.PathID != null && piece.PathID.Count > 1 ? piece.PathID[0] : null;
            tracks.Add(new { id = r.LegacyId, length = r.Length, group, disabled = r.Inactive,
                             ends = new[] { Port(r.FirstEnd), Port(r.SecondEnd) } });
        }
        object detectors = null;
        try
        {
            detectors = DetectorData(net, manager);
        }
        catch (Exception)
        { /* Keep graph telemetry available. */
        }
        object devices = null;
        try
        {
            devices = Devices();
        }
        catch (Exception)
        { /* Fall back to the saved detector list. */
        }
        object wrecks = null;
        try
        {
            wrecks = Wrecks(manager, net);
        }
        catch (Exception)
        { /* Missing positions block automatic dispatch. */
        }
        return new { tracks,
                     detectors,
                     devices,
                     wrecks,
                     version = RailNetworkService.Version,
                     warnings = net.Warnings.Count,
                     unloaded = manager.UnloadedTrainSets.Count,
                     rigidized = manager.RigidizedTrainSets.Count };
    }
}
