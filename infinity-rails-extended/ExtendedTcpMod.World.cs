using System;
using System.Collections.Generic;
using System.Globalization;

public partial class ExtendedTcpMod
{
    // Optional telemetry must never interrupt the command/response cycle.
    object ReadOptional(Func<object> read)
    {
        try
        {
            return read();
        }
        catch (Exception error)
        {
            context.LogWarning(error.Message);
            return null;
        }
    }

    static int? LocalBalance(WorldData data)
    {
        // GetMyPlayerData creates a player if the name is missing.
        if (ApplicationManager.IsPureServer() || data.PlayerDatas == null ||
            String.IsNullOrEmpty(ApplicationManager.PlayerName))
            return null;

        PlayerData player;
        if (!data.PlayerDatas.TryGetValue(ApplicationManager.PlayerName, out player) || player == null)
            return null;
        return player.MoneyBalance;
    }

    TimeWeatherManager clockManager;

    object CaptureClock(TimeWeatherData saved)
    {
        // Instance can create a controller. Only observe an existing one.
        if (clockManager == null && !ApplicationManager.IsPureServer())
            clockManager = UnityEngine.Object.FindAnyObjectByType<TimeWeatherManager>();

        var clock = clockManager == null ? saved : clockManager.GetActualData();
        if (clock == null)
            return null;

        return new
        {
            live = clockManager != null,
            date = clock.Date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
            hour = clock.HourTimeLine,
            weather = clock.GetWeatherName(),
            weatherIndex = clock.WeatherIndex,
            snowDepth = clock.SnowDepth
        };
    }

    static object CaptureStations(WorldData data)
    {
        if (data.Passengers == null || data.Passengers.Stations == null)
            return null;

        var stations = new List<object>();
        foreach (var station in data.Passengers.Stations)
        {
            if (station == null)
                continue;
            stations.Add(new
            {
                id = station.Id,
                name = station.Name,
                type = station.Type.ToString(),
                cityId = station.CityId,
                x = station.ChunkX * 128.0 + station.LocalX,
                y = station.LocalY,
                z = station.ChunkY * 128.0 + station.LocalZ
            });
        }
        return stations;
    }

    static object CaptureSignals(WorldData data)
    {
        if (data.SignalsData == null)
            return null;

        var signals = new List<object>();
        foreach (var entry in data.SignalsData)
        {
            var signal = entry.Value;
            if (signal == null)
                continue;
            signals.Add(new
            {
                id = entry.Key,
                name = signal.Name,
                state = signal.State.ToString(),
                mode = signal.Mode.ToString(),
                mainSignal = signal.MainSignal
            });
        }
        return signals;
    }

    static object CaptureIndustries()
    {
        var manager = IndustryManager.Existing;
        if (manager == null || manager.All == null)
            return null;

        var industries = new List<object>();
        foreach (var industry in manager.All)
        {
            if (industry == null || industry.Building == null)
                continue;
            var building = industry.Building;
            var position = building.LocalPosition;
            industries.Add(new
            {
                type = building.ObjectType.ToString(),
                state = industry.BuildingState.ToString(),
                progressRaw = industry.Progress,
                missingType = industry.MissingType.ToString(),
                x = building.ChunkX * 128.0 + position.x,
                y = position.y,
                z = building.ChunkY * 128.0 + position.z
            });
        }
        return industries;
    }

    object CaptureWorld(World world)
    {
        if (world == null || world.WorldData == null || !world.WorldData.Loaded)
            return null;

        var data = world.WorldData;
        return new
        {
            name = data.WorldName,
            clock = ReadOptional(() => CaptureClock(data.TimeWeatherData)),
            balance = ReadOptional(() => LocalBalance(data)),
            stations = ReadOptional(() => CaptureStations(data)),
            signals = ReadOptional(() => CaptureSignals(data)),
            industries = ReadOptional(CaptureIndustries)
        };
    }
}
