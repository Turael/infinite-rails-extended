"""Read-only example client. Pass the session.key path printed in the game log."""

import argparse
import json
from pathlib import Path
import socket


def observe(key_file, port=65005):
    key = Path(key_file).read_bytes().strip()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        with sock.makefile("rb") as stream:
            sock.sendall(key + b"\n")
            if stream.readline(256).strip() != b'{"protocol":1}':
                raise ConnectionError("Anmeldung fehlgeschlagen")
            sock.settimeout(None)
            for line in stream:
                sock.sendall(b"\n")
                yield json.loads(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key_file")
    for frame in observe(parser.parse_args().key_file):
        switches = frame.get("switches") or {}
        print(
            "Welt",
            switches.get("worldId"),
            "Zuege",
            len(frame["trains"]),
            "Dedicated",
            frame["dedicated"],
            "Steuerung",
            switches.get("control"),
        )
