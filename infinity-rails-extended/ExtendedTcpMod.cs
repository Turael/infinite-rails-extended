using System;
using System.IO;
using System.Security.Cryptography;
using System.Threading;
using InfiniteRails.Modding;

public partial class ExtendedTcpMod : IMod
{
    ModContext context;
    readonly LocalEndpoint endpoint = new LocalEndpoint();
    float nextTelemetryTime;

    public void OnLoad(ModContext mod)
    {
        context = mod;
        Directory.CreateDirectory(mod.DataFolder);
        string file = Path.Combine(mod.DataFolder, "session.key");
        byte[] random = new byte[32];
        using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(random);
        string key = Convert.ToBase64String(random);
        endpoint.Start(65005, key, Receive);
        try
        {
            File.WriteAllText(file, key);
        }
        catch
        {
            endpoint.Stop();
            throw;
        }
        mod.OnUpdate += Update;
        mod.OnQuit += endpoint.Stop;
        mod.OnWorldClosed += Clear;
        mod.Log("TCP 127.0.0.1:65005, session key file: " + file);
    }

    void Clear()
    {
        endpoint.Clear();
        clockManager = null;
        Interlocked.Exchange(ref pending, null);
        drives.Clear();
        doorReports.Clear();
        receipts.Clear();
        receiptOrder.Clear();
        result = null;
        lastNonce = null;
        nextTelemetryTime = 0;
    }

    void Update()
    {
        UpdateDrives();

        float now = UnityEngine.Time.realtimeSinceStartup;
        if (now < nextTelemetryTime)
            return;
        nextTelemetryTime = now + 0.5f;
        try
        {
            var manager = TrainManager.Instance;
            if (manager == null || manager.ActiveTrainSets == null)
                return;
            var world = WorldHolder.World;
            ProcessCommands(world, manager, now);
            PublishTelemetry(world, manager);
        }
        catch (Exception e)
        {
            nextTelemetryTime = now + 10;
            context.LogWarning(e.Message);
        }
    }
}
