"""Single-player shuttle dispatcher. All outputs go through the normal command pipe."""
from collections import defaultdict
from copy import copy
from heapq import heappush, heappop
import math
import time

SECTOR_MARGIN = 5.0  # metres between the leading buffer and the protected boundary


class Blocked(ValueError):
    pass


def require(test, reason):
    if not test:
        raise Blocked(reason)


def position(car, rails):
    axle = car['axles'][0]
    uid = axle['path']
    length = rails[uid]['length']
    offset = axle['distance']
    require(0 <= offset <= length + .1, 'Achsposition unklar')
    return uid, length-offset if axle['reversed'] else offset


# RailType CROSS45, CROSS90 and CROSS15, each in three materials.
CROSSING_TYPES = {3,4,5,6,7,8,92,93,94}


def switches(rails, sw, points=()):
    """Map paths to conflict group and command state. Fixed crossings have no command."""
    fixed={p['id'] for p in points if p.get('kind') in CROSSING_TYPES and p.get('paths')==2}
    groups = defaultdict(list)
    for r in rails.values():
        if r['group']:
            groups[r['group']].append(r['id'])
    result = {}
    for group, ids in groups.items():
        count = sw['counts'].get(group)
        if group in fixed:
            # Four separate ports: the two lines cross without connecting.
            ends=[e for uid in ids for e in rails[uid]['ends']]
            if (count is None and len(ids)==2 and group in ids and len(ends)==4
                    and len({e['port'] for e in ends if e})==4):
                result.update({uid:(group,None) for uid in ids if not rails[uid]['disabled']})
            continue
        if count != len(ids) or group not in ids:
            continue
        # The path index is the penultimate component of the game's legacy ID.
        prefix, _, suffix = group.rsplit('_', 2)
        paths = [f'{prefix}_{i}_{suffix}' for i in range(count)]
        if set(paths) == set(ids):
            # Four-path switches use a state table. States 0,1,2,3 select
            # legacy paths 0,2,3,1 respectively. Commands need the inverse.
            states = (0,3,1,2) if count==4 else range(count)
            result.update({uid:(group,state) for uid,state in zip(paths,states)})
    return result


def right_hand_tracks(plan):
    """Classify every spline, including short links and terminal tracks.

    A train may enter a parallel pair only with the other line on its left.
    -1 denotes conflicting evidence to resolve against the route topology.
    """
    lines=plan.get('rails',[])
    ids=plan.get('railIds',[])
    heights=plan.get('heights',[])
    require(len(lines)==len(ids)==len(heights),'Gleisgeometrie unvollständig')
    cells=defaultdict(list)
    sides=defaultdict(set)
    radius=12.0
    for uid,r,h in zip(ids,lines,heights):
        def at(t):
            s=1-t
            return tuple(a*s**3+3*b*t*s*s+3*c*t*t*s+d*t**3
                         for a,b,c,d in (r[::2],r[1::2],h))
        # Bound chord length even when a short parallel section adjoins a long curve.
        steps=max(4,math.ceil(max(math.dist(r[i:i+2],r[i+2:i+4]) for i in (0,2,4))*3/5))
        prev=at(0)
        for j in range(1,steps+1):
            point=at(j/steps)
            x,z,y=prev
            dx,dz,dy=(b-a for a,b in zip(prev,point))
            prev=point
            length=math.hypot(dx,dz)
            if not length:
                continue
            cx,cz=math.floor(x/radius),math.floor(z/radius)
            for ix in range(cx-2,cx+3):
                for iz in range(cz-2,cz+3):
                    for key,u,v,w,vx,vz,vy,size in cells.get((ix,iz),()):
                        if key==uid:
                            continue
                        dot=dx*vx+dz*vz
                        if abs(dot)<.98*length*size:
                            continue
                        # Require overlap along the rails, not just close endpoints.
                        start=((u-x)*dx+(v-z)*dz)/(length*length)
                        end=start+dot/(length*length)
                        lo=max(0,min(start,end))
                        hi=min(1,max(start,end))
                        if hi<=lo+1e-6:
                            continue
                        t=(hi+lo)/2
                        f=(t-start)/(end-start)
                        if abs(y+t*dy-w-f*vy)>1.5:
                            continue
                        lateral=(dx*(v+f*vz-z)-dz*(u+f*vx-x))/length
                        # At the outer edge of the search strip, diverging station
                        # tracks must not impose a direction on a single line.
                        if 2.5<=abs(lateral)<=radius and (abs(lateral)<=9 or abs(dot)>=.999*length*size):
                            sides[uid].add(int(lateral>0))
                            sides[key].add(int((lateral<0)==(dot>0)))
            cells[cx,cz].append((uid,x,z,y,dx,dz,dy,length))
    return {uid:next(iter(votes)) if len(votes)==1 else -1 for uid,votes in sides.items()}


