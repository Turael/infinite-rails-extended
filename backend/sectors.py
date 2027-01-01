"""Associate section detectors with saved cubic centre lines in three dimensions."""
import json
from functools import lru_cache
from math import dist


def saved_objects(chunk):
    for obj in chunk.get("worldObjects", []):
        if obj["ObjectType"] not in (160,354):
            continue
        try:
            meta=json.loads(bytes(obj["InternalData"]))
            pos=obj["LocalPosition"]
            yield dict(id=str(meta["DetectorID"]),section=bool(meta.get("Section",False)),
                       x=obj["ChunkX"]*128+pos["x"],y=pos["y"],z=obj["ChunkY"]*128+pos["z"])
        except (ValueError,TypeError,KeyError):
            continue


def project(curve, point):
    def at(t):
        s=1-t
        return tuple(a*s**3+3*b*t*s*s+3*c*t*t*s+d*t**3 for a,b,c,d in curve)
    samples=[at(i/64) for i in range(65)]
    lengths=[0.]
    for a,b in zip(samples,samples[1:]):
        lengths.append(lengths[-1]+dist(a,b))
    idx=min(range(65),key=lambda i:dist(samples[i],point))
    lo,hi=max(0,idx-1)/64,min(64,idx+1)/64
    for _ in range(22):
        a,b=(2*lo+hi)/3,(lo+2*hi)/3
        if dist(at(a),point)<dist(at(b),point): hi=b
        else: lo=a
    t=(lo+hi)/2
    i=int(t*64)
    return dist(at(t),point),t,(lengths[i]+dist(samples[i],at(t)))/max(.001,lengths[-1])


@lru_cache(maxsize=4)
def locate(geometry,devices):
    result=[]
    for uid,section,x,y,z in devices:
        point=(x,y,z)
        choices=[]
        for path,curve in geometry:
            if all(min(axis)-2<=v<=max(axis)+2 for axis,v in zip(curve,point)):
                choices.append((*project(curve,point),path))
        choices.sort()
        item=dict(id=uid,section=section,x=x,z=z)
        if choices:
            error,t,fraction,path=choices[0]
            item['error']=round(error,3)
            if error<1.6 and (len(choices)==1 or choices[1][0]-error>.15):
                item.update(path=path,t=t,fraction=fraction)
        result.append(item)
    return result


def markers(plan,devices):
    geometry=tuple((uid,(tuple(r[::2]),tuple(h),tuple(r[1::2])))
                   for uid,r,h in zip(plan['railIds'],plan['rails'],plan['heights']))
    return locate(geometry,tuple((str(d['id']),d['section'],d['x'],d['y'],d['z']) for d in devices))


def for_world(world,network):
    import gleisplan
    try:
        plan=gleisplan.current()
        if plan['worldId']==world:
            live=network.get('devices')
            return markers(plan,plan['devices'] if live is None else live)
    except (OSError,ValueError,TypeError,KeyError):
        pass
    return []
