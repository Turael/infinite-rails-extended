import unittest
import _backend
from gleisplan import connect
from topology import trace


class CrossingTests(unittest.TestCase):
    def test_four_ports_at_essen(self):
        points=[dict(id=name,label=name,x=x,z=z,kind=kind,yaw=yaw,paths=2)
                for name,x,z,kind,yaw in [
                    ('W79',8763.64,5154.54,122,238.969635),
                    ('W80',8759.99,5160.64,125,239.305786),
                    ('W81',8808.4,5183.73,93,66.63772),
                    ('W82',8836.25,5197.93,125,59.30583),
                    ('W83',8832.61,5204.03,122,58.96961)]]
        connect(points,[])
        trace(points,[])
        crossing=points[2]
        self.assertEqual(crossing['routes'],[])
        self.assertEqual(crossing['to'],[(k,2) for k in ('W82','W80','W83','W79')])
        for i,(name,port) in enumerate(crossing['to']):
            other=next(p for p in points if p['id']==name)
            self.assertEqual(other['to'][port],('W81',i))

    def test_other_angles(self):
        import math
        for kind,angle in [(4,45),(8,90)]:
            p=dict(id='cross',label='X',x=0,z=5,kind=kind,yaw=0,paths=2)
            x,z=5*math.sin(math.radians(angle)),5*math.cos(math.radians(angle))
            rails=[[u,v,2*u,2*v] for u,v in [(0,5),(0,-5),(-x,z),(x,-z)]]
            connect([p],rails)
            trace([p],rails)
            self.assertEqual(p['sections'],[[1],[2],[3],[4]])


if __name__=='__main__':
    unittest.main()
