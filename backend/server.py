import auth
import diagnostics
import atexit
import json
import secrets
import subprocess
import sys
import threading
import time
if sys.platform == "win32":
    import _winapi
    import winreg
from pathlib import Path
from http.server import ThreadingHTTPServer
from local_http import LocalHandler

PIPE = r'\\.\pipe\InfiniteRailsExtended'
snapshot = (0, None, None)
snapshot_ready = threading.Condition()
ORIGIN = "http://127.0.0.1:65004"
sessions = auth.Sessions.load()
lock = threading.Lock()
command = None
heartbeats = {}
shuttles = {}
stop_generation = 0


def enqueue(job,payload):
    if payload.get('mode')=='stop':
        heartbeats.pop(job.session,None)
        job.session=None
    if 'target' in payload and not payload.get('mode'):
        diagnostics.switch_event(dict(payload,worldId=job.world),'Automatik · F'+job.uid,'Angefordert',job.labels.get(payload['id']))
    job.pending=dict(payload,nonce=secrets.token_hex(12),expires=int(time.time()*1000)+2500)


def stop_job(job,state,reason):
    heartbeats.pop(job.session,None)
    enqueue(job,job.halt(state,reason))


def shuttle_request(req):
    global stop_generation
    generation=stop_generation
    from shuttle import Shuttle, Blocked, right_hand_tracks, find_train
    import gleisplan
    # Static geometry can take seconds. Keep the command pipe and heartbeats
    # running, then validate the request against the latest snapshot below.
    if isinstance(req,dict) and req.get('action') in ('preview','start'):
        try:
            plan=gleisplan.current()
            geometry=right_hand_tracks(plan)
        except (ValueError,TypeError,KeyError,IndexError,OSError):
            return 400,'Gleisplan unvollständig'
    with lock:
        stamp,trains,sw=snapshot
        if not isinstance(req,dict) or not sw or not sw.get('control') or sw['worldId']!=req.get('worldId'):
            return 409,'Welt nicht verfügbar'
        action=req.get('action')
        if action in ('stopAll','pauseAll'):
            stop_generation+=1
            for job in shuttles.values():
                if job.state!='ended' and (action=='stopAll' or job.state!='paused'):
                    stop_job(job,'paused','Not-Aus' if action=='stopAll' else 'Pausiert')
            return 202,'Bremsbefehle angefordert'
        shuttle=shuttles.get(req.get('id')) if isinstance(req.get('id'),str) else None
        if action in ('pause','end','stop','resume','recheck'):
            if not shuttle or shuttle.state=='ended' or shuttle.uid!=req.get('id') or shuttle.world!=sw['worldId']:
                return 409,'Kein passender Pendelbetrieb'
            if action=='recheck':
                from copy import copy
                if time.monotonic()-stamp>1.5 or shuttle.state=='ended':
                    return 409,'Kein aktueller Fahrweg verfügbar'
                probe=copy(shuttle)
                try:
                    _,train,car=find_train(sw,trains,probe.uid)
                    changes=probe.check(sw,trains,train,car)
                except Blocked as exc:
                    return 409,str(exc)
                except (KeyError,ValueError,TypeError,IndexError):
                    return 409,'Unvollständige Fahrwegdaten'
                return 200,dict(linkIssue=probe.linkIssue,result=probe.conflict or
                    ('Weichenstellung noch offen' if changes else 'Geprüfter Abschnitt bestätigt'))
            if action=='resume':
                if shuttle.state!='paused' or shuttle.pending or command or time.monotonic()-stamp>1.5:
                    return 409,'Auf Bremsbestätigung warten'
                shuttle.state='run'
                shuttle.note('Fortgesetzt')
            else:
                reason={'pause':'Pausiert','end':'Beendet','stop':'Sofortstopp · Lokbremse'}[action]
                stop_job(shuttle,'ended' if action=='end' else 'paused',reason)
            return 202,shuttle.info()
        if action not in ('start','preview') or time.monotonic()-stamp>1.5:
            return 409,'Aktuelle Telemetrie fehlt'
        if 'receipts' not in sw:
            return 409,'Telemetry 0.9 per Steam laden'
        if shuttle and (shuttle.state!='ended' or shuttle.pending):
            return 409,'Laufenden Auftrag zuerst beenden'
    # Published snapshots are immutable. Graph searches must not block pipe
    # replies, switch queries, manual stops or drive heartbeats.
    try:
        job=Shuttle(req,sw,trains,plan,geometry)
        if action=='preview':
            return 200,job.info()
        with lock:
            latest,current,live=snapshot
            if not live or not live.get('control') or live['worldId']!=job.world or time.monotonic()-latest>1.5:
                return 409,'Aktuelle Telemetrie fehlt'
            if generation!=stop_generation:
                return 409,'Start durch Not-Aus abgebrochen'
            shuttle=shuttles.get(job.uid)
            if command or (shuttle and (shuttle.state!='ended' or shuttle.pending)):
                return 409,'Laufenden Auftrag zuerst beenden'
            cab,train,car=find_train(live,current,job.uid)
            original=find_train(sw,trains,job.uid)[2]
            if (not cab['running'] or cab['speed']>=.03 or cab['session'] or cab['power']
                    or car['axles']!=original['axles']):
                return 409,'Lokzustand geändert · Fahrweg erneut prüfen'
            if (live['_network']['tracks']!=sw['_network']['tracks']
                    or live.get('counts')!=sw.get('counts')
                    or live['_network']['devices']!=sw['_network']['devices']):
                return 409,'Gleisnetz geändert · Fahrweg erneut prüfen'
            if live is not sw:
                job.check(live,current,train,car)
            job.claims=set()
            job.reserved.clear()
            shuttles[job.uid]=job
            return 200,job.info()
    except Blocked as exc:
        return 409,str(exc)
    except (ValueError,TypeError,KeyError,StopIteration,IndexError,OSError):
        return 400,'Route, Gleis oder Haltepunkt unvollständig'


