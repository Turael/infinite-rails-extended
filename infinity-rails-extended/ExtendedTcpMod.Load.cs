using System;
using System.Collections.Generic;

public partial class ExtendedTcpMod
{
    // Live slots reflect loading and boarding before the next save.
    static object CaptureLoad(TrainEntity car)
    {
        if (car.TrainController == null)
            return null;
        var collection = car.TrainController.GetTransportSlots();
        if (collection == null || collection.Slots == null)
            return null;

        var cargo = new List<object>();
        int passengers = 0;
        foreach (var slot in collection.Slots)
        {
            if (slot == null || !slot.IsOccupied || slot.Item == null || slot.Item.Data == null)
                continue;

            var item = slot.Item.Data;
            if (item.Type == TransportType.PASSANGERS)
            {
                passengers++;
                continue;
            }
            if (item.Type == TransportType.NONE)
                continue;

            float capacity = slot.GetCapacityMass();
            cargo.Add(new
            {
                slot = slot.SlotIndex,
                type = item.Type.ToString(),
                mass = item.Mass,
                capacity = capacity > 0 ? (float?)capacity : null,
                fillPercent = capacity > 0 ? (float?)(100f * item.Mass / capacity) : null
            });
        }
        return new { passengers, cargo };
    }
}
