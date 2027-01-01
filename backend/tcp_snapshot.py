"""Read a single local Extended TCP frame without sending game commands."""
import json
import socket


def read_snapshot(root, port=65005):
    key_file = root / "ModData" / "local.rails.extended.tcp" / "session.key"
    key = key_file.read_bytes().strip()
    with socket.create_connection(("127.0.0.1", port), timeout=4) as client:
        with client.makefile("rb") as stream:
            client.sendall(key + b"\n")
            if json.loads(stream.readline(256)).get("protocol") != 1:
                raise ValueError("Unsupported TCP protocol")
            frame = stream.readline()
            client.sendall(b"\n")

    # Format here so JavaScript never rounds 64-bit vehicle IDs.
    return json.dumps(json.loads(frame), indent=2, ensure_ascii=False, allow_nan=False).encode()