def pause_disconnected(reason):
    # The plugin also applies its own brake when the heartbeat expires.
    global command, stop_generation
    stop_generation+=1
    heartbeats.clear()
    command=None
    for job in shuttles.values():
        if job.state!='ended':
            stop_job(job,'paused',reason)


def dispatch(sw,trains,now):
    if not sw and shuttles:
        pause_disconnected('Telemetrie fehlt · Position prüfen')
        return
    if not sw.get('control') or any(j.world!=sw.get('worldId') for j in shuttles.values()):
        shuttles.clear()
        return
    cache={}
    for job in list(shuttles.values()):
        dispatch_one(job,sw,trains,now,cache)
        try:
            diagnostics.record(job,sw,trains,shuttles.values())
        except Exception as exc:
            print('Diagnoseprotokoll:',exc,flush=True)
        if job.state=='ended' and not job.pending:
            del shuttles[job.uid]


def dispatch_one(job,sw,trains,now,cache):
    if job.session:
        heartbeats[job.session]=now
    if job.pending:
        last=job.pending
        status=sw.get('receipts',{}).get(last['nonce'])
        if status is None and last['expires']>time.time()*1000:
            return
        job.pending=None
        if status!='ok':
            if (last.get('mode') is None and status in ('occupied','stale')
                    and last['id'] in job.turnouts and job.state=='run'):
                # Never replay a switch command. Brake, then check live occupancy
                # and the actual switch state before deciding on a new command.
                job.note('Weiche '+job.labels.get(last['id'],last['id'])+' · neu prüfen · '+status)
                job.retry_after=now+2
                enqueue(job,job.drive('stop'))
            elif last.get('mode')=='stop':
                job.note('Stopp nicht bestätigt! Im Spiel prüfen')
                job.state='paused'
                enqueue(job,job.drive('stop'))
            else:
                stop_job(job,'paused','Befehl nicht bestätigt · '+str(status or 'Timeout'))
            return
        if last.get('mode')=='cruise':
            job.session=last['nonce']
            heartbeats[job.session]=now
        elif last.get('mode')=='stop':
            job.session=None
    if job.state in ('paused','ended') or now<getattr(job,'retry_after',0):
        return
    try:
        others=[j for j in shuttles.values() if j!=job and (j.state!='ended' or j.pending)]
        payload=job.step(sw,trains,now,others,cache)
    except Exception as exc:
        from shuttle import Blocked
        print('Pendelbetrieb:',repr(exc),flush=True)
        payload=job.halt('paused',str(exc) if isinstance(exc,Blocked) else 'Datenfehler · Fahrt unterbrochen')
    if payload:
        enqueue(job,payload)


