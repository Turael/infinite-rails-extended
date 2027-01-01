import _backend
import unittest
from observation import observe


def port(n, link=None, dest=None):
    return dict(port=n, link=link, next=dest, blocked=False)


def rail(uid, a, b, group=None):
    return dict(id=uid, length=100, group=group, disabled=False, ends=[a,b])


def train(uid, path, distance=80, speed=36, reversed=False):
    axle=dict(path=path,distance=distance,reversed=reversed)
    car=dict(id=uid,axles=[axle,axle],length=10,rotated=False)
    return dict(vehicles=[car],expectedCars=1,speedKmh=speed)


class Monitor(unittest.TestCase):
    def setUp(self):
        self.rows=[
            rail('a',port(1),port(2,3,'b')),
            rail('b',port(3,2,'a'),port(4,5,'w1')),
            rail('w1',port(5,4,'b'),port(6,7,'c'),'w1'),
            rail('w2',port(5,4,'b'),port(8,9,'d'),'w1'),
            rail('c',port(7,6,'w1'),port(10)),
            rail('d',port(9,8,'w2'),port(11))]
        self.net=dict(tracks=self.rows,version=1,warnings=0,unloaded=0,rigidized=0)

    def check(self,*trains):
        return observe(self.net,trains,1)

    def test_route_changes(self):
        t=train(1,'b')
        o=self.check(t)
        self.assertEqual(o['blockCount'],4)
        self.assertEqual(o['marks'],dict(a='occupied',b='occupied',w1='guarded',w2='guarded',c='guarded'))
        self.rows[1]['ends'][1]['next']='w2'
        o=self.check(t)
        self.assertNotIn('c',o['marks'])
        self.assertEqual(o['marks']['d'],'guarded')

    def test_negative_and_reversed(self):
        self.assertNotIn('w1',self.check(train(1,'b',speed=-36))['marks'])
        self.assertNotIn('w1',self.check(train(1,'b',reversed=True))['marks'])
        self.assertIn('w1',self.check(train(1,'b',distance=20,speed=-36,reversed=True))['marks'])

    def test_conflict_and_tail(self):
        t=train(1,'c')
        t['vehicles']+=train(2,'w2')['vehicles']
        t['expectedCars']=2
        o=self.check(t,train(3,'b'))
        self.assertEqual(o['marks']['w1'],'conflict')
        self.assertEqual(o['conflicts']['w1'],['1','3'])

    def test_unknown(self):
        self.rows[1]['ends'][1]['next']='?'
        o=self.check(train(1,'b'),train(2,'?'))
        self.assertGreater(o['issues'],0)
        self.assertEqual(o['trains'][1]['missing'],2)
        self.assertNotIn('w1',o['marks'])

    def test_detector_sources(self):
        t=train(26,'a')
        self.assertEqual(self.check(t)['detectors']['hits']['a']['state'],'live')
        self.net['detectors']=dict(contacts=[dict(path='a',id='26')]*2,
            registry=[dict(id='26',paths=['a','a']),dict(id='31',paths=['c','missing'])],
            unknown=['d'])
        result=self.check(t)['detectors']
        self.assertEqual(result['hits']['a']['state'],'confirmed')
        self.assertEqual(result['hits']['c']['state'],'registry')
        self.assertEqual(result['hits']['d']['state'],'unknown')
        self.assertEqual(result['unmatched'],1)
        self.net['detectors']['contacts'].pop()
        self.assertEqual(self.check(t)['detectors']['hits']['a']['state'],'difference')

    def test_sections_and_train_tail(self):
        devices=[dict(path='b',fraction=f,t=f,id=str(i),section=i!=2)
                 for i,f in enumerate((.25,.75,.5))]
        def view(*cars):
            t=train(26,'b',speed=0)
            t['vehicles']=[train(i,'b',d,0,rev)['vehicles'][0]
                           for i,(d,rev) in enumerate(cars)]
            t['expectedCars']=len(cars)
            return observe(self.net,[t],1,devices)
        o=view((50,False))
        self.assertEqual(o['blockCount'],6)
        self.assertEqual(o['marks']['b@1'],'occupied')
        self.assertEqual(o['marks']['b@2'],'guarded')
        self.assertEqual(o['marks']['a'],'guarded')
        self.assertEqual(view((10,True))['marks']['b@2'],'occupied')
        self.assertEqual(view((90,False),(70,False))['marks']['b@1'],'occupied')
        self.assertEqual(view((78,False))['marks']['b@1'],'occupied')
        self.assertNotEqual(view((90,False))['marks'].get('b@1'),'occupied')
        self.assertEqual(self.check()['blockCount'],4)

    def test_parallel_tracks(self):
        from sectors import markers
        plan=dict(railIds=['left','right'],rails=[[x,0,x,2,x,8,x,10] for x in (0,3)],
                  heights=[[0]*4]*2)
        a,b=markers(plan,[dict(id=x,x=x,y=.2,z=5,section=True) for x in (2.9,1.5)])
        self.assertEqual(a['path'],'right')
        self.assertAlmostEqual(a['fraction'],.5,places=4)
        self.assertNotIn('path',b)

if __name__=='__main__':
    unittest.main()

