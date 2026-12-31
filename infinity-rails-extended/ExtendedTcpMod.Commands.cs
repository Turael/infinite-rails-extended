using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;
using Newtonsoft.Json;

public partial class ExtendedTcpMod
{
    class Command
    {
        public string id, nonce, mode, session;
        public string[] pulse;
        public Command[] batch;
        public int value;
        public int worldId, expected, target;
        public long expires;
    }

    const int MaxBatchSize = 64;
    const int ReceiptCapacity = 512;

    // The TCP thread queues one reply. Only the game thread applies it.
    Command pending;
    string lastNonce;
    object result;
    readonly Dictionary<string, string> receipts = new Dictionary<string, string>();
    readonly Queue<string> receiptOrder = new Queue<string>();

    void ApplyBatch(Command cmd, World world, TrainManager manager)
    {
        if (cmd.batch == null)
            return;
        foreach (var item in cmd.batch)
        {
            if (item == null || item.nonce == null || receipts.ContainsKey(item.nonce))
                continue;
            string status = TryApply(item, world, manager);
            receipts[item.nonce] = status;
            receiptOrder.Enqueue(item.nonce);
            if (receiptOrder.Count > ReceiptCapacity)
                receipts.Remove(receiptOrder.Dequeue());
        }
    }

    string Apply(Command cmd, World world, TrainManager manager)
    {
        if (DateTime.UtcNow.Ticks / 10000 - 62135596800000L > cmd.expires)
            return "expired";
        if (!CanControl() || world.WorldData.WorldID != cmd.worldId || ChunksObjectManager.Instance == null ||
            !world.WorldData.Loaded)
            return "blocked";
        if (cmd.mode != null)
            return Dispatch(cmd, manager, UnityEngine.Time.realtimeSinceStartup);
        foreach (var chunk in world.ChunkObjects.Values)
        {
            if (chunk == null || chunk.trackObjects == null)
                continue;
            foreach (var piece in chunk.trackObjects)
            {
                if (piece == null || piece.PathID == null || piece.PathID.Count < 2 ||
                    piece.PathID[0] != cmd.id)
                    continue;
                if (!piece.TrackpieceType.ToString().StartsWith("SWITCH") || cmd.target < 0 ||
                    cmd.target >= RailTypeExtensions.SwitchStateCount(piece.TrackpieceType))
                    return "invalid";
                byte old = piece.State;
                if (old != cmd.expected || old == cmd.target)
                    return "stale";
                if (manager.IsAnyTrainOnPaths(piece.PathID))
                    return "occupied";
                // Same guard flags and rollback as RailSwitch.RequestState.
                bool accepted = false;
                try
                {
                    piece.State = (byte)cmd.target;
                    accepted = ChunksObjectManager.Instance.ChangeTrackpieceState(piece, true, true, false,
                                                                                  false, old);
                    return accepted && piece.State == cmd.target ? "ok" : "refused";
                }
                finally
                {
                    if (!accepted)
                        piece.State = old;
                }
            }
        }
        return "missing";
    }

    void Receive(string line)
    {
        var cmd = JsonConvert.DeserializeObject<Command>(line, new JsonSerializerSettings { MaxDepth = 8 });
        if (cmd == null || (cmd.batch != null && cmd.batch.Length > MaxBatchSize))
            throw new InvalidDataException();
        if (Interlocked.CompareExchange(ref pending, cmd, null) != null)
            throw new InvalidDataException("Command pending");
    }

    void ProcessCommands(World world, TrainManager manager, float now)
    {
        var cmd = Interlocked.Exchange(ref pending, null);
        if (cmd == null)
            return;

        if (cmd.pulse != null)
            foreach (var drive in drives.Values)
                if (drive.world == cmd.worldId && drive.until >= now && Array.IndexOf(cmd.pulse, drive.session) >= 0)
                    drive.until = now + 4;
        ApplyBatch(cmd, world, manager);
        if (cmd.nonce != null && cmd.nonce != lastNonce)
        {
            lastNonce = cmd.nonce;
            string status = TryApply(cmd, world, manager);
            result = new { nonce = cmd.nonce, status };
        }
    }

    string TryApply(Command command, World world, TrainManager manager)
    {
        if (world == null || world.WorldData == null || world.ChunkObjects == null)
            return "blocked";
        try
        {
            return Apply(command, world, manager);
        }
        catch (Exception error)
        {
            context.LogWarning(error.Message);
            return "error";
        }
    }
}
