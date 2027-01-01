"""LAN viewer with a fixed set of routes to the loopback control API."""
import auth
from http.client import HTTPConnection, HTTPException
import json
import os
import mimetypes
from urllib.parse import urlsplit, unquote
from web_build import PUBLIC
import math
import re
import threading
import socket
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from http.server import ThreadingHTTPServer
from local_http import LocalHandler
from urllib.request import urlopen
from functools import lru_cache
from sectors import saved_objects, markers
from tcp_snapshot import read_snapshot

PROJECT = Path(__file__).resolve().parents[1]
ROOT = Path.home() / "AppData/LocalLow/Intolm/InfiniteRails"
if sys.platform.startswith("linux"):
    home = Path.home()
    prefix = "steamapps/compatdata/3399920/pfx/drive_c/users/steamuser"
    candidates = [home / ".config/unity3d/Intolm/InfiniteRails"]
    for steam in (".local/share/Steam", ".steam/steam", ".var/app/com.valvesoftware.Steam/data/Steam"):
        candidates.append(home / steam / prefix / "AppData/LocalLow/Intolm/InfiniteRails")
    ROOT = next((p for p in candidates if (p/"Worlds").is_dir()), candidates[0])
    if os.getenv("INFINITE_RAILS_DATA"):
        ROOT = Path(os.environ["INFINITE_RAILS_DATA"]).expanduser()
URL = "http://127.0.0.1:65004/"


def routes(piece):
    """Local exits indexed by switch state. Unity forward is +Z, toe faces -Z."""
    kind = piece["kind"]
    if 98 <= kind <= 100:
        exits = [(0,29.6,"Gerade"),(3.39,25.24,"Links"),(-3.39,29.24,"Rechts")]
    else:
        for base,length,branch in ((9,25.6,25.24),(32,17.6,17.09),(118,31.2,31.2),(130,44.8,44.8)):
            if base <= kind < base+12:
                left = kind < base+6
                offset=3.39 if base==9 else 2
                exits = [(0,length,"Gerade"),(offset if left else -offset,branch,"Links" if left else "Rechts")]
                break
        else:
            return []
    yaw = math.radians(piece["yaw"])
    s,c = math.sin(yaw),math.cos(yaw)
    return [dict(x=piece["x"]+side*c-length*s,z=piece["z"]-side*s-length*c,name=name)
            for side,length,name in exits]


def crossing_ports(piece, endpoints):
    """Ports 0–1 and 2–3 are independent straight tracks. The save anchors port 0."""
    angle={3:45,4:45,5:45,6:90,7:90,8:90,92:15,93:15,94:15}[piece["kind"]]
    yaw=math.radians(piece["yaw"])
    x,z=piece["x"],piece["z"]
    dx,dz=-math.sin(yaw),-math.cos(yaw)
    # Infer the span from aligned track ends, including adjoining switch exits.
    lengths=[math.hypot(u-x,v-z) for u,v in endpoints
             if 1<(u-x)*dx+(v-z)*dz<40 and abs((u-x)*dz-(v-z)*dx)<.15]
    if angle==15:
        lengths=[22.4]
    best=None
    for length in lengths:
        mid=(x+dx*length/2,z+dz*length/2)
        for sign in (-1,1):
            axis=yaw+sign*math.radians(angle)
            coords=[(x,z),(x+dx*length,z+dz*length)]
            coords.extend((mid[0]+k*math.sin(axis),mid[1]+k*math.cos(axis))
                          for k in (length/2,-length/2))
            error=sum(min(.15,min(math.dist(q,e) for e in endpoints)) for q in coords[1:])
            if best is None or error<best[0]:
                best=(error,coords)
    return [dict(x=u,z=v) for u,v in best[1]] if best else []


def connect(points,rails):
    # Snap only to an actual connection at the predicted position, never a parallel track.
    endpoints = [p for line in rails for p in (line[:2],line[-2:])]
    endpoints.extend((p["x"],p["z"]) for p in points)
    for p in points:
        if not p.get("label"):
            continue
        p["routes"] = routes(p)
        for route in p["routes"]:
            target = (route["x"],route["z"])
            closest = min(endpoints,key=lambda q:math.dist(q,target))
            if math.dist(closest,target)<0.15:
                route["x"],route["z"]=closest


    from shuttle import CROSSING_TYPES
    endpoints.extend((q['x'],q['z']) for p in points for q in p.get('routes',[]))
    for p in points:
        if p['kind'] in CROSSING_TYPES and p['paths']==2:
            p['crossing']=True
            p['ports']=crossing_ports(p,endpoints)
            if p['ports']:
                a,b=p['ports'][:2]
                p['x'],p['z']=(a['x']+b['x'])/2,(a['z']+b['z'])/2


