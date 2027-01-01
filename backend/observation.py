"""Read-only block observation. No authority to clear routes or move points."""
from collections import Counter, defaultdict
from math import ceil, isfinite


def graph(rows, cuts=None):
    cuts=cuts or {}
    def endpoint(uid,side):
        return cuts[uid][-1]['after'] if side and uid in cuts else uid
    counts = Counter(r['id'] for r in rows)
    tracks = {r['id']: r for r in rows if r['id'] and counts[r['id']] == 1
              and isfinite(r['length']) and r['length'] > 0 and len(r['ends']) == 2}
    adjacent = defaultdict(set)
    groups = defaultdict(set)
    links = {}
    issues = len(rows) - len(tracks)
    for uid, rail in tracks.items():
        if rail['group']:
            groups[rail['group']].add(uid)
        for side, port in enumerate(rail['ends']):
            if not port:
                issues += 1
                continue
            if port['blocked'] or port['link'] is None:
                continue
            dest = port['next']
            other = tracks.get(dest)
            if not other or other['disabled']:
                issues += 1
                continue
            entries = [i for i, end in enumerate(other['ends'])
                       if end and end['port'] == port['link'] and end['link'] == port['port']]
            if len(entries) != 1:
                issues += 1
                continue
            entry = entries[0]
            reverse = other['ends'][entry]
            if reverse['blocked']:
                continue
            links[uid, side] = dest, 1-entry
            if not rail['group'] and not other['group'] and reverse['next'] == uid:
                a,b=endpoint(uid,side),endpoint(dest,entry)
                adjacent[a].add(b)
                adjacent[b].add(a)
    # Switch paths share a single conflict zone. Ordinary chains form a block.
    for members in groups.values():
        for uid in members:
            adjacent[uid].update(members)
    blocks = {}
    for uid in sorted(set(tracks) | {c['after'] for cs in cuts.values() for c in cs}):
        if uid in blocks:
            continue
        todo = [uid]
        while todo:
            current = todo.pop()
            if current not in blocks:
                blocks[current] = uid
                todo.extend(adjacent[current])
    return tracks, blocks, links, issues


def detect(network, tracks, trains):
    """Compare per-car axle counts, never infer clearance from an empty list."""
    raw = network.get('detectors')
    live, direct, registry = (defaultdict(Counter) for _ in range(3))
    missing = 0
    for train in trains:
        for car in train['vehicles']:
            for axle in car.get('axles') or []:
                if axle and axle.get('path') in tracks:
                    live[axle['path']][str(car['id'])] += 1
    unknown = set()
    if raw is not None:
        unknown.update(raw['unknown'])
        for item in raw['contacts']:
            if item['path'] in tracks:
                direct[item['path']][str(item['id'])] += 1
            else:
                missing += 1
        for car in raw['registry']:
            for path in car['paths']:
                if path in tracks:
                    registry[path][str(car['id'])] += 1
                else:
                    missing += 1
    hits = {}
    for uid in tracks:
        a, b, c = live.get(uid, {}), direct.get(uid, {}), registry.get(uid, {})
        if uid in unknown:
            state = 'unknown'
        elif not (a or b or c):
            continue
        elif raw is None:
            state = 'live'
        elif c and not (a or b):
            state = 'registry'
        elif a == b == c:
            state = 'confirmed'
        else:
            state = 'difference'
        hits[uid] = dict(state=state, live=a, direct=b, registry=c,
                         vehicles=sorted(set(a) | set(b) | set(c)), group=tracks[uid]['group'])
    return dict(available=raw is not None, unmatched=missing, hits=hits)


def wreck_zones(network,tracks):
    sets=network.get('wrecks') or []
    count=network['rigidized']
    if not isinstance(sets,list) or len(sets)!=count:
        return [],{},count
    cars={}
    blocked={}
    for group in sets:
        if not isinstance(group,list) or not group:
            return [],{},count
        for car in group:
            if (not isinstance(car,dict) or not car.get('id') or car['id'] in cars
                or not all(isinstance(car.get(k),(float,int)) and isfinite(car[k]) for k in ('x','z','radius'))
                or car['radius']<=0 or not isinstance(car.get('paths'),list)
                or any(uid not in tracks for uid in car['paths'])):
                return [],{},count
            cars[car['id']]=car
            for uid in car['paths']:
                blocked[tracks[uid]['group'] or uid]=car['id']
    return list(cars.values()),blocked,0


