"""Run from the project directory on Windows with the local game copy."""

from pathlib import Path
import os, socket, subprocess, tempfile, shutil
from observe import observe

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    exe = folder / "test.exe"
    compiler = (
        Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    )
    dll = shutil.copy2(
        "../ExtendedGame/InfiniteRails_Data/Managed/Newtonsoft.Json.dll", folder
    )
    subprocess.run(
        [
            compiler,
            "/nologo",
            "/out:" + str(exe),
            "/r:" + str(dll),
            "/r:" + str(compiler.parent / "netstandard.dll"),
            "LocalEndpoint.cs",
            "Harness.cs",
        ],
        check=True,
    )
    proc = subprocess.Popen([exe], stdout=subprocess.PIPE, text=True)
    try:
        port = int(proc.stdout.readline())
        for bad in (b"wrong\n", b"x" * 80 + b"\n"):
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.sendall(bad)
                try:
                    assert not s.recv(1)
                except ConnectionResetError:
                    pass
        with socket.create_connection(("127.0.0.1", port), timeout=2) as s, s.makefile(
            "rb"
        ) as f:
            s.sendall(b"test\n")
            assert b"protocol" in f.readline()
            assert b"counter" in f.readline()
            s.sendall(b'{"nonce":"ok"}\n')
            assert proc.stdout.readline().strip() == '{"nonce":"ok"}'
        key = folder / "session.key"
        key.write_bytes(b"test")
        frames = observe(key, port)
        try:
            assert next(frames)["counter"] < next(frames)["counter"]
        finally:
            frames.close()
        print("TCP OK")
    finally:
        proc.kill()
        proc.wait()
