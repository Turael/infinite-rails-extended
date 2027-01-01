"""Read the latest Infinite Rails save. Use --watch to follow saves."""
import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

root = Path.home() / "AppData/LocalLow/Intolm/InfiniteRails/Worlds"


def snapshot(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    print(datetime.fromtimestamp(path.stat().st_mtime), data["WorldData"]["WorldName"])
    for train in data["TrainSets"]:
        cars = train["TrainEntitiesDatas"]
        print("speed (raw)", train["speed"], "vehicles", len(cars))
        for car in cars:
            print("  ", {key: car.get(key) for key in (
                "TrainId", "MapChunkCoordinate", "MapLocalPosition",
                "BrakesAirPreassure", "Fuel", "Battery", "EngineTemperature")})
    print(flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    previous = None
    log = root.parent / "Player.log"
    offset = log.stat().st_size if args.watch and log.exists() else 0
    try:
        while True:
            try:
                if args.watch and log.exists():
                    with log.open("rb") as stream:
                        if log.stat().st_size < offset:
                            offset = 0
                        stream.seek(offset)
                        for line in stream:
                            if not line.endswith(b"\n"):
                                break
                            offset += len(line)
                            if any(tag in line for tag in (b"[TRAIN MANAGER]", b"[PLAYER POSITIONS]", b"World saved")):
                                print(re.sub(r"</?color[^>]*>", "", line.decode("utf8", "replace").strip()), flush=True)
                file = max(root.glob("*/world.json"), key=lambda p: p.stat().st_mtime_ns)
                version = file, file.stat().st_mtime_ns
                if version != previous:
                    snapshot(file)
                    previous = version
            except (OSError, ValueError, KeyError) as error:
                if not args.watch:
                    raise
                print(error, flush=True)
            if not args.watch:
                break
            time.sleep(1)
    except KeyboardInterrupt:
        pass