# lru_cache alone allows overlapping requests to build the same plan twice.
_plan_lock = threading.Lock()


def current():
    files = list((ROOT / "Worlds").glob("*/world.json"))
    log = (ROOT / "Player.log").read_text(encoding="utf-8", errors="replace")
    matches = re.findall(r"Loading world: (.+?) Seed: (-?\d+)", log)
    for path in sorted(files, key=lambda p:p.stat().st_mtime_ns, reverse=True):
        with _plan_lock:
            data = network(path, path.stat().st_mtime_ns)
        if not matches or (data["name"],str(data["seed"])) == matches[-1]:
            return data
    raise ValueError("Keine passende lokale Welt")


def passenger_routes(world):
    p=world.get("Passengers") or {}
    stations={s["Id"]:dict(id=s["Id"],name=(s.get("Name") or "").strip() or f"Station {s['Id']}",
                           x=s["ChunkX"]*128+s["LocalX"],z=s["ChunkY"]*128+s["LocalZ"])
              for s in p.get("Stations") or []}
    return [dict(id=r["Id"],name=r.get("Name") or f"Route {r['Id']}",
                 trains=[str(t["TrainId"]) for t in p.get("TrainRoutes") or [] if t["RouteId"]==r["Id"]],
                 stops=[stations.get(s,dict(id=s,name=f"Station {s} fehlt")) for s in r.get("Stops") or []])
            for r in p.get("Routes") or []]


@lru_cache(maxsize=4)
def network(path, stamp):
    save = json.loads(path.read_text(encoding="utf-8-sig"))
    world = save["WorldData"]
    rails, points, heights, rail_ids = [], [], [], []
    devices=[]
    signal_positions={}
    signals=world.get("SignalsData") or {}
    models={str(v["TrainId"]):v["Type"] for t in save.get("TrainSets") or [] for v in t.get("TrainEntitiesDatas") or []}
    for chunk in save["ChunkObjects"].values():
        devices.extend(saved_objects(chunk))
        for obj in chunk.get("worldObjects") or []:
            raw=obj.get("InternalData") or []
            if not 1<=len(raw)<=120:
                continue
            uid=bytes(raw).decode("ascii",errors="replace")
            if uid in signals:
                pos=obj["LocalPosition"]
                signal_positions[uid]=dict(x=obj["ChunkX"]*128+pos["x"],z=obj["ChunkY"]*128+pos["z"],
                                           angle=math.radians(90-obj["Rotation"]["y"]))
        for obj in chunk.get("proceduralObjects", []):
            if not obj.get("PathID") or obj["ObjectType"] != 0:
                continue
            coords = []
            for key in ("FirstPoint","FirstPointMidTangent","SecondPointMidTangent","SecondPoint"):
                p = obj[key]
                coords.extend([round(p["x"]+5120*obj["ShiftX"],3),round(p["z"]+5120*obj["ShiftY"],3)])
            rails.append(coords)
            rail_ids.append(obj["PathID"])
            heights.append([obj[key]["y"] for key in ("FirstPoint","FirstPointMidTangent","SecondPointMidTangent","SecondPoint")])
        for obj in chunk.get("trackObjects", []):
            if not obj.get("PathID"):
                continue
            pos = obj["LocalPosition"]
            points.append(dict(id=obj["PathID"][0],x=round(obj["ChunkX"]*128+pos["x"],2),z=round(obj["ChunkY"]*128+pos["z"],2),
                               state=obj["State"],kind=obj["TrackpieceType"],yaw=obj["Rotation"]["y"],paths=len(obj["PathID"])))
    points.sort(key=lambda p:(p["z"],p["x"]))
    for i,p in enumerate((p for p in points if p["paths"]>1),1):
        p["label"]=f"W{i:02}"
    connect(points,rails)
    from topology import trace
    trace(points,rails)
    keys=json.loads((Path(__file__).resolve().parent / "panel_ids.json").read_text())
    for p in points:
        if p.get("label") and p["id"] in keys:
            p["slot"]=keys.index(p["id"])+1
    stations=[dict(id=str(s["Id"]),name=s.get("Name") or f"Station {s['Id']}",
                   x=s["ChunkX"]*128+s["LocalX"],z=s["ChunkY"]*128+s["LocalZ"])
              for s in (world.get("Passengers") or {}).get("Stations") or []]
    plan=dict(models=models,signalPositions=signal_positions,stations=stations,name=world["WorldName"],worldId=world["WorldID"],seed=world["Seed"],rails=rails,railIds=rail_ids,points=points,
                routes=passenger_routes(world),devices=devices,heights=heights,saved=datetime.fromtimestamp(stamp/1e9).strftime("%d.%m.%Y · %H:%M:%S"))
    plan['savedMarkers']=markers(plan,devices)
    return plan


