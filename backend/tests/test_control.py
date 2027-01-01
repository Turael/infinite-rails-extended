import _backend
import server as s
import time, json, threading, secrets
from urllib.request import Request, urlopen
from urllib.error import HTTPError

s.sessions = s.auth.Sessions('test')
key = s.sessions.login('local','test')[1]['key']
s.PIPE += secrets.token_hex(8)
http=s.ThreadingHTTPServer(('127.0.0.1',0),s.Api)
threading.Thread(target=http.serve_forever,daemon=True).start()
threading.Thread(target=s.receive,daemon=True).start()
time.sleep(.15)
url='http://127.0.0.1:%s/api/v1/switches'%http.server_port
def post(target=1,expected=0,origin=s.ORIGIN):
    h={'Host':'127.0.0.1:65003','Origin':origin,'X-Rails-Key':key}
    payload=dict(id='test',expected=expected,target=target,worldId=1)
    try:
        with urlopen(Request(url,json.dumps(payload).encode(),headers=h),timeout=2) as res:
            return res.status,json.load(res)['message']
    except HTTPError as exc:
        return exc.code,None
with open(s.PIPE,'r+b',buffering=0) as pipe:
    def exchange(sw,network=None,trains=None):
        packet=dict(duplex=True,trains=trains or [],switches=sw,network=network)
        pipe.write(json.dumps(packet).encode()+b'\n')
        return pipe.readline().strip()
    assert not exchange(None)
    sw=dict(worldId=1,states=dict(test=0),counts=dict(test=2),control=True)
    # Multi-megabyte JSON, split UTF-8 and a CRLF split across writes.
    large=dict(sw,cabs=[dict(id='26',customName='München')])
    packet=json.dumps(dict(duplex=True,trains=[],switches=large,
                           network=dict(payload='x'*5000000)),ensure_ascii=False).encode()
    split=packet.index('ü'.encode())+1
    for _ in range(3):
        pipe.write(packet[:split])
        pipe.write(packet[split:]+b'\r')
        pipe.write(b'\n')
        assert pipe.readline()==b'\n'
        assert json.load(urlopen(url,timeout=2))['cabs']==large['cabs']
    from test_observation import rail, port, train
    network=dict(tracks=[rail(str(i),port(2*i),port(2*i+1)) for i in range(500)],
                 version=1,warnings=0,unloaded=1,rigidized=0)
    assert not exchange(sw,network,[train(26,'32')])
    monitor=url.replace('/switches','/observation')
    # The synthetic world has no local save or section detectors.
    from unittest.mock import patch
    with patch('sectors.for_world',return_value=[]):
        view=json.load(urlopen(monitor,timeout=2))
    assert view['tracks']==500 and view['marks']=={'32':'occupied'} and view['unobserved']==1
    assert not {'key','_network'}.intersection(json.load(urlopen(url)))
    assert not exchange(sw)
    try:
        urlopen(monitor,timeout=2)
        raise AssertionError('Previous network still visible')
    except HTTPError as exc:
        assert exc.code==503
    assert post(origin='http://invalid')[0]==403
    assert post(2)[0]==400
    assert post(0,1)[0]==409
    code,nonce=post()
    assert code==202 and post()[0]==409
    cmd=json.loads(exchange(sw))
    assert cmd['nonce']==nonce and cmd['target']==1
    sw['result']=dict(nonce=nonce,status='occupied')
    assert not exchange(sw)
    assert json.load(urlopen(url))['result']['status']=='occupied'
    url=url.replace('/switches','/drive')
    sw['cabs']=[dict(id='9007199254740993',session=None),dict(id='42',session='second')]
    assert not exchange(sw)
    def drive(mode,value=0,session='',uid='9007199254740993'):
        body=dict(worldId=1,id=uid,mode=mode,value=value,session=session)
        headers={'Host':'127.0.0.1:65003','Origin':s.ORIGIN,'X-Rails-Key':key}
        try:
            with urlopen(Request(url,json.dumps(body).encode(),headers=headers),timeout=2) as res:
                return res.status,json.load(res)['message']
        except HTTPError as exc:
            return exc.code,None
    for mode,value in [('gear',3),('manual',-101),('cruise',0),('cruise',121),('manual',True)]:
        assert drive(mode,value)[0]==400
    assert drive('manual',50,uid='missing')[0]==409
    assert drive('openDoors')[0]==409
    sw['cabs'][0].update(doorControl=True,passengerCars=2,speed=0,power=0,brake=100)
    assert not exchange(sw)
    for mode in ('openDoors','closeDoors'):
        code,nonce=drive(mode)
        assert code==202 and json.loads(exchange(sw))['mode']==mode
        sw['result']=dict(nonce=nonce,status='ok')
        assert not exchange(sw)
    code,first=drive('cruise',30)
    assert code==202
    packet=json.loads(exchange(sw))
    assert packet['id']=='9007199254740993' and packet['value']==30 and packet['nonce']==first
    sw['result']=dict(nonce=first,status='ok')
    sw['cabs'][0]['session']=first
    assert not exchange(sw)
    assert drive('keep',session='stale')[0]==409
    assert drive('keep',session=first)[0]==202
    assert drive('keep',session='second',uid='42')[0]==202
    assert set(json.loads(exchange(sw))['pulse'])=={first,'second'}
    s.heartbeats[first]-=3
    assert json.loads(exchange(sw))['pulse']==['second']
    assert drive('manual',-50,session=first)[0]==202
    assert drive('stop')[0]==202
    assert json.loads(exchange(sw))['mode']=='stop'
    url=url.replace('/drive','/switches')
    sw['control']=False
    assert not exchange(sw) and post()[0]==503
http.shutdown()
http.server_close()
print('OK')