def corridor_rules(rails, choices, ends, geometry):
    """Distinguish a shared station approach from a usable parallel route."""
    if not geometry:
        return {}
    # Test physical connectivity independently of occupancy, switch settings and
    # temporary closures. A blocked right lane must never legalise a left run.
    ports=defaultdict(list)
    for uid,rail in rails.items():
        for side,port in enumerate(rail['ends']):
            if port:
                ports[port['port']].append((uid,1-side))
    edges=defaultdict(list)
    for uid,rail in rails.items():
        for side,port in enumerate(rail['ends']):
            if port and port['link'] is not None:
                for other,direction in ports[port['link']]:
                    if rails[other]['ends'][1-direction]['link']==port['port']:
                        edges[uid,side].append((other,direction))

    def reachable(start,goal,skip,directions=None):
        if skip in (start,goal):
            return False
        todo=[(start,0),(start,1)]
        visited=set()
        while todo:
            node=todo.pop()
            if node in visited or node[0]==skip:
                continue
            if directions and directions.get(node[0],node[1])!=node[1]:
                continue
            if node[0]==goal:
                return True
            visited.add(node)
            todo.extend(edges[node])
        return False

    a,b=ends
    require(a[0]!=b[0] or a[0] not in geometry,
            'Beide Halte liegen auf demselben Richtungsgleis')
    baseline,_=route(rails,choices,a,b)
    shared={uid for uid,_,_ in baseline if uid in geometry and
            not reachable(a[0],b[0],uid) and not reachable(b[0],a[0],uid)}
    rules={uid:side for uid,side in geometry.items() if uid not in shared and side!=-1}
    # Resolve ambiguous station tracks using both legs before reserving a direction.
    legs=((a,b),(b,a))
    used={}
    for start,goal in legs:
        path,_=route(rails,choices,start,goal,rules)
        for uid,side,_ in path:
            if geometry.get(uid)!=-1 or uid in shared:
                continue
            if used.get(uid,side)!=side:
                # Ignore closures here: a blocked parallel line is still a parallel line.
                if not any(reachable(x[0],y[0],uid,rules) for x,y in legs):
                    shared.add(uid)
            used[uid]=side

    # A shortest outbound path may take the only available return lane.
    # Try either leg first, keeping all unambiguous directions fixed.
    for order in (legs,legs[::-1]):
        assigned=rules.copy()
        try:
            for start,goal in order:
                path,_=route(rails,choices,start,goal,assigned)
                for uid,side,_ in path:
                    if geometry.get(uid)==-1 and uid not in shared:
                        assigned[uid]=side
        except Blocked:
            if order==legs:
                continue
            raise
        for uid,side in geometry.items():
            if side==-1 and uid not in shared:
                assigned.setdefault(uid,-1)
        return assigned


def route(rails, choices, start, target, directions=None):
    """Shortest continuous path, entering each rail through the connected port."""
    ports = defaultdict(list)
    for uid,r in rails.items():
        if (r['group'] and uid not in choices) or (not r['group'] and r['disabled']):
            continue
        for i,e in enumerate(r['ends']):
            if e and not e['blocked']:
                ports[e['port']].append((uid,1-i))
    origin, offset = start
    queue = []
    for side in (0,1):
        heappush(queue, (-(offset if side else rails[origin]['length']-offset),origin,side,[]))
    seen = set()
    while queue:
        base,uid,side,path = heappop(queue)
        if (uid,side) in seen:
            continue
        seen.add((uid,side))
        if directions and directions.get(uid,side)!=side:
            continue
        rail = rails[uid]
        path = path+[(uid,side,base)]
        if uid == target[0]:
            distance = base + (target[1] if side else rail['length']-target[1])
            if distance >= -.1:
                require(len(set(x[0] for x in path))==len(path), 'Fahrweg enthält Schleife')
                return path,distance
        end = rail['ends'][side]
        if not end or end['blocked']:
            continue
        for nxt,direction in ports.get(end['link'],[]):
            entry = rails[nxt]['ends'][1-direction]
            if entry['link']==end['port']:
                heappush(queue,(base+rail['length'],nxt,direction,path))
    if directions:
        raise Blocked('Kein durchgehend rechter Fahrweg – Gleisrichtung und Haltepunkte prüfen')
    raise Blocked('Kein durchgehender Fahrweg zwischen den Gleisen')