class Handler(LocalHandler):
    api_port = 65003

    def valid_host(self):
        address, port = self.connection.getsockname()[:2]
        host = self.headers.get("Host")
        return host == f"{address}:{port}" or (address == "127.0.0.1" and host == f"localhost:{port}")

    def forward(self):
        if not self.valid_host():
            return self.send_error(403)
        if self.command == "POST" and self.headers.get("Origin") != "http://" + self.headers["Host"]:
            return self.send_error(403)
        headers = {"Origin": URL.rstrip("/"), "Host": "127.0.0.1:65003",
                   "X-Rails-Client": self.client_address[0],
                   "X-Rails-Key": self.headers.get("X-Rails-Key", ""),
                   "Content-Type": "application/json"}
        upstream = HTTPConnection("127.0.0.1", self.api_port, timeout=4)
        try:
            body = None
            if self.command == "POST":
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size < 2048:
                    return self.send_error(400)
                self.connection.settimeout(4)
                body = self.rfile.read(size)
            upstream.request(self.command, self.path, body, headers)
            response = upstream.getresponse()
            data = response.read()
        except ValueError:
            return self.send_error(400)
        except (OSError, HTTPException):
            return self.send_error(503)
        finally:
            upstream.close()
        self.send_response(response.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.finish_response(data)

    def do_POST(self):
        if self.path not in auth.POSTS:
            return self.send_error(404)
        self.forward()

    def do_GET(self):
        if self.path == auth.SESSION:
            return self.forward()
        try:
            mime="application/json"
            self.path = urlsplit(self.path).path
            if self.path == "/viewer-status":
                body=b'{"app":"infinity-rails-nuxt"}'
            elif self.path == "/api/v1/events":
                from viewer_events import serve
                return serve(self,ROOT)
            elif self.path == "/tcp-snapshot":
                port = self.server.server_port
                hosts = (f"127.0.0.1:{port}", f"localhost:{port}")
                if self.headers.get("Host") not in hosts or self.headers.get("X-Viewer") != "telemetry":
                    return self.send_error(403)
                try:
                    body = read_snapshot(ROOT)
                except FileNotFoundError:
                    return self.send_error(503, "Key missing")
                except TimeoutError:
                    return self.send_error(504)
                except (OSError, ValueError):
                    return self.send_error(503, "TCP unavailable")
            elif self.path=="/plan":
                body=json.dumps(current()).encode()
            elif self.path in ("/trains","/switches","/observation","/network"):
                timeout = 25 if self.path == "/observation" else 2
                with urlopen("http://127.0.0.1:65003/api/v1"+self.path,timeout=timeout) as response:
                    body=response.read()
            else:
                file = (PUBLIC / unquote(self.path).lstrip('/')).resolve()
                try:
                    file.relative_to(PUBLIC.resolve())
                except ValueError:
                    return self.send_error(403)
                if not file.is_file():
                    if file.suffix or self.path.startswith(('/_nuxt/', '/api/')):
                        return self.send_error(404)
                    file = PUBLIC / 'index.html'
                mime = {'.js':'text/javascript','.css':'text/css','.html':'text/html; charset=utf-8',
                        '.woff2':'font/woff2'}.get(file.suffix) or mimetypes.guess_type(file)[0] or 'application/octet-stream'
                body = file.read_bytes()
        except (OSError,ValueError,KeyError):
            return self.send_error(503)
        self.send_response(200)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.finish_response(body)

    def log_message(self,*args):
        pass


class ViewerServer(ThreadingHTTPServer):
    allow_reuse_address = sys.platform.startswith('linux')

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


if __name__=="__main__":
    try:
        http=ViewerServer(("0.0.0.0",65004),Handler)
    except OSError:
        try:
            with urlopen(URL+"viewer-status",timeout=2) as res:
                if json.load(res).get("app") != "infinity-rails-nuxt":
                    raise ValueError()
        except (OSError,ValueError,AttributeError):
            raise SystemExit("Port 65004 ist belegt. Bitte zuerst den bisherigen Kartenserver schließen.")
        if "--no-browser" not in sys.argv:
            webbrowser.open(URL)
    else:
        with http:
            if "--no-browser" not in sys.argv:
                webbrowser.open(URL)
            if sys.platform.startswith("linux"):
                from linux_restart import serve
                serve(http)
            else:
                http.serve_forever()