def drive_command(req, sw):
    if not isinstance(req, dict) or type(req.get("worldId")) is not int or not isinstance(req.get("id"), str):
        return 400, "invalid"
    cab = next((c for c in sw.get("cabs", []) if c["id"] == req["id"]), None)
    if not cab or req["worldId"] != sw["worldId"]:
        return 409, "stale"
    mode, value = req.get("mode"), req.get("value")
    bounds = {"manual": (-100, 100), "cruise": (1, 120), "gear": (0, 2),
              "stop": (0, 0), "release": (0, 0), "keep": (0, 0),
              "openDoors": (0, 0), "closeDoors": (0, 0)}
    if not isinstance(mode, str) or mode not in bounds or type(value) is not int:
        return 400, "invalid"
    low, high = bounds[mode]
    if not low <= value <= high:
        return 400, "invalid"
    if mode in ('openDoors','closeDoors') and (
        not cab.get('doorControl') or not cab.get('passengerCars') or cab.get('session')
        or cab.get('speed',1)>.036 or cab.get('power')!=0 or cab.get('brake')!=100
    ):
        return 409, "blocked"
    session = req.get("session", "")
    if mode != "stop" and (session != (cab.get("session") or "") or (mode == "keep" and not session)):
        return 409, "stale"
    return 202, dict(worldId=sw["worldId"], id=cab["id"], mode=mode, value=value,
                     session="" if mode == "stop" else session)


def issue(req, drive=False):
    global command
    with lock:
        stamp, _, sw = snapshot
        if not sw or not sw.get("control") or time.monotonic()-stamp>2:
            return 503, "blocked"
        if drive:
            code, payload = drive_command(req, sw)
            if code != 202:
                return code, payload
            shuttle=shuttles.get(payload['id'])
            if shuttle and (shuttle.state!='ended' or shuttle.pending):
                if payload['mode']!='stop':
                    return 409,'busy'
                stop_job(shuttle,'paused','Manueller Stopp')
                return 202,shuttle.pending['nonce']
            if payload["mode"] == "keep":
                heartbeats[payload["session"]] = time.monotonic()
                return 202, "ok"
            if command and command["expires"] > time.time()*1000 and payload["mode"] != "stop":
                return 409, "busy"
            command = dict(payload, nonce=secrets.token_hex(12), expires=int(time.time()*1000)+2500)
            return 202, command["nonce"]
        if command and command["expires"] > time.time()*1000:
            return 409, "busy"
        if not isinstance(req,dict) or not isinstance(req.get("id"),str) or not all(
            type(req.get(key)) is int for key in ("worldId","expected","target")):
            return 400, "invalid"
        uid=req["id"]
        if any(uid in j.reserved for j in shuttles.values() if j.state!='ended' or j.pending):
            return 409,'occupied'
        if req["worldId"]!=sw["worldId"] or sw["states"].get(uid)!=req["expected"]:
            return 409, "stale"
        if req["target"]==req["expected"] or not 0<=req["target"]<sw["counts"].get(uid,0):
            return 400, "invalid"
        command={k:req[k] for k in ("worldId","expected","target","id")}
        command.update(nonce=secrets.token_hex(12), expires=int(time.time()*1000)+2500)
        diagnostics.switch_event(command,'Manuell · Gleisplan','Angefordert')
        return 202,command["nonce"]


