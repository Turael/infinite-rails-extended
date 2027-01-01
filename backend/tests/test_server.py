import secrets, threading, time, json, urllib.request, urllib.error
import _backend
import server

def get(route):
    with urllib.request.urlopen(f'http://127.0.0.1:{http.server_port}/api/v1/'+route, timeout=2) as res:
        return json.load(res)

server.PIPE += secrets.token_hex(8)
http = server.ThreadingHTTPServer(('127.0.0.1',0),server.Api)
threading.Thread(target=http.serve_forever,daemon=True).start()
threading.Thread(target=server.receive,daemon=True).start()
try:
    time.sleep(0.7)
    assert not get('status')['live']
    with open(server.PIPE,'wb',buffering=0) as f:
        f.write(b'[{"speedKmh":12,"vehicles":[{"id":14}]}]\n')
        time.sleep(0.2)
        assert get('status')['live']
        assert get('trains')[0]['speedKmh']==12
        assert get('vehicles')==[{'id':14}]
        time.sleep(3)
        assert not get('status')['live']
        try:
            get('vehicles')
            raise AssertionError
        except urllib.error.HTTPError as e:
            assert e.code==503
    print('OK')
finally:
    http.shutdown()
    http.server_close()