def observe(network, trains, world, devices=()):
    cuts={}
    by_id={r['id']:r for r in network['tracks']}
    for d in sorted(devices,key=lambda d:d.get('fraction',0)):
        uid=d.get('path')
        if not d['section'] or not uid or uid not in by_id or by_id[uid]['group']:
            continue
        cs=cuts.setdefault(uid,[])
        if cs and abs(d['fraction']-cs[-1]['fraction'])*by_id[uid]['length']<.05:
            continue
        cs.append(dict(d,after=uid+'@'+str(len(cs)+1)))
    tracks, blocks, links, issues = graph(network['tracks'],cuts)
    spans={}
    for uid,rail in tracks.items():
        cs=cuts.get(uid,[])
        bounds=[0]+[c['fraction']*rail['length'] for c in cs]+[rail['length']]
        keys=[uid]+[c['after'] for c in cs]
        spans[uid]=[(a,b,blocks[k]) for a,b,k in zip(bounds,bounds[1:],keys)]
    occupied, guarded = defaultdict(set), defaultdict(set)
    report = []
    for train in trains:
        cars = train['vehicles']
        if not cars:
            issues += 1
            continue
        name = str(cars[0]['id'])
        speed = train['speedKmh'] / 3.6
        # Preview only: two seconds reaction, 0.4 m/s² deceleration, 30 m margin.
        horizon = ceil(30 + abs(speed)*2 + speed**2/.8)
        missing = 2 * max(0, train['expectedCars'] - len(cars))
        uncertain = set()
        taken, protected = set(), set()
        for car in cars:
            axles = car.get('axles') or []
            missing += max(0, 2-len(axles))
            for axle in axles:
                rail = tracks.get(axle['path']) if axle else None
                if not rail or not 0 <= axle['distance'] <= rail['length'] + .1:
                    missing += 1
                    continue
                uid = rail['id']
                if rail['disabled']:
                    uncertain.add(uid)
                offset = axle['distance']
                if axle['reversed']:
                    offset = rail['length'] - offset
                forward = int((speed > 0) ^ car['rotated'] ^ axle['reversed'])
                # Protect overhangs behind each axle and look ahead along the selected path.
                for side in (0, 1):
                    body = car['length']/2
                    reach = max(5, body + 2)
                    if abs(speed) < .05 or side == forward:
                        reach += horizon
                    travelled=0
                    start=min(rail['length'],max(0,offset))
                    state = uid, side
                    seen = set()
                    while travelled <= reach and state not in seen:
                        seen.add(state)
                        path,direction=state
                        length=tracks[path]['length']
                        for lo,hi,key in spans[path]:
                            if (direction and hi<start) or (not direction and lo>start):
                                continue
                            distance=travelled+max(0,lo-start if direction else start-hi)
                            if distance<=body:
                                taken.add(key)
                            elif distance<=reach:
                                protected.add(key)
                        travelled+=length-start if direction else start
                        if travelled>reach:
                            break
                        if state not in links:
                            uncertain.add(state[0])
                            break
                        state = links[state]
                        start=0 if state[1] else tracks[state[0]]['length']
        protected -= taken
        for key in taken:
            occupied[key].add(name)
        for key in protected:
            guarded[key].add(name)
        report.append(dict(id=name, horizon=horizon, missing=missing, boundaries=len(uncertain),
                           occupied=sorted(taken), guarded=sorted(protected)))
    conflicts = {key: sorted(occupied[key] | guarded[key]) for key in set(occupied) | set(guarded)
                 if len(occupied[key] | guarded[key]) > 1}
    marks = {}
    for uid, key in blocks.items():
        status = 'conflict' if key in conflicts else 'occupied' if occupied.get(key) else 'guarded' if guarded.get(key) else None
        if status:
            marks[uid] = status
            if uid in tracks and tracks[uid]['group']:
                marks[tracks[uid]['group']] = status
    wrecks,blocked,missing=wreck_zones(network,tracks)
    for uid in blocked:
        marks[uid]='wreck'
        for cut in cuts.get(uid,[]):
            marks[cut['after']]='wreck'
    return dict(worldId=world, version=network['version'], tracks=len(tracks),devices=devices,cuts=cuts,
                wrecks=wrecks,wreckPaths=blocked,
                deviceSource='live' if network.get('devices') is not None else 'save',
                detectors=detect(network, tracks, trains),
                blockCount=len(set(blocks.values())), blocks=blocks, marks=marks,
                conflicts=conflicts, trains=report, issues=issues+network['warnings'],
                unobserved=network['unloaded']+missing)