def command_line(sw):
    global command
    with lock:
        msg=b''
        try:
            diagnostics.observe_switches(sw,command,shuttles.values())
        except Exception as exc:
            print('Weichenprotokoll:',exc,flush=True)
        if command:
            if (sw.get("result") or {}).get("nonce")==command["nonce"] or command["expires"]<=time.time()*1000:
                command=None
        now = time.monotonic()
        dispatch(sw,snapshot[1],now)
        if command and sw.get("control") and sw["worldId"]==command["worldId"]:
            msg=json.dumps(command).encode()
        for key in list(heartbeats):
            if now - heartbeats[key] > 2.5:
                del heartbeats[key]
        if heartbeats and sw.get("control"):
            packet = json.loads(msg) if msg else dict(mode="pulse", worldId=sw["worldId"])
            msg = json.dumps(dict(packet, pulse=list(heartbeats))).encode()
        batch=[j.pending for j in shuttles.values() if j.pending and j.world==sw.get('worldId')]
        if batch and sw.get('control'):
            packet=json.loads(msg) if msg else dict(worldId=sw['worldId'])
            msg=json.dumps(dict(packet,batch=sorted(batch,key=lambda c:c.get('mode')!='stop'))).encode()
        return msg+b'\n'


def reply(handle,sw):
    _winapi.WriteFile(handle,command_line(sw))


def associations():
    for kind in ('World', 'Map'):
        for suffix in ('DefaultIcon', r'shell\open\command'):
            key = rf'Software\Classes\InfiniteRails.{kind}\{suffix}'
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                    yield key, winreg.QueryValueEx(handle, '')[0]
            except FileNotFoundError:
                continue


def restore_paths(previous, exe):
    for key, current in associations():
        if key in previous and current.startswith(f'"{exe}"') and previous[key] != current:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
                winreg.SetValueEx(handle, '', 0, winreg.REG_SZ, previous[key])


def telemetry_packets(handle):
    # StreamWriter.WriteLine terminates each compact JSON packet with LF.
    # A pipe read can split even a single UTF-8 character.
    pending = bytearray()
    limit = 32 * 1024 * 1024
    while True:
        block, _ = _winapi.ReadFile(handle, 65536)
        if not block:
            return
        parts = block.split(b'\n')
        for i, part in enumerate(parts):
            pending.extend(part)
            if len(pending) > limit:
                raise ValueError('Telemetry packet exceeds 32 MiB')
            if i < len(parts)-1:
                if pending.strip():
                    yield json.loads(pending)
                pending.clear()


def receive():
    global snapshot, command
    while True:
        # Duplex byte stream, reject remote clients.
        handle = _winapi.CreateNamedPipe(PIPE, 3, 8, 1, 4096, 65536, 0, 0)
        try:
            try:
                _winapi.ConnectNamedPipe(handle, False)
            except OSError as exc:
                if exc.winerror != 535:
                    raise
            for data in telemetry_packets(handle):
                switches = None
                network = None
                duplex = False
                if isinstance(data, dict):
                    duplex = data.get('duplex',False)
                    switches = data.get('switches')
                    network = data.get('network')
                    data = data.get('trains')
                if isinstance(data, list) and all(isinstance(t, dict) and isinstance(t.get('vehicles'), list) for t in data):
                    if isinstance(switches,dict) and isinstance(network,dict):
                        switches['_network']=network
                    if snapshot[0] and time.monotonic()-snapshot[0]>3:
                        with lock:
                            pause_disconnected('Telemetrie unterbrochen · Position prüfen')
                    with snapshot_ready:
                        snapshot = time.monotonic(), data, switches
                        snapshot_ready.notify_all()
                    if duplex:
                        reply(handle,switches or {})
        except (OSError, ValueError) as error:
            print(error, flush=True)
        finally:
            _winapi.CloseHandle(handle)
            diagnostics.observe_switches(None,None,())
            snapshot = (0, None, None)
            with lock:
                pause_disconnected('Verbindung getrennt · Position nach Wiederverbindung prüfen')


def stream_jobs(world):
    with lock:
        return [j.info() for j in shuttles.values() if j.world==world and (j.state!='ended' or j.pending)]


