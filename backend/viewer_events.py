"""Fan out one upstream connection per viewer process; TCP is strictly read-only."""
import socket
import threading
import time
from urllib.request import Request, urlopen
from tcp_bridge import receive
import server
import diagnostics
from live_stream import packet

_changed = threading.Condition()
_clients = 0
_latest = None
_worker = None


def _publish(data):
    global _latest
    with _changed:
        _latest = data
        _changed.notify_all()


def _tcp(root, server_type):
    # Decouple block calculation from the protocol's 3-second reply deadline.
    finished = threading.Event()
    def bridge():
        try:
            receive(root, lambda: _clients > 0 and not finished.is_set(), server_type)
        except (OSError,ValueError,TypeError,KeyError) as error:
            if not isinstance(error,(FileNotFoundError,ConnectionRefusedError)):
                print('TCP:',error,flush=True)
        finally:
            finished.set()
            with server.snapshot_ready:
                server.snapshot_ready.notify_all()
    reader=threading.Thread(target=bridge,daemon=True)
    reader.start()
    last=0
    try:
        while not finished.is_set():
            with server.snapshot_ready:
                server.snapshot_ready.wait_for(lambda: finished.is_set() or server.snapshot[0]!=last,timeout=1)
                snapshot=server.snapshot
            if finished.is_set():
                break
            last=snapshot[0]
            _publish(packet(snapshot,server.stream_jobs,diagnostics.events,server.TOKEN))
    finally:
        finished.set()
        reader.join(timeout=5)


def _receive(root,server_type):
    global _worker, _latest
    while True:
        with _changed:
            if not _clients:
                _latest = None
                _worker = None
                return
        try:
            with socket.create_connection(('127.0.0.1',65003),timeout=.15):
                pass
        except OSError:
            _tcp(root,server_type)
        else:
            req=Request('http://127.0.0.1:65003/api/v1/events',headers={'Origin':server.ORIGIN})
            try:
                with urlopen(req, timeout=6) as upstream:
                    for line in upstream:
                        if not _clients:
                            break
                        if line.startswith(b'data: '):
                            _publish(line[6:].strip())
            except OSError:
                pass
        _publish(b'{"offline":true,"disconnected":true}')
        time.sleep(1)


def serve(handler,root):
    global _clients,_worker
    host = handler.headers.get('Host')
    if host not in (f'127.0.0.1:{handler.server.server_port}', f'localhost:{handler.server.server_port}'):
        return handler.send_error(403)
    origin = handler.headers.get('Origin')
    if origin and origin not in ('http://'+host,'http://127.0.0.1:3000'):
        return handler.send_error(403)
    handler.send_response(200)
    handler.send_header('Content-Type','text/event-stream')
    handler.send_header('Cache-Control','no-store')
    handler.end_headers()
    handler.connection.settimeout(6)
    with _changed:
        _clients += 1
        if not _worker or not _worker.is_alive():
            _worker=threading.Thread(target=_receive,args=(root,type(handler.server)),daemon=True)
            _worker.start()
    try:
        last=None
        while True:
            with _changed:
                changed=_changed.wait_for(lambda: _latest is not last,timeout=2)
                last=_latest
            handler.wfile.write(b'data: '+last+b'\n\n' if changed else b': waiting\n\n')
            handler.wfile.flush()
    except (TimeoutError,ConnectionError):
        pass
    finally:
        with _changed:
            _clients-=1
