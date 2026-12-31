using System;
using System.Collections.Generic;

public partial class ExtendedTcpMod
{
    static object Axle(VirtualAxel a)
    {
        if (a == null || !a.HasRail)
            return null;
        return new { path = a.RailId, distance = a.DistanceTravelled, reversed = a.ReversedPathDirection };
    }

    object CaptureCab(TrainSet train, DieselEngine engine)
    {
        string id = Id(engine);
        Drive active;
        drives.TryGetValue(id, out active);
        var motor = engine.Data;
        string doorReport;
        if (Math.Abs(train.speed) > .01f || OpenCars(train) > 0)
            doorReports.Remove(id);
        doorReports.TryGetValue(id, out doorReport);
        return new { id,
                     customName = engine.TrainEntity.Data.CustomName,
                     model = engine.TrainEntity.TrainEntityType.ToString(),
                     speed = Math.Abs(train.speed) * 3.6f,
                     power = motor.RegulatorPercentage,
                     brake = motor.BreakPercentage,
                     gear = motor.GearStickPosition,
                     doorControl = true,
                     doorReport,
                     passengerCars = train.TrainEntities.FindAll(PassengerCar).Count,
                     openCars = OpenCars(train),
                     running = motor.IsRunning,
                     session = active == null ? null : active.session,
                     mode = active == null ? null : active.mode,
                     value = active == null ? 0 : active.value };
    }

    object CaptureTrain(TrainSet train)
    {
        var vehicles = new List<object>();
        foreach (var car in train.TrainEntities)
        {
            if (car == null || car.Data == null)
                continue;
            var d = car.Data;
            var p = car.SimulatedPosition;
            object[] axles = null;
            try
            {
                axles = new[] { Axle(car._firstAxel), Axle(car._secondAxel) };
            }
            catch (Exception ex)
            {
                context.LogWarning(ex.Message);
            }
            vehicles.Add(new { id = d.TrainId, rotated = d.Rotated, length = car.lenght, axles,
                               position = new { x = p.x, y = p.y, z = p.z }, fuelRaw = d.Fuel,
                               batteryRaw = d.Battery, brakePressureRaw = d.BrakesAirPreassure,
                               load = ReadOptional(() => CaptureLoad(car)),
                               engineTemperatureRaw = d.EngineTemperature });
        }
        return new { speedKmh = train.speed * 3.6f, vehicles, expectedCars = train.TrainEntities.Count };
    }

    object CaptureSwitches(World world, List<object> cabs)
    {
        object switches = null;
        if (world != null && world.WorldData != null && world.ChunkObjects != null)
        {
            var states = new Dictionary<string, int>();
            var counts = new Dictionary<string, int>();
            foreach (var chunk in world.ChunkObjects.Values)
            {
                if (chunk == null || chunk.trackObjects == null)
                    continue;
                foreach (var piece in chunk.trackObjects)
                {
                    if (piece == null || piece.PathID == null || piece.PathID.Count < 2 ||
                        String.IsNullOrEmpty(piece.PathID[0]))
                        continue;
                    states[piece.PathID[0]] = piece.State;
                    if (piece.TrackpieceType.ToString().StartsWith("SWITCH"))
                        counts[piece.PathID[0]] = RailTypeExtensions.SwitchStateCount(piece.TrackpieceType);
                }
            }
            switches = new { worldId = world.WorldData.WorldID,
                             states,
                             counts,
                             result,
                             cabs,
                             receipts = new Dictionary<string, string>(receipts),
                             control = CanControl() && world.WorldData.Loaded };
        }

        return switches;
    }

    void PublishTelemetry(World world, TrainManager manager)
    {
        var cabs = new List<object>();
        var trains = new List<object>();
        object network = null;
        try
        {
            if (world != null && world.WorldData != null && world.WorldData.Loaded)
                network = Network(manager);
        }
        catch (Exception ex)
        {
            context.LogWarning(ex.Message);
        }
        foreach (var train in manager.ActiveTrainSets)
        {
            if (train == null || train.TrainEntities == null)
                continue;

            var engine = Cab(train);
            if (engine != null)
                cabs.Add(CaptureCab(train, engine));
            trains.Add(CaptureTrain(train));
        }
        var switches = CaptureSwitches(world, cabs);
        endpoint.Publish(
            new { trains, switches, network, world = ReadOptional(() => CaptureWorld(world)),
                  duplex = true, dedicated = ApplicationManager.IsPureServer() });
    }
}