class Api(LocalHandler):
    def trusted(self):
        origin = self.headers.get("Origin")
        return (self.headers.get("Host")=="127.0.0.1:65003" and
                (origin==ORIGIN or ("--web-dev" in sys.argv and origin=="http://127.0.0.1:3000")))


    def control_request(self):
        if (self.path not in auth.POSTS + (auth.SESSION,) or not self.trusted()):
            self.send_error(403)
            return False
        return True

    def do_OPTIONS(self):
        if not self.control_request(): return
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
        self.send_header('Access-Control-Allow-Methods','GET, POST')
        self.send_header('Access-Control-Allow-Headers','Content-Type, X-Rails-Key')
        self.end_headers()

    def respond(self, code, data):
        self.send_response(code)
        self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type','application/json')
        self.finish_response(json.dumps(data).encode())

    def do_POST(self):
        if not self.control_request(): return
        if self.path == auth.SESSION:
            return self.send_error(405)
        key = self.headers.get('X-Rails-Key')
        if self.path != auth.LOGIN and not sessions.remaining(key):
            return self.respond(401, dict(message="Sitzung abgelaufen"))
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<2048: raise ValueError()
            req=json.loads(self.rfile.read(size))
            if not isinstance(req, dict): raise ValueError()
            if self.path == auth.LOGIN:
                ip = self.headers.get('X-Rails-Client', self.client_address[0])
                return self.respond(*sessions.login(ip, req.get('password')))
            if not sessions.remaining(key):
                return self.respond(401, dict(message="Sitzung abgelaufen"))
            code,message=shuttle_request(req) if self.path=='/api/v1/shuttle' else issue(req,self.path=='/api/v1/drive')
            if (self.path=='/api/v1/switches' and code>=400 and isinstance(req,dict) and
                    isinstance(req.get('id'),str) and all(type(req.get(k)) is int for k in ('expected','target','worldId'))):
                diagnostics.switch_event(req,'Manuell · Gleisplan','Abgelehnt · '+message)
            if self.path=='/api/v1/shuttle' and code>=400 and isinstance(req,dict):
                diagnostics.emit(dict(kind='error',world=req.get('worldId'),message=f"F{req.get('id')} · Auftrag abgelehnt · {message}"))
        except ValueError:
            code,message=400,'invalid'
        renew = code < 300 and not (self.path == '/api/v1/drive' and req.get('mode') == 'keep')
        self.respond(code, dict(message=message, remaining=sessions.remaining(key, renew)))

    def do_GET(self):
        if self.path == auth.SESSION:
            if not self.control_request(): return
            remaining = sessions.remaining(self.headers.get('X-Rails-Key'))
            return self.respond(200 if remaining else 401, dict(remaining=remaining))
        if self.path == '/api/v1/events':
            if not self.trusted():
                return self.send_error(403)
            from live_stream import stream
            return stream(self,snapshot_ready,lambda: snapshot,stream_jobs,diagnostics.events)
        stamp, trains, switches = snapshot
        # Bridge short delivery gaps with a fresh packet, never extend the
        # validity of stale telemetry. Status remains an immediate probe.
        if self.path in ('/api/v1/switches','/api/v1/trains','/api/v1/observation'):
            age_limit=1.5 if self.path.endswith('/observation') else 3
            if trains is not None and time.monotonic()-stamp>=age_limit:
                with snapshot_ready:
                    snapshot_ready.wait_for(lambda: snapshot[0]!=stamp,timeout=.65)
                    stamp,trains,switches=snapshot
        live = trains is not None and time.monotonic() - stamp < 3
        code = 200
        if self.path == '/api/v1/status':
            data = dict(live=live, activeTrains=len(trains) if live else None)
        elif self.path not in ('/api/v1/trains', '/api/v1/vehicles', '/api/v1/switches','/api/v1/observation','/api/v1/network'):
            code, data = 404, dict(error='Unknown endpoint')
        elif not live:
            code, data = 503, dict(error='No recent telemetry')
        elif self.path.endswith(('/observation','/network')):
            network=(switches or {}).get('_network')
            if not network or time.monotonic()-stamp>1.5:
                code,data=503,dict(error='No recent rail network')
            elif self.path.endswith('/network'):
                data=dict(network,worldId=switches['worldId'])
            else:
                from observation import observe
                try:
                    from sectors import for_world
                    world=switches['worldId']
                    devices=for_world(world,network)
                    if time.monotonic()-stamp>1.5:
                        code,data=503,dict(error='No recent rail network')
                    else:
                        data=observe(network,trains,world,devices)
                except (KeyError,ValueError,TypeError,IndexError,OverflowError):
                    code,data=503,dict(error='Incomplete rail snapshot')
        elif self.path.endswith('/switches'):
            if switches is None:
                code, data = 503, dict(error='No switch telemetry')
            else:
                data = dict(switches)
                data.pop('_network',None)
                with lock:
                    data['events']=diagnostics.events()
                    data['commandPending']=bool(command)
                    data['shuttles']=[j.info() for j in shuttles.values() if j.world==switches['worldId'] and (j.state!='ended' or j.pending)]
                    data['shuttle']=next(iter(data['shuttles']),None)
        elif self.path.endswith('/vehicles'):
            data = [v for train in trains for v in train['vehicles']]
        else:
            data = trains
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.finish_response(body)


