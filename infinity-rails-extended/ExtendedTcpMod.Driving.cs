using System;
using System.Collections.Generic;

public partial class ExtendedTcpMod
{
    class Drive
    {
        public DieselEngine engine;
        public TrainSet train;
        public int world, value, gear, power, brake;
        public string mode, session;
        public float until, nextStep, holdingPower;
    }

    readonly Dictionary<string, Drive> drives = new Dictionary<string, Drive>();

    static DieselEngine Cab(TrainSet t)
    {
        if (t == null || t.State != TrainSetState.ACTIVE || t.TrainEntities == null)
            return null;
        DieselEngine found = null;
        foreach (var car in t.TrainEntities)
        {
            if (car == null || car.Data == null)
                return null;
            if (!car.IsEngine)
                continue;
            if (found != null || !(car.TrainEngine is DieselEngine))
                return null;
            found = (DieselEngine)car.TrainEngine;
        }
        return found != null && found.Data != null ? found : null;
    }

    static string Id(DieselEngine e)
    {
        return e.TrainEntity.Data.TrainId.ToString();
    }

    static void SetHandles(DieselEngine e, int power, int brake)
    {
        if (e.Data.RegulatorPercentage == power && e.Data.BreakPercentage == brake)
            return;
        if (power == 0)
            e.ChangeRegulator(0);
        e.ChangeBreak(brake);
        if (power > 0)
            e.ChangeRegulator(power);
        e.Update3DControlls();
        e.TrainEntity.Data.TrainSet.Stir();
    }

    static bool PassengerCar(TrainEntity car)
    {
        return car != null && car.TrainController != null && car.TransportTypes != null &&
               car.TransportTypes.Contains(TransportType.PASSANGERS);
    }

    static int OpenCars(TrainSet t)
    {
        int count = 0;
        foreach (var car in t.TrainEntities)
            if (PassengerCar(car) && car.TrainController.HasAnyOpenPassangerDoor())
                count++;
        return count;
    }

    readonly Dictionary<string, string> doorReports = new Dictionary<string, string>();
    // Diagnostic only: use the same cable chain and platform probes as the game.
    string DoorReport(TrainSet train, TrainEntity cab)
    {
        var linked = train.GetCableLinkedTrainInDirectionOf(cab);
        var reports = new List<string>();
        var camera = CameraManager.Instance == null ? null : CameraManager.Instance.GetActiveCamera(true);
        var loader = ChunkLoaderManager.Instance;
        foreach (var coach in train.TrainEntities)
        {
            if (!PassengerCar(coach))
                continue;
            var controller = coach.TrainController;
            var field = controller.GetType().GetField("_outsideInputDoors",
                                                      System.Reflection.BindingFlags.Instance |
                                                          System.Reflection.BindingFlags.NonPublic);
            var doors = field == null ? null : field.GetValue(controller) as List<OpenCloseController>;
            string report =
                "F" + coach.Data.TrainId +
                (linked.Contains(coach) ? ": Kabel verbunden" : ": keine Kabelverbindung zur Lok");
            if (doors == null)
                report += ", Türdaten unbekannt";
            else
            {
                int hits = 0, count = 0;
                foreach (var door in doors)
                {
                    if (door == null)
                        continue;
                    count++;
                    if (door.IsPlatformBelow())
                        hits++;
                }
                report += ", Bahnsteig erkannt an " + hits + "/" + count + " Türen";
            }
            var point = coach.SimulatedPosition;
            if (camera != null)
                report += ", Kamera " + Math.Round((camera.transform.position - point).magnitude) + " m";
            if (loader != null)
            {
                var chunk = ChunkService.GetChunkCoordinate(point, null);
                report += ", Bereich " + (loader.IsCoordinateFullyLoaded(chunk) ? "voll geladen"
                                          : loader.IsCoordinateLoaded(chunk)    ? "teilweise geladen"
                                                                                : "nicht geladen");
            }
            report += ", Wagen aktiv=" + coach.gameObject.activeInHierarchy;
            reports.Add(report);
        }
        return string.Join(" · ", reports.ToArray());
    }

