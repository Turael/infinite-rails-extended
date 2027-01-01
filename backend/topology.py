import math

def trace(points,rails):
    """Collapse continuous rail segments until another switch port or a dead end."""
    nodes=[]
    edges=[]
    ports=[]
    def node(x,z):
        for i,(a,b) in enumerate(nodes):
            if math.hypot(x-a,z-b)<.12:
                return i
        nodes.append((x,z))
        edges.append([])
        ports.append([])
        return len(nodes)-1
    for index,line in enumerate(rails):
        a,b=node(*line[:2]),node(*line[-2:])
        edges[a].append((b,index+1))
        edges[b].append((a,-index-1))
    for p in points:
        if p.get('label'):
            positions=p.get('ports',[p]+p['routes'])
            p['to']=[None]*len(positions)
            p['sections']=[[] for _ in positions]
            for j,q in enumerate(positions):
                ports[node(q['x'],q['z'])].append((p,j))
    for start,items in enumerate(ports):
        for p,j in items:
            section=p['sections'][j]
            i=start
            seen=set()
            while i not in seen:
                seen.add(i)
                ends=[(q['id'],k) for q,k in ports[i] if q is not p]
                if ends:
                    if len(ends)==1:
                        p['to'][j]=ends[0]
                    break
                onward=[(n,index) for n,index in edges[i] if n not in seen]
                if len(onward)!=1:
                    break
                i,index=onward[0]
                section.append(index)