def find_train(sw,trains,uid):
    cab=next((c for c in sw.get('cabs',[]) if c['id']==uid),None)
    require(cab,'Lok nicht verfügbar')
    for train in trains:
        for car in train['vehicles']:
            if str(car['id'])==uid:
                return cab,train,car
    raise Blocked('Zug nicht verfügbar')


def brake_speed(distance, limit):
    # Allow for two telemetry round trips and conservative locomotive-only braking.
    if distance<=1.0:
        return 0
    return min(limit,max(2,int(3.6*(math.sqrt(.72**2+.32*(distance-1.5))-.72))))


def passenger_speed(distance, limit, actual_kmh, runout=1.8):
    # The cruise controller only applies brakes above target + 2 km/h.
    # Compensate on approach, then allow for run-out at the measured speed.
    if distance<=min(3.5, max(1.0, actual_kmh/3.6*runout)):
        return 0
    target=brake_speed(distance,limit+2)
    return max(1,target-2)


class Shuttle:
    def __init__(self,req,sw,trains,plan,geometry=None,*,leg_start=None):
        from sectors import markers
        self.world=sw['worldId']
        require(self.world==plan['worldId']==req['worldId'],'Falsche Welt')
        self.uid=req['id']
        self.runout=1.8
        self.waiting_for=None
        self.occupied_blocks=[]
        self.limit,self.dwell=req['speed'],req['dwell']
        require(type(self.limit)==int and 5<=self.limit<=80 and type(self.dwell)==int and 5<=self.dwell<=600,
                'Geschwindigkeit oder Aufenthalt ungültig')
        route_data=next((r for r in plan['routes'] if r['id']==req['route']),None)
        require(route_data and len(route_data['stops'])>=2,'Mindestens zwei Halte erforderlich')
        require(len(req['stops'])==len(route_data['stops']),'Für jeden Halt einen Haltepunkt wählen')
        self.route_id=req['route']
        self.names=[s['name'] for s in route_data['stops']]
        cab,train,car=find_train(sw,trains,self.uid)
        require(cab['running'] and cab['speed']<.03 and not cab['session'] and not cab['power'],
                'Lok im Stand mit laufendem Motor und ohne Fahrregler erforderlich')
        self.cars=[v['id'] for v in train['vehicles']]
        self.length=sum(v['length'] for v in train['vehicles'])
        net=sw['_network']
        require(net.get('devices') is not None,'Live-Detektoren fehlen')
        self.devices=markers(plan,net['devices'])
        self.rails={r['id']:r for r in net['tracks']}
        require(len(self.rails)==len(net['tracks']),'Mehrdeutige Gleis-IDs')
        self.choices=switches(self.rails,sw,plan["points"])
        self.labels={p['id']:p['label'] for p in plan['points'] if p.get('label')}
        self.ends=[]
        self.device_ids=[]
        self.device_positions=[]
        for i,station in enumerate(route_data['stops']):
            matches=[m for m in self.devices if m['section'] and m.get('path') and
                     [m['id'],m['path']]==req['stops'][i]]
            require(len(matches)==1,'Haltepunkt fehlt oder wurde verschoben')
            m=matches[0]
            require(math.hypot(m['x']-station['x'],m['z']-station['z'])<=250,'Haltepunkt außerhalb des Bahnhofs')
            self.ends.append((m['path'],m['fraction']*self.rails[m['path']]['length']))
            self.device_ids.append(m['id'])
            self.device_positions.append((m['id'],m['x'],m['z']))
        if geometry is None:
            geometry=right_hand_tracks(plan)
        # Each occurrence is a separate visit. The last visit leads back to
        # the first, even when both directions share an intermediate platform.
        self.roundtrip=set()
        self.planned=[]
        self.leg_rules=[]
        corridors={}
        for i,target in enumerate(self.ends):
            origin=self.ends[i-1]
            require(origin!=target,'Aufeinanderfolgende Halte müssen verschieden sein')
            pair=frozenset((origin,target))
            if pair not in corridors:
                corridors[pair]=corridor_rules(self.rails,self.choices,(origin,target),geometry)
            rules=corridors[pair]
            self.leg_rules.append(rules)
            path,distance=route(self.rails,self.choices,origin,target,rules)
            self.planned.append((path,distance))
            self.roundtrip.update(uid for uid,_,_ in path)
            require(distance>self.length,'Strecke kürzer als Zug')
        start=leg_start or position(car,self.rails)
        self.dest=req['dest']
        require(type(self.dest) is int and 0<=self.dest<len(self.ends),'Ziel fehlt')
        self.session=None
        self.pending=None
        self.log=[]
        self.arrival_pending=False
        self.reserved=set()
        self.claims=set()
        self.state='run'
        self.message=''
        self.until=0
        # Validate platform run-out and repeated switch groups before starting.
        for dest,(path,distance) in enumerate(self.planned):
            probe=copy(self)
            probe.dest=dest
            probe.reserved=set()
            probe.leg(car,self.ends[dest-1],prepared=(path,distance))
            self.roundtrip.update(probe.index)
        prepared=self.departure(start,self.dest)
        rules=self.leg_rules[self.dest]
        if prepared is None and start[0]!=self.ends[self.dest-1][0]:
            rules=corridor_rules(self.rails,self.choices,(start,self.ends[self.dest]),geometry)
        self.leg(car,start,rules,prepared)
        self.check(sw,trains,train,car)

    def note(self,msg):
        if self.message!=msg:
            self.message=msg
            self.log=([time.strftime('%H:%M:%S')+'  '+msg]+self.log)[:30]

    def departure(self,start,dest):
        # Extend only over plain, reciprocal platform rails behind the stop.
        # This lets a leading locomotive reverse from beyond the detector.
        path,total=self.planned[dest]
        path=path.copy()
        margin=self.length/2+8
        seen={k for k,_,_ in path}
        while path[0][2]>-margin:
            key,side,base=path[0]
            end=self.rails[key]['ends'][1-side]
            if not end or end['blocked'] or end['next'] in seen:
                break
            prev=self.rails.get(end['next'])
            if not prev or prev['group'] or prev['disabled']:
                break
            ports=[i for i,e in enumerate(prev['ends']) if e and not e['blocked']
                   and e['port']==end['link'] and e['link']==end['port'] and e['next']==key]
            if len(ports)!=1:
                break
            seen.add(prev['id'])
            path.insert(0,(prev['id'],ports[0],base-prev['length']))
        for key,side,base in path:
            if key==start[0]:
                offset=base+(start[1] if side else self.rails[key]['length']-start[1])
                if abs(offset)<=margin:
                    return [(k,d,b-offset) for k,d,b in path],total-offset
        return None

    def leg(self,car,start,departure=None,prepared=None):
        self.leg_start=start
        rules=self.leg_rules[self.dest] if departure is None else departure
        path,self.total=prepared or route(self.rails,self.choices,start,self.ends[self.dest],rules)
        self.path=path.copy()
        direction=next(d for k,d,_ in path if k==start[0])
        self.gear=2 if bool(direction)!=car['axles'][0]['reversed'] else 0
        self.remaining=self.total
        self.final_braking=False
        self.brake_sample=None
        self.progress=0
        self.reserved.clear()
        self.turnouts={}
        self.crossings=set()
        for uid,side,base in self.path:
            if uid in self.choices:
                group,target=self.choices[uid]
                if target is None:
                    require(group not in self.crossings,'Kreuzung doppelt im Fahrweg')
                    self.crossings.add(group)
                    continue
                require(group not in self.turnouts,'Weiche doppelt im Fahrweg')
                self.turnouts[group]=target
        # Allow half a consist beyond the stop, plus a small overrun margin.
        front=self.length/2+5
        uid,side,base=self.path[-1]
        while base+self.rails[uid]['length'] < self.total+front:
            end=self.rails[uid]['ends'][side]
            require(end and not end['blocked'] and end['next'] in self.rails,'Zu wenig Auslauf hinter dem Halt')
            nxt=self.rails[end['next']]
            require(not nxt['group'] and not nxt['disabled'] and nxt['id'] not in {p[0] for p in self.path},
                    'Haltepunkt zu dicht an einer Weiche oder einem Gleisende')
            base+=self.rails[uid]['length']
            uid=nxt['id']
            side=next(1-i for i,e in enumerate(nxt['ends']) if e and e['port']==end['link'])
            self.path.append((uid,side,base))
        self.index={uid:(side,b) for uid,side,b in self.path}
        # Include the initial approach and platform overrun as well as both
        # scheduled legs. Never silently reroute onto newly built tracks.
        self.protected=self.roundtrip.union(self.index)
        groups={self.rails[k]['group'] for k in self.protected}-{None}
        self.protected.update(k for k,r in self.rails.items() if r['group'] in groups)
        self.route_groups=groups
        self.note('Fahrweg nach '+self.names[self.dest]+' berechnet')

    def extent(self,train,tracks):
        """Return the buffer positions along this leg, independent of cab direction."""
        edges=[]
        for vehicle in train['vehicles']:
            axles=vehicle.get('axles') or []
            if len(axles)!=2:
                return None
            offsets=[]
            for axle in axles:
                if not axle or axle['path'] not in self.index:
                    return None
                key=axle['path']
                way,origin=self.index[key]
                dist=axle['distance']
                if axle['reversed']==bool(way):
                    dist=tracks[key]['length']-dist
                offsets.append(origin+dist)
            middle=sum(offsets)/2
            edges.extend((middle-vehicle['length']/2,middle+vehicle['length']/2))
        return (min(edges),max(edges)) if edges else None

    def can_yield(self,sw,trains,tracks,overlap):
        # Only relinquish advance reservations, never the train's footprint
        # or a switch near its leading buffer. A pending command may move it.
        if self.pending or self.session or self.state not in ('paused','run'):
            return False
        cab,train,_=find_train(sw,trains,self.uid)
        if (cab['session'] or cab['power'] or cab['brake']!=100 or
                abs(cab['speed'])>=.03 or abs(train['speedKmh'])>=.1 or
                [v['id'] for v in train['vehicles']]!=self.cars):
            return False
        bounds=self.extent(train,tracks)
        if not bounds:
            return False
        ahead=set()
        for key,_,start in self.path:
            rail=tracks.get(key)
            old=self.rails[key]
            if (not rail or rail['group']!=old['group'] or
                    abs(rail['length']-old['length'])>=.05 or
                    [(e['port'],e['link']) if e else None for e in rail['ends']]!=
                    [(e['port'],e['link']) if e else None for e in old['ends']]):
                return False
            resource=rail['group'] or key
            if resource in overlap:
                if start<=bounds[1]+self.length+5:
                    return False
                ahead.add(resource)
        return ahead==overlap

    def check(self,sw,trains,train,car,others=(),cache=None):
        from observation import observe
        net=sw['_network']
        require([v['id'] for v in train['vehicles']]==self.cars,'Zugverband geändert')
        require(not net['unloaded'],'Nicht alle Züge sichtbar · entladene Züge')
        live={(str(m['id']),m['x'],m['z']) for m in net['devices'] if m['section']}
        require(set(self.device_positions)<=live,'Haltepunkt verändert')
        tracks={r['id']:r for r in net['tracks']}
        require(len(tracks)==len(net['tracks']),'Mehrdeutige Gleis-IDs')
        reason='Fahrweg verändert – speichern und Pendelfahrt neu planen'
        for key in self.protected:
            old=self.rails[key]
            current=tracks.get(key)
            if old['group'] in self.crossings and key in self.index:
                require(current and not current['disabled'] and old['group'] not in sw['counts']
                        and all(e and not e['blocked'] for e in current['ends']),
                        'Kreuzung gesperrt oder verändert')
            require(current and current['group']==old['group'] and
                    abs(current['length']-old['length'])<.05 and
                    len(current['ends'])==len(old['ends'])==2 and all(
                        (a is None and b is None) or
                        (a and b and a['port']==b['port'] and a['link']==b['link'])
                        for a,b in zip(current['ends'],old['ends'])),reason)
        if self.route_groups:
            require(all(k in self.protected for k,r in tracks.items()
                        if r['group'] in self.route_groups),reason)
        uid,offset=position(car,tracks)
        require(uid in self.index,'Lok außerhalb des Fahrwegs')
        side,base=self.index[uid]
        progress=base+(offset if side else tracks[uid]['length']-offset)
        require(progress>=self.progress-1.5,'Falsche Fahrtrichtung')
        self.progress=max(self.progress,progress)
        self.remaining=self.total-progress
        # Project both axles of every vehicle into a common along-route coordinate.
        # This also works when the engine pushes or straddles the detector.
        bounds=self.extent(train,tracks)
        rear,front=progress-self.length,progress+self.length
        if bounds:
            rear,front=bounds
            self.remaining=self.total-(front+rear)/2
        else:
            require(self.remaining>=self.length+150 and progress<=self.length+5,
                    'Zugmitte außerhalb des Fahrwegs')
        if cache is None:
            cache={}
        if cache.get('devices')!=self.devices:
            cache.update(devices=self.devices,observation=observe(net,trains,self.world,self.devices))
        o=cache['observation']
        require(not o['unobserved'],'Nicht alle Züge sichtbar · Position entgleister Fahrzeuge fehlt')
        require(len(o['trains'])==len(trains) and not any(t['missing'] for t in o['trains']),
                'Unvollständige Achsdaten')
        own=str(train['vehicles'][0]['id'])
        occupied=set()
        for other,consist in zip(o['trains'],trains):
            if other['id']!=own:
                # A following train can project its guard through our entire
                # block. It must yield to us, not the other way round.
                extent=self.extent(consist,tracks)
                if bounds and extent and extent[1]<rear:
                    continue
                occupied.update(other['occupied']+other['guarded'])
        hits=o['detectors']
        require(hits['available'] and not hits['unmatched'],'Lücken im Fahrzeugregister')
        for key,h in hits['hits'].items():
            # Confirmed contacts are already assigned to their exact sector above.
            # Only ambiguous records must block the whole physical rail.
            if h['state']!='confirmed':
                for part in [key]+[m['after'] for m in o['cuts'].get(key,[])]:
                    occupied.add(o['blocks'][part])
        self.occupied_blocks=sorted(occupied)
        # Moving reservation, including the complete train behind and ahead of the cab.
        v=max(self.limit,abs(train['speedKmh']))/3.6
        horizon=self.length+v*v/.32+v*5+80
        # Claim the braking window and extend it through a contiguous stretch
        # shared with an approaching shuttle, before entering that stretch.
        claims=set()
        extending=False
        for key,direction,start in self.path:
            if start+tracks[key]['length']<rear-5:
                continue
            group=tracks[key]['group']
            opposing=any((key in j.index and j.index[key][0]!=direction)
                          or (group and (group in j.turnouts or group in j.crossings)) for j in others)
            if start>progress+horizon and not (extending and opposing):
                break
            extending=opposing
            claims.add(group or key)
        transfers=[]
        self.waiting_for=None
        for other in others:
            overlap=claims.intersection(other.claims | other.reserved)
            if not overlap:
                continue
            # The departing cab is already on the incoming train's route.
            # Transfer only if the latter is secured before the shared section.
            departing=uid in other.index and other.index[uid][0]!=side
            mutual=other.waiting_for==self.uid
            # A stable tie-break prevents two stopped services from repeatedly
            # taking the same advance reservation from one another.
            priority=departing or (mutual and self.uid<other.uid and abs(train['speedKmh'])<.1)
            if bounds and priority and other.can_yield(sw,trains,tracks,overlap):
                transfers.append((other,overlap))
            else:
                self.waiting_for=other.uid
                if bounds:
                    behind={tracks[k]['group'] or k for k,_,b in self.path
                            if b+tracks[k]['length']<rear-5}
                    self.claims=self.claims-behind
                    self.reserved=self.reserved-behind
                self.conflict=('Gegenseitige Sperre · F' if mutual else 'Warte auf freien Fahrweg · F')+other.uid
                self.linkIssue=None
                return []
        self.boundary=None
        locked=set()
        changes=[]
        conflict=None
        window=[]
        for path,direction,start in self.path:
            rail=tracks[path]
            end=start+rail['length']
            if end<rear-5 or start>progress+horizon:
                continue
            group=rail['group']
            wreck=o['wreckPaths'].get(group or path)
            if wreck:
                conflict=f'Fahrweg gesperrt · F{wreck} entgleist · {max(0,round(start-front))} m bis zum Gleisabschnitt'
                if group:
                    locked.add(group)
                break
            if group and start<=front:
                locked.add(group)
            # Keep points locked until the last buffer clears them. Only
            # evaluate travel authority from the leading buffer onwards.
            require(abs(rail['length']-self.rails[path]['length'])<.05 and
                    rail['group']==self.rails[path]['group'] and all(
                (a and b and a['link']==b['link'] and a['port']==b['port'] and not a['blocked']) or a==b
                for a,b in zip(rail['ends'],self.rails[path]['ends'])), 'Gleisverbindung verändert')
            window.append((path,direction))
            if bounds and end<=front:
                continue
            parts=o['cuts'].get(path,[])
            spans=[(0,path)]+[(m['fraction'],m['after']) for m in parts]
            for j,(f,key) in enumerate(spans):
                hi=spans[j+1][0] if j+1<len(spans) else 1
                lo,hi=(f,hi) if direction else (1-hi,1-f)
                if start+hi*rail['length']<=(front if bounds else rear-5) or start+lo*rail['length']>progress+horizon:
                    continue
                if o['blocks'][key] in occupied:
                    # Traverse spans in the direction of travel, including reverse
                    # runs and several detectors on the same physical rail.
                    distance=start+lo*rail['length']-front
                    if self.boundary is None or distance<self.boundary:
                        self.boundary=distance
            if self.boundary is not None:
                if self.boundary<=0:
                    conflict='Eigener Zugbereich belegt oder geschützt'
                if group:
                    window.pop()
                break
            if group:
                locked.add(group)
                if group in self.crossings:
                    continue
                target=self.turnouts[group]
                if sw['states'][group]!=target:
                    if start-front<5:
                        conflict='Weiche im Zugbereich verstellt'
                    changes.append((group,target,start-front))
        self.reserved=locked
        self.linkIssue=None
        if not changes:
            for (p,a),(q,b) in zip(window,window[1:]):
                exit_end=tracks[p]['ends'][a]
                entry=tracks[q]['ends'][1-b]
                if not exit_end or not entry or exit_end['next']!=q or entry['next']!=p or exit_end['blocked'] or entry['blocked']:
                    group=tracks[q]['group'] or tracks[p]['group']
                    label=self.labels.get(group,group) if group else None
                    if not exit_end or not entry:
                        reason='Gleisende fehlt'
                    elif exit_end['blocked'] or entry['blocked']:
                        reason='Gleisende gesperrt'
                    else:
                        reason='Anschluss weicht ab' if exit_end['next']!=q else 'Rückverweis weicht ab'
                    distance=round(self.index[q][1]-progress)
                    self.linkIssue=dict(label=label,group=group,source=p,target=q,side=a,
                        distance=distance,reason=reason,expected=self.turnouts.get(group),
                        actual=sw['states'].get(group),forward=exit_end and exit_end['next'],
                        reverse=entry and entry['next'])
                    where=label or p
                    conflict=f'Fahrweg nicht durchgehend bestätigt · {where} · {distance:+d} m · {reason}'
                    break
        self.claims=claims
        for other,overlap in transfers:
            other.claims.difference_update(overlap)
            other.reserved.difference_update(overlap)
        self.conflict=conflict
        return changes

    def info(self):
        return dict(id=self.uid,route=self.route_id,stops=self.device_ids,target=self.names[self.dest],
                    arrivalPending=self.arrival_pending,waitingFor=self.waiting_for,runout=self.runout,
                    dest=self.dest,legStart=self.leg_start,stopPaths=[k for k,_ in self.ends],
                    cars=self.cars,claims=sorted(self.claims),origin=self.names[self.dest-1],pending=bool(self.pending),
                    countdown=max(0,math.ceil(self.until-time.monotonic())) if self.state=='dwell' else None,
                    boundary=None if self.boundary is None else round(self.boundary,1),
                    state=self.state,message=self.message,log=self.log,distance=round(self.remaining,1),
                    speed=self.limit,dwell=self.dwell,gear=self.gear,conflict=self.conflict,linkIssue=self.linkIssue,
                    path=[p for p,_,b in self.path if b<=self.total],
                    reserved=list(self.reserved),turnouts=[dict(id=g,label=self.labels.get(g,g),target=v)
                    for g,v in self.turnouts.items()])

    def drive(self,mode,value=0):
        return dict(worldId=self.world,id=self.uid,mode=mode,value=value,session=self.session or '')

    def halt(self,state,reason):
        self.state=state
        self.note(reason)
        self.pending=None
        self.session=None
        self.waiting_for=None
        return self.drive('stop')

    def step(self,sw,trains,now,others=(),cache=None):
        cab,train,car=find_train(sw,trains,self.uid)
        require(cab['running'],'Motor aus')
        require(cab['session']==self.session,'Regler vom Spiel übernommen')
        stopped=cab['speed']<.03
        passengers=cab.get('passengerCars',0)
        if passengers:
            require('openCars' in cab and cab.get('doorControl',True),'Türdaten fehlen – Steuerung prüfen')
        opened=cab.get('openCars',0)
        if opened:
            self.note('Fahrgasttüren offen · vor Abfahrt manuell schließen')
            if not stopped or self.session or cab['brake']!=100 or cab['power']:
                return self.drive('stop')
            return None
        if self.state=='dwell' or self.arrival_pending:
            require([v['id'] for v in train['vehicles']]==self.cars,'Zugverband geändert')
            if now<self.until:
                self.note(self.names[self.dest]+' erreicht · Aufenthalt '+str(self.dwell)+' s')
            if not stopped or cab['brake']!=100 or cab['power'] or self.session:
                return self.drive('stop')
            if now<self.until:
                return None
            self.arrival_pending=True
            candidate=copy(self)
            candidate.arrival_pending=False
            candidate.reserved=set()
            candidate.dest=(self.dest+1)%len(self.ends)
            start=position(car,self.rails)
            prepared=self.departure(start,candidate.dest)
            require(prepared,'Lok außerhalb des geprüften Bahnsteigbereichs')
            candidate.leg(car,start,prepared=prepared)
            require(candidate.extent(train,self.rails),'Zugverband außerhalb des Bahnsteigbereichs')
            candidate.state='run'
            candidate.reserved=self.reserved.copy()
            changes=candidate.check(sw,trains,train,car,others,cache)
            self.__dict__.update(candidate.__dict__)
        else:
            changes=self.check(sw,trains,train,car,others,cache)
        if self.conflict or changes:
            v=cab['speed']/3.6
            if self.conflict or changes[0][2] < v*v/.4+5*v+35 or stopped:
                self.note(self.conflict or 'Fahrstraße wird gesichert')
                if not stopped or self.session or cab['brake']!=100 or cab['power']:
                    return self.drive('stop')
            if self.conflict:
                return None
            group,target,clearance=changes[0]
            if clearance<5:
                return self.drive('stop')
            self.note('Stelle '+self.labels.get(group,group)+' auf '+str(target))
            return dict(worldId=self.world,id=group,expected=sw['states'][group],target=target)
        if self.remaining < -5:
            # Couplers and brake run-out can consume a few additional metres.
            # Never extend the planned path, reverse or ignore a sector boundary.
            bounds=self.extent(train,self.rails)
            last,_,base=self.path[-1]
            if (not passengers or self.remaining < -8 or not bounds or
                    bounds[1]>base+self.rails[last]['length'] or self.boundary is not None):
                return self.halt('paused','Haltepunkt überfahren – Position prüfen')
        speed=(passenger_speed(self.remaining,self.limit,cab['speed'],self.runout) if passengers
               else brake_speed(self.remaining,self.limit))
        approach=self.boundary is not None and self.boundary-SECTOR_MARGIN<=self.remaining
        if approach:
            gap=self.boundary-SECTOR_MARGIN
            v=cab['speed']/3.6
            # A new obstruction can appear inside the normal braking curve.
            if gap<=1 or (not stopped and gap<=v*1.5+v*v/.8):
                self.note('Warte auf freie Fahrt' if stopped else 'Halt vor Sektorgrenze')
                if not stopped or self.session or cab['brake']!=100 or cab['power']:
                    return self.drive('stop')
                return None
            speed=min(speed,brake_speed(gap,self.limit))
        # Once the final brake command is sent, falling speed must not
        # cause another cruise command while the brakes are taking effect.
        if passengers and (not speed or (self.final_braking and self.remaining<=3.5)):
            if not self.final_braking and cab['speed']>=1:
                self.brake_sample=(self.remaining,cab['speed']/3.6)
            self.final_braking=True
            speed=0
        if not speed:
            if not stopped or self.session or cab['brake']!=100 or cab['power']:
                self.note('Bremsen am Ziel')
                return self.drive('stop')
            self.state='dwell'
            self.until=now+self.dwell
            if passengers:
                if self.brake_sample:
                    distance,velocity=self.brake_sample
                    measured=max(1.0,min(3.5,(distance-self.remaining)/velocity))
                    self.runout=round(.75*self.runout+.25*measured,3)
                    self.brake_sample=None
            self.note(self.names[self.dest]+' erreicht · Aufenthalt '+str(self.dwell)+' s')
            return None
        if cab['gear']!=self.gear:
            require(stopped and not self.session,'Richtung während der Fahrt verändert')
            if cab['brake']!=100 or cab['power']:
                return self.drive('stop')
            self.note('Fahrtrichtung wechseln')
            return self.drive('gear',self.gear)
        if approach:
            self.note('Bremsen vor Sektorgrenze' if speed<self.limit else 'Fahrt bis zur Sektorgrenze')
        else:
            self.note(('Zielbremsung · ' if speed<self.limit else 'Fahrt nach ')+self.names[self.dest])
        if cab['mode']!='cruise' or cab['value']!=speed:
            return self.drive('cruise',speed)
        return None
