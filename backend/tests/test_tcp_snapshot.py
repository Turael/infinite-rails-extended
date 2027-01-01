"""Exercise the viewer against a local, read-only TCP fixture."""
import json
import socket
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import _backend
from tcp_snapshot import read_snapshot


def serve(listener):
    with listener.accept()[0] as client, client.makefile("rb") as stream:
        client.settimeout(4)
        assert stream.readline() == b"example-key\n"
        client.sendall(b'{"protocol":1}\n{"trains":[{"id":9223372036854775807}]}\n')
        assert stream.readline() == b"\n"


with tempfile.TemporaryDirectory() as folder, socket.socket() as listener:
    root = Path(folder)
    key = root / "ModData/local.rails.extended.tcp/session.key"
    key.parent.mkdir(parents=True)
    key.write_bytes(b"example-key")
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(serve, listener)
        data = read_snapshot(root, listener.getsockname()[1])
        task.result()
    assert json.loads(data)["trains"][0]["id"] == 9223372036854775807
    assert b'\n  "trains": [' in data
    assert b"example-key" not in data
    print("TCP snapshot OK")
