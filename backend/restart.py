"""One-time handover of stopped services between two API processes."""
import json
import sys
from pathlib import Path
from urllib.request import urlopen

from shuttle import Shuttle, require, right_hand_tracks, find_train
from sectors import markers
import gleisplan


def stopped(sw, jobs):
    require(not sw.get('commandPending') and not any(c.get('session') for c in sw['cabs']),
            'Fernsteuerung abgeben und ausstehende Befehle abwarten.')
    for j in jobs:
        uid=j['id']
        require(j['state']=='paused' and not j['pending'],f'F{uid} pausieren und Bremsbestätigung abwarten.')
        cab=next((c for c in sw['cabs'] if c['id']==uid),None)
        require(cab and cab['speed']<.03 and cab['brake']==100 and not cab['power'],
                f'F{uid} muss mit voller Bremse stehen.')


def rebuild(data,sw,trains,plan):
    require(sw['control'] and sw['worldId']==data['worldId']==plan['worldId'],'Spielwelt gewechselt')
    jobs=data['jobs']
    stopped(sw,jobs)
    geometry=right_hand_tracks(plan)
    devices=markers(plan,sw['_network']['devices'])
    restored={}
    for j in jobs:
        uid=j['id']
        route=next((x for x in plan['routes'] if x['id']==j['route']),None)
        require(route and uid not in restored,f'F{uid}: Route fehlt oder Auftrag doppelt')
        names=[s['name'] for s in route['stops']]
        # Older servers publish names only. Never guess which visit to resume.
        visits=[i for i,name in enumerate(names) if name==j['target'] and names[i-1]==j['origin']
                and i==j.get('dest',i)]
        require(len(visits)==1,f'F{uid}: Nächster Halt nicht eindeutig')
        stops=[]
        for i,key in enumerate(j['stops']):
            paths=[m['path'] for m in devices if m['id']==key and m['section'] and m.get('path')]
            require(len(paths)==1 and ('stopPaths' not in j or j['stopPaths'][i]==paths[0]),
                    f'F{uid}: Haltepunkt {key} verändert')
            stops.append([key,paths[0]])
        req=dict(worldId=data['worldId'],id=uid,route=j['route'],dest=visits[0],
                 stops=stops,speed=j['speed'],dwell=j['dwell'])
        # Rebuild from the original leg, not the cab: a leading cab can
        # already be beyond the detector when the train centre is at the stop.
        start=j.get('legStart')
        if not start:
            key=j['path'][0]
            rail=next(r for r in sw['_network']['tracks'] if r['id']==key)
            start=(key,rail['length']/2)
        job=Shuttle(req,sw,trains,plan,geometry,leg_start=tuple(start))
        # Older versions advanced the destination before a failed reversal.
        # Only migrate a stale inbound path at the verified origin platform.
        old_path=j['path']
        new_path=job.info()['path']
        origin=job.ends[job.dest-1]
        bounds=job.extent(find_train(sw,trains,uid)[1],job.rails)
        at_origin=(bounds and abs(job.planned[job.dest][1]-job.remaining)<=8
                   and old_path[-1]==origin[0] and 'runout' not in j
                   and 'Kein durchgehend rechter Fahrweg' in j['message'])
        require(job.cars==j.get('cars',job.cars) and
                ((job.gear==j['gear'] and new_path==old_path) or at_origin),
                f'F{uid}: Zugverband oder Fahrweg verändert')
        job.runout=max(1.,min(3.5,j.get('runout',1.8)))
        job.arrival_pending=j.get('arrivalPending',False)
        job.state='paused'
        job.log=j['log']
        job.note('Nach Serverneustart pausiert')
        job.reserved.update(j['reserved'])
        job.claims=set(j.get('claims',j['reserved']))
        restored[uid]=job
    return restored


def prepare():
    def read(endpoint):
        with urlopen('http://127.0.0.1:65003/api/v1/'+endpoint,timeout=5) as response:
            return json.load(response)
    sw=read('switches')
    jobs=sw['shuttles']
    stopped(sw,jobs)
    data=dict(worldId=sw['worldId'],jobs=jobs)
    if jobs:
        sw['_network']=read('network')
        require(sw['_network']['worldId']==sw['worldId'],'Spielwelt gewechselt')
        checked=rebuild(data,sw,read('trains'),gleisplan.current())
        latest=read('switches')
        stopped(latest,latest['shuttles'])
        require(latest['worldId']==sw['worldId'] and latest['shuttles']==jobs,
                'Aufträge während der Prüfung geändert. Erneut versuchen.')
        for j in jobs:
            j['cars']=checked[j['id']].cars
    return data


if __name__=='__main__':
    try:
        data=prepare()
    except (ValueError,OSError,KeyError,IndexError,StopIteration,TypeError) as exc:
        sys.exit(f'Neustart nicht möglich: {exc}')
    if len(sys.argv)>1 and data['jobs']:
        Path(sys.argv[1]).write_text(json.dumps(data),encoding='utf8')
    print(len(data['jobs']),'pausierte Pendelaufträge geprüft.')