def restore_paused(path):
    from restart import rebuild, stopped
    from shuttle import require
    import gleisplan
    data=json.loads(path.read_text(encoding='utf8'))
    with snapshot_ready:
        ready=snapshot_ready.wait_for(lambda: snapshot[2] and snapshot[2].get('control')
            and snapshot[2].get('_network') and time.monotonic()-snapshot[0]<1.5,timeout=30)
        require(ready,'Keine aktuelle Telemetrie für die Wiederherstellung')
        _,trains,sw=snapshot
    jobs=rebuild(data,sw,trains,gleisplan.current())
    with lock:
        stamp,current,live=snapshot
        require(not shuttles and live and live.get('control') and time.monotonic()-stamp<1.5
                and live['worldId']==data['worldId'],'Spielzustand während des Neustarts geändert')
        stopped(live,data['jobs'])
        from shuttle import find_train
        for job in jobs.values():
            _,train,car=find_train(live,current,job.uid)
            job.check(live,current,train,car)
            # Restore existing locks, not the entire newly computed braking window.
            saved=next(j for j in data['jobs'] if j['id']==job.uid)
            job.reserved.update(saved['reserved'])
            job.claims=set(saved.get('claims',saved['reserved']))
        shuttles.update(jobs)
    path.unlink()
    print(len(jobs),'Pendelaufträge wiederhergestellt und pausiert.',flush=True)


if __name__ == '__main__':
    if sys.platform != 'win32':
        sys.exit('Use start-webapp.sh for the Linux TCP backend.')
    with ThreadingHTTPServer(('127.0.0.1', 65003), Api) as server:
        try:
            listener=diagnostics.start(Path(__file__).resolve().parents[1]/'logs')
            atexit.register(listener.stop)
        except OSError as exc:
            print('Diagnoseprotokoll nicht verfügbar:',exc,flush=True)
        threading.Thread(target=receive, daemon=True).start()
        print('http://127.0.0.1:65003/api/v1/status', flush=True)
        if '--play' in sys.argv:
            folder = Path(__file__).resolve().parents[1] / 'ExtendedGame'
            exe = folder / 'InfiniteRails.exe'
            previous = dict(associations())
            game = subprocess.Popen([str(exe)], cwd=folder)
            server.timeout = 0.5
            try:
                until = time.monotonic() + 180
                check = 0
                while game.poll() is None:
                    server.handle_request()
                    if check < time.monotonic() < until:
                        restore_paths(previous, exe)
                        check = time.monotonic() + 2
            finally:
                restore_paths(previous, exe)
        elif '--attach' in sys.argv:
            pid=int(sys.argv[sys.argv.index('--attach')+1])
            game_handle=_winapi.OpenProcess(_winapi.SYNCHRONIZE,False,pid)
            server.timeout=.5
            try:
                if '--restore' in sys.argv:
                    path=Path(sys.argv[sys.argv.index('--restore')+1])
                    try:
                        restore_paused(path)
                    except Exception as exc:
                        print('Wiederherstellung fehlgeschlagen:',exc,'Sicherung:',path,flush=True)
                while _winapi.WaitForSingleObject(game_handle,0)==_winapi.WAIT_TIMEOUT:
                    server.handle_request()
            finally:
                _winapi.CloseHandle(game_handle)
        else:
            server.serve_forever()
