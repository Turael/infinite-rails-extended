"""Use the existing control API with the authenticated Extended TCP v1 transport."""
import json
import socket
import threading
import time
import server


class TcpApi(server.Api):
    def control_request(self):
        if self.path == '/api/v1/shuttle':
            self.send_error(403)
            return False
        return super().control_request()


def receive(root, active, server_type, *, port=65005, api_port=65003):
    key = (root/'ModData/local.rails.extended.tcp/session.key').read_bytes().strip()
    if not key:
        raise ValueError('TCP-Schlüssel fehlt')
    with socket.create_connection(('127.0.0.1',port), timeout=4) as client, client.makefile('rb') as stream:
        client.sendall(key+b'\n')
        if json.loads(stream.readline(256)).get('protocol') != 1:
            raise ValueError('TCP-Protokoll abgelehnt')
        with server_type(('127.0.0.1',api_port),TcpApi) as api:
            threading.Thread(target=api.serve_forever,daemon=True).start()
            try:
                while active():
                    line = stream.readline(32*1024*1024)
                    if not line.endswith(b'\n'):
                        raise ValueError('Unvollständige TCP-Telemetrie')
                    raw = json.loads(line)
                    sw = raw.get('switches')
                    trains = raw.get('trains')
                    if not sw or not isinstance(trains,list):
                        client.sendall(b'\n')
                        continue
                    world = raw.get('world') or {}
                    sw.update(source='TCP',_network=raw.get('network'),
                              control=bool(raw.get('duplex') and raw.get('dedicated') is False and sw.get('control') is True),
                              signals=world.get('signals') or [], industries=world.get('industries') or [],
                              hour=(world.get('clock') or {}).get('hour'))
                    with server.snapshot_ready:
                        server.snapshot = time.monotonic(),trains,sw
                        server.snapshot_ready.notify_all()
                    client.sendall(server.command_line(sw) if sw['control'] else b'\n')
            finally:
                with server.lock:
                    server.snapshot = (0,None,None)
                    server.command = None
                    server.heartbeats.clear()
                api.shutdown()