    string Dispatch(Command cmd, TrainManager manager, float now)
    {
        foreach (var t in manager.ActiveTrainSets)
        {
            var e = Cab(t);
            if (e == null || Id(e) != cmd.id)
                continue;
            Drive old;
            drives.TryGetValue(cmd.id, out old);
            if (cmd.mode != "stop" && (old == null ? "" : old.session) != cmd.session)
                return "stale";
            var d = e.Data;
            if (cmd.mode == "stop")
            {
                SetHandles(e, 0, 100);
                drives.Remove(cmd.id);
            }
            else if (cmd.mode == "openDoors" || cmd.mode == "closeDoors")
            {
                if (old != null || Math.Abs(t.speed) > .01f || d.RegulatorPercentage != 0 ||
                    d.BreakPercentage < 100)
                    return "blocked";
                // Use the same cab and train-wide door controls as DieselPanel.
                if (cmd.mode == "openDoors")
                {
                    t.OpenAllDoors(e.TrainEntity);
                    int opened = OpenCars(t);
                    context.Log("Doors F" + cmd.id + ": " + opened + "/" +
                                t.TrainEntities.FindAll(PassengerCar).Count + " coaches open");
                    doorReports.Remove(cmd.id);
                    try
                    {
                        string report = DoorReport(t, e.TrainEntity);
                        if (opened == 0)
                            doorReports[cmd.id] = report;
                        context.Log("Doors F" + cmd.id + " open=" + opened + " · " + report);
                    }
                    catch (Exception ex)
                    {
                        context.LogWarning("Platform diagnostic: " + ex.Message);
                    }
                }
                else
                    t.CloseAllDoors(e.TrainEntity);
            }
            else if (cmd.mode == "release")
            {
                e.ChangeRegulator(0);
                drives.Remove(cmd.id);
                e.Update3DControlls();
            }
            else if (cmd.mode == "gear")
            {
                if (cmd.value < 0 || cmd.value > 2 || old != null || Math.Abs(t.speed) > .01f ||
                    d.RegulatorPercentage != 0)
                    return "blocked";
                e.ChangeGear(cmd.value);
                e.Update3DControlls();
            }
            else
            {
                bool cruise = cmd.mode == "cruise";
                if (cruise ? cmd.value < 1 || cmd.value > 120
                           : cmd.mode != "manual" || cmd.value < -100 || cmd.value > 100)
                    return "invalid";
                if (cmd.value > 0 && (!d.IsRunning || d.GearStickPosition == 1 || OpenCars(t) > 0 ||
                                      AirBrakesSystem.IsEmergencyBrakePulledIn(t)))
                    return "blocked";
                drives[cmd.id] = new Drive { engine = e,
                                             train = t,
                                             world = cmd.worldId,
                                             mode = cmd.mode,
                                             value = cmd.value,
                                             session = cmd.nonce,
                                             until = now + 5,
                                             gear = d.GearStickPosition,
                                             power = d.RegulatorPercentage,
                                             brake = d.BreakPercentage };
            }
            return "ok";
        }
        return "missing";
    }

    static bool CanControl()
    {
        return !ApplicationManager.IsPureServer() && ApplicationManager.IsSinglePlayer();
    }

    void UpdateDrives()
    {
        if (drives.Count == 0)
            return;
        var world = WorldHolder.World;
        var manager = TrainManager.Instance;
        float now = UnityEngine.Time.realtimeSinceStartup;
        foreach (var id in new List<string>(drives.Keys))
        {
            var drive = drives[id];
            try
            {
                if (!CanControl() || world == null || world.WorldData == null || !world.WorldData.Loaded ||
                    world.WorldData.WorldID != drive.world || manager == null || drive.engine == null)
                {
                    drives.Remove(id);
                    continue;
                }
                var engine = drive.engine;
                var motor = engine.Data;
                if (!manager.ActiveTrainSets.Contains(drive.train) || Cab(drive.train) != engine || now > drive.until ||
                    (drive.value > 0 && (!motor.IsRunning || OpenCars(drive.train) > 0 ||
                                     AirBrakesSystem.IsEmergencyBrakePulledIn(drive.train))))
                {
                    SetHandles(engine, 0, 100);
                    drives.Remove(id);
                    continue;
                }
                if (motor.RegulatorPercentage != drive.power || motor.BreakPercentage != drive.brake ||
                    motor.GearStickPosition != drive.gear)
                {
                    drives.Remove(id);
                    continue;
                }
                float tick = UnityEngine.Time.time;
                if (tick < drive.nextStep)
                    continue;
                float dt = drive.nextStep == 0 ? 0 : Math.Min(.5f, tick - drive.nextStep + .2f);
                drive.nextStep = tick + .2f;
                int effort = drive.mode == "manual"
                                 ? drive.value
                                 : Effort(drive.value, Math.Abs(drive.train.speed) * 3.6f, dt, ref drive.holdingPower);
                drive.power = Math.Max(0, effort);
                drive.brake = Math.Max(0, -effort);
                SetHandles(engine, drive.power, drive.brake);
            }
            catch (Exception ex)
            {
                drives.Remove(id);
                context.LogWarning(ex.Message);
                try
                {
                    SetHandles(drive.engine, 0, 100);
                }
                catch (Exception err)
                {
                    context.LogWarning(err.Message);
                }
            }
        }
    }

    static int Effort(int target, float speed, float dt, ref float holdingPower)
    {
        float error = target - speed;
        // Learn steady traction only while the regulator has headroom.
        float proportional = 9f * error;
        if (error < 0 || proportional + holdingPower < 100)
            holdingPower = Math.Max(0f, Math.Min(100f, holdingPower + 1.5f * error * dt));
        if (error < -2f)
            return Math.Max(-100, (int)(10f * error));
        float demand = holdingPower + proportional;
        if (error < 0)
            demand = Math.Min(demand, 50f * (error + 2f));
        return (int)Math.Round(Math.Min(100f, Math.Max(0f, demand)));
    }
}
