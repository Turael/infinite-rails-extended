"""Bounded local shuttle event log. Never write session IDs or API keys."""
import json
from collections import deque
from threading import Lock
from datetime import datetime
import logging
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path
from queue import SimpleQueue
import time


recent=deque(maxlen=150)
recent_lock=Lock()
_previous=None


def events():
    with recent_lock:
        return list(reversed(recent))


def emit(event):
    event['time']=datetime.now().astimezone().isoformat(timespec='milliseconds')
    logging.getLogger('pendelbetrieb').info(json.dumps(event,ensure_ascii=False))


class Readable(logging.Formatter):
    """Resolve labels on the logging thread, never on the telemetry pipe."""
    def format(self,record):
        e=json.loads(record.getMessage())
        prefix=e['time'][:23].replace('T',' ')
        if e.get('kind')=='switch':
            label=e.get('label')
            if not label:
                try:
                    import gleisplan
                    plan=gleisplan.current()
                    if plan['worldId']==e['world']:
                        label=next((p.get('label') for p in plan['points'] if p['id']==e['switch']),None)
                except (OSError,ValueError,KeyError,TypeError):
                    pass
            line=f"{e['source']} | {label or e['switch']} | {e['before']} → {e['after']} | {e['message']}"
        elif 'cab' in e:
            c=e['cab']
            line=(f"F{e['id']} · Route {e['route']} → {e['target']} | {e['message']} | "
                  f"{e['remaining']:.1f} m · {c['speed']} km/h · Leistung {c['power']} % · "
                  f"Bremse {c['brake']} % · Türen {c['openCars']}/{c['passengerCars']}")
        else:
            line=e['message']
        line=prefix+' | '+' '.join(line.splitlines())
        with recent_lock:
            recent.append(dict(world=e.get('world'),kind=e.get('kind','train'),line=line))
        return line


def switch_event(cmd,source,message,label=None):
    if not cmd or cmd.get('mode') or 'target' not in cmd:
        return
    emit(dict(kind='switch',world=cmd['worldId'],switch=cmd['id'],label=label,
              before=cmd['expected'],after=cmd['target'],source=source,message=message))


def observe_switches(sw,manual,jobs):
    global _previous
    if not sw or 'states' not in sw:
        _previous=None
        return
    world=sw['worldId']
    states=sw['states']
    previous=_previous[1] if _previous and _previous[0]==world else {}
    _previous=(world,states.copy())
    confirmed=set()
    commands=[(manual,'Manuell · Gleisplan',None)]
    commands.extend((j.pending,'Automatik · F'+j.uid,j.labels) for j in jobs if j.pending)
    for cmd,source,labels in commands:
        if not cmd or cmd.get('mode') or cmd.get('worldId')!=world:
            continue
        result=sw.get('result') or {}
        status=(result.get('status') if cmd['nonce']==result.get('nonce') else
                sw.get('receipts',{}).get(cmd['nonce']))
        if status is None and cmd['expires']>time.time()*1000:
            continue
        key=cmd['id']
        if status=='ok' and states.get(key)==cmd['target']:
            confirmed.add(key)
            msg='Stellung bestätigt'
        else:
            msg=f"Rückmeldung: {status or 'Timeout'} · Iststellung {states.get(key,'?')}"
        switch_event(cmd,source,msg,labels.get(key) if labels else None)
    for key,value in states.items():
        if key in previous and previous[key]!=value and key not in confirmed and key in sw.get('counts',{}):
            switch_event(dict(worldId=world,id=key,expected=previous[key],target=value),
                         'Im Spiel beobachtet','Stellung geändert')


def start(folder):
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    file=RotatingFileHandler(folder/'pendelbetrieb.jsonl',maxBytes=5_000_000,backupCount=4,encoding='utf8')
    queue=SimpleQueue()
    readable=RotatingFileHandler(folder/'betrieb.log',maxBytes=5_000_000,backupCount=4,encoding='utf8')
    readable.setFormatter(Readable())
    listener=QueueListener(queue,file,readable)
    listener.start()
    logger=logging.getLogger('pendelbetrieb')
    logger.propagate=False
    logger.setLevel(logging.INFO)
    logger.handlers=[QueueHandler(queue)]
    return listener


def record(job,sw,trains,jobs):
    signature=(job.state,job.message,job.dest,job.conflict)
    now=time.monotonic()
    unchanged=getattr(job,'last_event',None)==signature
    if unchanged and (job.state!='run' or now-getattr(job,'last_sample',0)<10):
        return
    cab=next((c for c in sw.get('cabs',[]) if c['id']==job.uid),{})
    event=dict(time=time.strftime('%Y-%m-%dT%H:%M:%S%z'),world=job.world,id=job.uid,
               route=job.route_id,dest=job.dest,target=job.names[job.dest],stop=job.device_ids[job.dest],
               state=job.state,message=job.message,remaining=round(job.remaining,2),
               cab={k:cab.get(k) for k in ('speed','power','brake','gear','passengerCars','openCars','doorReport')},
               runout=job.runout)
    if not unchanged and (job.state=='paused' or job.conflict):
        event.update(path=job.path,turnouts=job.turnouts,states=sw.get('states'),
                     occupied=job.occupied_blocks,boundary=job.boundary,issue=job.linkIssue,
                     conflict=job.conflict,log=job.log,
                     fleet=[dict(id=j.uid,claims=sorted(j.claims),reserved=sorted(j.reserved),
                                 waitingFor=j.waiting_for) for j in jobs],
                     vehicles=[{k:v.get(k) for k in ('id','position','axles','length')}
                               for train in trains for v in train['vehicles']])
    emit(event)
    job.last_sample=now
    job.last_event=signature
