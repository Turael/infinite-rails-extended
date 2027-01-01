"""One shared snapshot per telemetry tick. Slow consumers skip obsolete ticks."""
import json
import threading
import time
from observation import observe
from sectors import for_world

_cache_lock = threading.Lock()
_cached = None
_packet = None


def packet(snapshot, jobs, events, key):
    global _cached, _packet
    stamp, trains, switches = snapshot
    if not switches or trains is None or time.monotonic()-stamp > 1.5:
        return b'{"offline":true}'
    with _cache_lock:
        if stamp != _cached:
            sw = switches.copy()
            net = sw.pop('_network', None)
            world = sw['worldId']
            observation = None
            if net:
                try:
                    observation = observe(net,trains,world,for_world(world,net))
                except (ValueError,TypeError,KeyError,IndexError,OverflowError) as err:
                    print('Blockdaten unvollständig:',err,flush=True)
            sw.update(shuttles=jobs(world),events=events()[:15],key=key if sw.get('control') else None)
            # Keep game identifiers exact even when the browser uses IEEE-754 numbers.
            rows=[dict(t,vehicles=[dict(v,id=str(v['id'])) for v in t['vehicles']]) for t in trains]
            _packet = json.dumps(dict(trains=rows,sw=sw,observation=observation,
                                      timestamp=round((time.time()-time.monotonic()+stamp)*1000)),
                                 separators=(',',':'),allow_nan=False).encode()
            _cached = stamp
        return _packet


def stream(handler, condition, read, jobs, events, key):
    handler.send_response(200)
    handler.send_header('Content-Type','text/event-stream')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('Access-Control-Allow-Origin',handler.headers['Origin'])
    handler.end_headers()
    handler.connection.settimeout(5)
    last = None
    try:
        while True:
            with condition:
                condition.wait_for(lambda: read()[0]!=last, timeout=1)
                snapshot = read()
            data = packet(snapshot,jobs,events,key)
            handler.wfile.write(b'data: '+data+b'\n\n')
            handler.wfile.flush()
            last = snapshot[0]
    except (ConnectionError,TimeoutError):
        return
