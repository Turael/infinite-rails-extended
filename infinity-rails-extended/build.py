from pathlib import Path
import os, shutil, subprocess, sys
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
managed = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else root.parent / "ExtendedGame/InfiniteRails_Data/Managed"
).resolve()
compiler = os.environ.get("CSC") or (
    str(Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe")
    if os.name == "nt"
    else "mcs"
)
refs = "mscorlib System System.Core UnityEngine UnityEngine.CoreModule Assembly-CSharp Newtonsoft.Json netstandard".split()
out = root / "dist" / "ExtendedTcp"
out.mkdir(parents=True, exist_ok=True)
dll = out / "ExtendedTcp.dll"
subprocess.run(
    [
        compiler,
        "-target:library",
        "-nostdlib",
        "-noconfig",
        "-nowarn:0649",
        "-out:" + str(dll),
        *["-r:" + str(managed / (name + ".dll")) for name in refs],
        "LocalEndpoint.cs",
        *sorted(root.glob("ExtendedTcpMod*.cs")),
    ],
    cwd=root,
    check=True,
)
shutil.copy2(root / "mod.json", out)
shutil.copy2(root / "preview.png", out)
with ZipFile(out.with_suffix(".zip"), "w", ZIP_DEFLATED) as archive:
    for path in (dll, out / "mod.json", out / "preview.png"):
        archive.write(path, "ExtendedTcp/" + path.name)
print(out.with_suffix(".zip"))
