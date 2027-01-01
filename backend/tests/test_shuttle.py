"""Exercise the shuttle without connecting to a running game."""
import unittest
from unittest.mock import patch
import time

import _backend
import server
from shuttle import Shuttle, brake_speed, right_hand_tracks, Blocked, route, corridor_rules
from test_observation import rail, port, train


class ShuttleTests(unittest.TestCase):
    def setUp(self):
        self.rows=[rail('a',port(1),port(2,3,'b')),
                   rail('b',port(3,2,'a'),port(4,5,'c')),
                   rail('c',port(5,4,'b'),port(6))]
        self.devices=[dict(id=k,path=k,x=i*100,y=0,z=0,fraction=.5,t=.5,section=True)
                      for i,k in enumerate('ac')]
        self.plan=dict(worldId=1,points=[],routes=[dict(id=2,trains=['26'],
                       stops=[dict(name=k,x=i*100,z=0) for i,k in enumerate('ac')])])
        self.cab=dict(id='26',openCars=0,doorControl=True,gear=2,running=True,mode=None,power=0,brake=0,speed=0,session=None)
        self.net=dict(tracks=self.rows,version=1,unloaded=0,rigidized=0,warnings=0,
                      detectors=dict(contacts=[],unknown=[],registry=[]),devices=self.devices)
        self.sw=dict(receipts={},worldId=1,control=True,cabs=[self.cab],states={},counts={},_network=self.net)
        self.trains=[train(26,'a',50,0)]
        self.req=dict(worldId=1,route=2,id='26',dest=1,speed=30,dwell=10,stops=[['a','a'],['c','c']])
        m=patch('sectors.markers',return_value=self.devices)
        m.start()
        self.addCleanup(m.stop)
        self.addCleanup(self.reset)
        self.sync()

    def reset(self):
        server.command=None
        server.shuttles.clear()
        server.heartbeats.clear()
        server.snapshot=(0,None,None)

    def sync(self):
        cars=[c for t in self.trains for c in t['vehicles']]
        self.net['detectors'].update(
            contacts=[dict(id=str(c['id']),path=a['path']) for c in cars for a in c['axles']],
            registry=[dict(id=str(c['id']),paths=[a['path'] for a in c['axles']]) for c in cars])

    def build(self):
        return Shuttle(self.req,self.sw,self.trains,self.plan)

    def test_remote_construction_and_removal(self):
        self.rows.append(rail('remote',port(11),port(12)))
        job=server.shuttles['26']=self.build()
        self.rows.pop()
        self.assertEqual(job.step(self.sw,self.trains,1)['mode'],'cruise')
        self.rows.append(rail('new',port(13),port(14)))
        server.snapshot=time.monotonic(),self.trains,self.sw
        self.assertEqual(server.shuttle_request(dict(self.req,action='recheck'))[0],200)
        self.assertEqual(job.step(self.sw,self.trains,2)['mode'],'cruise')
        self.rows[1]=dict(self.rows[1],length=105)
        with self.assertRaisesRegex(Blocked,'Fahrweg verändert'):
            job.step(self.sw,self.trains,3)

    def test_only_affected_service_pauses(self):
        self.rows.extend([rail('d',port(11),port(12,13,'e')),
                          rail('e',port(13,12,'d'),port(14,15,'f')),
                          rail('f',port(15,14,'e'),port(16))])
        self.devices.extend([dict(d,id=k,path=k) for d,k in zip(self.devices,'df')])
        self.trains.append(train(27,'d',50,0))
        self.sw['cabs'].append(dict(self.cab,id='27'))
        self.sync()
        server.shuttles['26']=self.build()
        self.req.update(id='27',stops=[['d','d'],['f','f']])
        server.shuttles['27']=self.build()
        self.rows.pop(1)
        self.rows[0]=rail('a',port(1),port(2))
        self.rows[1]=rail('c',port(5),port(6))
        server.dispatch(self.sw,self.trains,1)
        self.assertEqual(server.shuttles['26'].state,'paused')
        self.assertEqual(server.shuttles['27'].pending['mode'],'cruise')

    def test_free_cab_selection(self):
        for assigned in ([], ['99']):
            self.plan['routes'][0]['trains']=assigned
            self.assertEqual(self.build().uid,'26')
        self.req['id']='99'
        with self.assertRaisesRegex(Blocked,'Lok nicht verfügbar'):
            self.build()

    def test_departure_from_nearby_track_without_detector(self):
        self.plan.update(railIds=['b'],rails=[[0,10,30,10,60,10,100,10]],heights=[[0]*4])
        self.trains=[train(26,'b',50,0)]
        self.sync()
        with patch('shuttle.corridor_rules',wraps=corridor_rules) as rules:
            job=self.build()
            self.assertEqual(rules.call_count,2)
            self.assertEqual(rules.call_args.args[2][0][0],'b')
            self.assertEqual(job.ends[0][0],'a')
            self.plan['rails'][0]=[500,10,530,10,560,10,600,10]
            rules.reset_mock()
            self.build()
            self.assertEqual(rules.call_count,2)

    def test_recheck_reports_link_without_command(self):
        job=server.shuttles['26']=self.build()
        self.rows[0]['ends'][1]['next']='other'
        server.snapshot=time.monotonic(),self.trains,self.sw
        req=dict(self.req,action='recheck')
        code,result=server.shuttle_request(req)
        self.assertEqual(code,200)
        self.assertEqual(result['linkIssue']['forward'],'other')
        self.assertEqual(result['linkIssue']['target'],'b')
        self.assertIsNone(job.linkIssue)
        self.rows[0]['ends'][1]['next']='b'
        self.assertIsNone(server.shuttle_request(req)[1]['linkIssue'])
        self.assertIsNone(server.command)

    def test_switch_path_to_command_state(self):
        from shuttle import switches
        for expected in ((0,1),(0,1,2),(0,3,1,2)):
            group='junction_0_587'
            paths=[f'junction_{i}_587' for i in range(len(expected))]
            rails={k:dict(id=k,group=group) for k in reversed(paths)}
            choices=switches(rails,dict(counts={group:len(paths)}))
            self.assertEqual([choices[k] for k in paths],[(group,i) for i in expected])

    def test_derailed_vehicle_blocks_only_affected_approach(self):
        self.rows.append(rail('remote',port(81),port(82)))
        wreck=dict(id='16',x=2500,z=2900,radius=18,paths=['remote'])
        self.net.update(rigidized=1,wrecks=[[wreck]])
        job=self.build()
        self.assertEqual(job.step(self.sw,self.trains,1)['mode'],'cruise')
        wreck['paths']=['b']
        self.assertEqual(job.step(self.sw,self.trains,2)['mode'],'stop')
        self.assertIn('F16',job.conflict)
        self.net.update(rigidized=0,wrecks=[])
        self.assertEqual(job.step(self.sw,self.trains,3)['mode'],'cruise')

    def test_missing_wreck_locations_fail_closed(self):
        self.net['rigidized']=1
        for sets in (None,[],[[]],[[dict(id='16',paths=[])]],
                     [[dict(id='16',x=0,z=0,radius=18,paths=['missing'])]]):
            self.net['wrecks']=sets
            with self.assertRaisesRegex(Blocked,'Nicht alle'):
                self.build()
        self.net.update(rigidized=0,wrecks=[],unloaded=1)
        with self.assertRaisesRegex(Blocked,'Nicht alle'):
            self.build()

    def test_intermediate_stop_in_both_directions(self):
        self.devices.append(dict(self.devices[0],id='b',path='b',x=50))
        self.plan['routes'][0]['stops']=[dict(name=name,x=x,z=0) for name,x in
            [('Dortmund',0),('Bochum',50),('Essen',100),('Bochum',50)]]
        self.req['stops']=[[k,k] for k in 'abcb']
        self.cab['brake']=100
        job=self.build()
        for i,(dest,key,gear) in enumerate([(1,'b',2),(2,'c',2),(3,'b',0),(0,'a',0)]):
            self.assertEqual((job.dest,job.gear),(dest,gear))
            self.cab['gear']=gear
            self.trains[0]=train(26,key,50,0)
            self.sync()
            self.assertIsNone(job.step(self.sw,self.trains,20*i))
            self.assertEqual(job.state,'dwell')
            self.assertIsNone(job.step(self.sw,self.trains,20*i+9))
            cmd=job.step(self.sw,self.trains,20*i+10)
            self.assertEqual(cmd['mode'],'gear' if key!='b' else 'cruise')
        self.assertEqual(job.dest,1)
        self.assertEqual(job.info()['origin'],'Dortmund')
        self.req['dest']=3
        self.assertEqual(self.build().info()['origin'],'Essen')
        self.req['stops'].pop()
        with self.assertRaisesRegex(Blocked,'jeden Halt'):
            self.build()

    def test_paused_restart(self):
        import json, tempfile, restart
        from pathlib import Path
        self.devices.append(dict(self.devices[0],id='b',path='b',x=50))
        self.plan['routes'][0]['stops']=[dict(name=k,x=x,z=0) for k,x in
            [('Dortmund',0),('Bochum',50),('Essen',100),('Bochum',50)]]
        self.req.update(stops=[[k,k] for k in 'abcb'],dest=3)
        self.trains[0]=train(26,'c',50,0)
        self.sync()
        job=server.shuttles['26']=self.build()
        server.snapshot=time.monotonic(),self.trains,self.sw
        self.assertEqual(server.shuttle_request(dict(self.req,action='pauseAll'))[0],202)
        with self.assertRaises(Blocked):
            restart.stopped(self.sw,[job.info()])
        self.cab['brake']=100
        self.sw['receipts'][job.pending['nonce']]='ok'
        server.dispatch(self.sw,self.trains,1)
        data=dict(worldId=1,jobs=[job.info()])
        server.shuttles.clear()
        with tempfile.TemporaryDirectory() as folder, patch('gleisplan.current',return_value=self.plan):
            path=Path(folder)/'jobs.json'
            path.write_text(json.dumps(data))
            server.restore_paused(path)
            self.assertFalse(path.exists())
        restored=server.shuttles['26']
        self.assertEqual((restored.state,restored.dest,restored.dwell),('paused',3,10))
        server.dispatch(self.sw,self.trains,2)
        self.assertIsNone(restored.pending)
        self.assertFalse(server.heartbeats)
        self.assertEqual(server.shuttle_request(dict(self.req,action='resume'))[0],202)
        self.assertEqual(restored.state,'run')
        for field in ('dest','cars','legStart','stopPaths','claims'):
            data['jobs'][0].pop(field)
        self.assertEqual(restart.rebuild(data,self.sw,self.trains,self.plan)['26'].dest,3)
        for field,value in [('speed',1),('brake',0),('session','manual'),('power',1)]:
            with patch.dict(self.cab,{field:value}), self.assertRaises(Blocked):
                restart.stopped(self.sw,data['jobs'])
        with self.assertRaises(Blocked):
            restart.rebuild(dict(data,worldId=2),self.sw,self.trains,self.plan)
        data['jobs'][0]['path']=['other']
        with self.assertRaises((Blocked,StopIteration)):
            restart.rebuild(data,self.sw,self.trains,self.plan)

    def test_roundtrip(self):
        job=self.build()
        self.assertEqual(job.step(self.sw,self.trains,0)['mode'],'cruise')
        self.trains[0]=train(26,'c',49,0)
        self.sync()
        self.assertEqual(job.step(self.sw,self.trains,5)['mode'],'stop')
        self.cab['brake']=100
        self.assertIsNone(job.step(self.sw,self.trains,6))
        self.assertEqual(job.state,'dwell')
        self.assertIsNone(job.step(self.sw,self.trains,15))
        self.assertEqual(job.step(self.sw,self.trains,16)['value'],0)
        self.cab['gear']=0
        self.assertEqual(job.step(self.sw,self.trains,17)['mode'],'cruise')
        self.assertEqual(job.dest,0)

    def test_follower_guard_does_not_stop_leader(self):
        job=self.build()
        self.trains[0]=train(26,'b',50,20)
        for i,(path,distance,speed) in enumerate([('a',30,60),('b',15,0),('b',15,40)]):
            self.trains[1:]=[train(27,path,distance,speed)]
            self.sync()
            self.assertEqual(job.step(self.sw,self.trains,i)['mode'],'cruise')
            self.assertIsNone(job.boundary)
        # A locomotive behind us can have a wagon ahead of us.
        self.trains[1]['vehicles'].extend(train(28,'b',80,40)['vehicles'])
        self.sync()
        self.assertEqual(job.step(self.sw,self.trains,4)['mode'],'stop')

    def test_rear_turnout_stays_locked_without_braking(self):
        self.trains[0]['vehicles'].extend(train(31,'a',40,0)['vehicles'])
        self.trains[0]['expectedCars']=2
        self.sync()
        job=self.build()
        self.rows[1]['group']='W33'
        job.turnouts['W33']=self.sw['states']['W33']=0
        self.trains.append(train(23,'b',70,0))
        for i,(path,distance) in enumerate([('b',95),('c',15)]):
            loco=train(26,'c',5+20*i,10)['vehicles'][0]
            wagon=train(31,path,distance,10)['vehicles'][0]
            self.trains[0]['vehicles']=[loco,wagon]
            self.sync()
            self.assertEqual(job.step(self.sw,self.trains,i)['mode'],'cruise')
            self.assertEqual('W33' in job.reserved,i==0)

    def test_follower_on_return_leg(self):
        self.trains=[train(26,'c',50,0)]
        self.req['dest']=0
        self.cab['gear']=0
        self.sync()
        job=self.build()
        self.trains=[train(26,'b',50,-20),train(27,'b',85,-30)]
        self.sync()
        self.assertEqual(job.step(self.sw,self.trains,0)['mode'],'cruise')
        self.assertIsNone(job.boundary)
        self.trains[1]=train(27,'b',15,0)
        self.sync()
        self.assertEqual(job.step(self.sw,self.trains,1)['mode'],'stop')

    def test_conflict(self):
        self.trains.append(train(27,'b',10,0))
        self.sync()
        job=self.build()
        self.assertEqual(job.step(self.sw,self.trains,0)['mode'],'stop')
        self.cab['brake']=100
        self.assertIsNone(job.step(self.sw,self.trains,1))
        self.trains.pop()
        self.sync()
        self.assertEqual(job.step(self.sw,self.trains,2)['mode'],'cruise')

    def test_follow_to_boundary_wait_and_resume(self):
        self.devices.append(dict(path='b',fraction=.5,t=.5,id='mid',section=True,x=100,z=0))
        self.trains.append(train(27,'b',85,36))
        self.sync()
        job=self.build()
        step=lambda now:job.step(self.sw,self.trains,now)
        first=step(0)
        self.assertEqual(first['mode'],'cruise')
        self.assertEqual(job.boundary,95)
        self.assertLess(first['value'],self.req['speed'])
        # Both trains on rail b, but separated by the section detector.
        self.trains[0]=train(26,'b',20,8)
        self.sync()
        self.cab['speed']=8
        self.assertLess(step(1)['value'],first['value'])
        self.assertEqual(job.boundary,25)
        self.trains[0]=train(26,'b',40,0)
        self.sync()
        self.cab.update(speed=0,passengerCars=2)
        self.assertEqual(step(2)['mode'],'stop')
        self.cab['brake']=100
        self.assertIsNone(step(3))
        self.assertEqual(job.state,'run')
        self.assertEqual(job.dest,1)
        self.trains.pop()
        self.sync()
        self.assertEqual(step(4)['mode'],'cruise')
        self.assertIsNone(job.boundary)

    def test_reverse_uses_nearest_cut_and_leading_wagon(self):
        self.devices.extend(dict(path='b',fraction=f,t=f,id=str(f),section=True,x=100,z=0)
                            for f in (.3,.7))
        self.req['dest']=0
        self.cab['gear']=0
        own=train(26,'c',50,0)
        own['vehicles']+=train(31,'c',40,0)['vehicles']
        own['expectedCars']=2
        self.trains[:]=[own,train(27,'b',60,-12)]
        self.sync()
        job=self.build()
        self.assertAlmostEqual(job.boundary,65)
        self.assertEqual(job.step(self.sw,self.trains,0)['mode'],'cruise')
        self.trains.pop()
        self.sync()
        self.assertEqual(job.step(self.sw,self.trains,1)['mode'],'cruise')
        self.assertIsNone(job.boundary)

    def test_start_rechecks_new_telemetry_after_unlocked_planning(self):
        server.snapshot=time.monotonic(),self.trains,self.sw
        def plan(*args):
            self.assertFalse(server.lock.locked())
            job=Shuttle(*args)
            moved=dict(self.sw,cabs=[dict(self.cab,speed=10)])
            server.snapshot=time.monotonic(),self.trains,moved
            return job
        with patch('gleisplan.current',return_value=self.plan), patch('shuttle.Shuttle',side_effect=plan):
            code,message=server.shuttle_request(dict(self.req,action='start'))
        self.assertEqual(code,409)
        self.assertIn('Lokzustand',message)
        self.assertFalse(server.shuttles)

    def test_two_independent_services_and_emergency_stop(self):
        import json
        self.rows.extend([rail('d',port(11),port(12,13,'e')),
                          rail('e',port(13,12,'d'),port(14,15,'f')),
                          rail('f',port(15,14,'e'),port(16))])
        self.devices.extend([dict(d,id=k,path=k) for d,k in zip(self.devices,'df')])
        self.plan['routes'].append(dict(self.plan['routes'][0],id=3))
        self.trains.append(train(27,'d',50,0))
        self.sw['cabs'].append(dict(self.cab,id='27'))
        self.sync()
        server.snapshot=time.monotonic(),self.trains,self.sw
        first=dict(self.req,action='start')
        second=dict(first,id='27',route=3,stops=[['d','d'],['f','f']])
        with patch('gleisplan.current',return_value=self.plan):
            for req in (first,second):
                self.assertEqual(server.shuttle_request(req)[0],200)
            self.assertEqual(server.shuttle_request(first)[0],409)
        with patch('server._winapi.WriteFile') as write:
            server.reply(0,self.sw)
            batch=json.loads(write.call_args.args[1])['batch']
        self.assertEqual({c['id'] for c in batch},{'26','27'})
        for cab,cmd in zip(self.sw['cabs'],batch):
            self.assertEqual(cmd['mode'],'cruise')
            self.sw['receipts'][cmd['nonce']]='ok'
            cab.update(session=cmd['nonce'],mode='cruise',value=cmd['value'])
        server.dispatch(self.sw,self.trains,2)
        self.assertEqual(len(server.heartbeats),2)
        server.shuttle_request(dict(first,action='pause'))
        self.assertEqual(server.shuttles['27'].state,'run')
        server.shuttle_request(dict(worldId=1,action='stopAll'))
        self.assertFalse(server.heartbeats)
        for job in server.shuttles.values():
            self.assertEqual(job.state,'paused')
            self.assertEqual(job.pending['mode'],'stop')

    def test_departure_priority_only_before_protected_approach(self):
        from copy import deepcopy
        self.rows.append(rail('d',port(11),port(12)))
        self.trains.append(train(27,'d',50,0))
        cab=dict(self.cab,id='27',brake=100)
        self.sw['cabs'].append(cab)
        self.sync()
        a=self.build()
        b=deepcopy(a)
        b.uid='27'
        b.cars=[27]
        b.state='paused'
        b.path=[('d',1,0),('b',0,100),('a',0,200)]
        b.index={k:(side,start) for k,side,start in b.path}
        b.claims={'d','b','a'}
        b.reserved={'b'}
        for field,value in [('speed',1),('power',1),('brake',0),('session','active')]:
            cab[field]=value
            a.step(self.sw,self.trains,1,[b])
            self.assertIn('F27',a.conflict)
            self.assertEqual(b.reserved,{'b'})
            cab[field]=100 if field=='brake' else None if field=='session' else 0
        b.pending={'mode':'cruise'}
        a.step(self.sw,self.trains,2,[b])
        self.assertIn('F27',a.conflict)
        b.pending=None
        self.trains[1]=train(27,'d',95,0)
        self.sync()
        a.step(self.sw,self.trains,3,[b])
        self.assertIn('F27',a.conflict)
        self.trains[1]=train(27,'d',50,0)
        self.sync()
        self.assertEqual(a.step(self.sw,self.trains,4,[b])['mode'],'cruise')
        self.assertEqual(b.claims,{'d'})
        self.assertFalse(b.reserved)

    def test_fixed_crossing(self):
        self.rows[1]['group']='b'
        self.rows.extend([rail('d',port(11),port(12,13,'e')),
                          rail('e',port(13,12,'d'),port(14,15,'f'),'b'),
                          rail('f',port(15,14,'e'),port(16))])
        self.plan['points']=[dict(id='b',kind=93,paths=2,label='W81')]
        self.sw['states']['b']=0
        self.devices.extend([dict(d,id=k,path=k) for d,k in zip(self.devices,'df')])
        self.trains.append(train(27,'d',50,0))
        self.sw['cabs'].append(dict(self.cab,id='27'))
        self.sync()
        a=self.build()
        self.req.update(id='27',stops=[['d','d'],['f','f']])
        b=self.build()
        for job in (a,b):
            self.assertEqual(job.crossings,{'b'})
            self.assertFalse(job.turnouts)
            self.assertIn('b',job.reserved)
        with self.assertRaises(Blocked):
            route(a.rails,a.choices,('a',50),('f',50))
        self.assertEqual(a.step(self.sw,self.trains,1)['mode'],'cruise')
        self.assertEqual(b.step(self.sw,self.trains,1,[a])['mode'],'stop')
        self.assertIn('F26',b.conflict)
        self.trains[0]=train(26,'b',50,0)
        self.sync()
        b.step(self.sw,self.trains,2)
        self.assertIsNotNone(b.boundary)
        self.trains[0]=train(26,'c',50,0)
        self.sync()
        a.step(self.sw,self.trains,3)
        self.assertEqual(b.step(self.sw,self.trains,4,[a])['mode'],'cruise')
        self.rows[4]=dict(self.rows[4],disabled=True)
        with self.assertRaisesRegex(Blocked,'Kreuzung'):
            b.step(self.sw,self.trains,5)
        with self.assertRaises(Blocked):
            self.build()
        self.rows[4]['disabled']=False
        self.plan['points'][0]['kind']=999
        with self.assertRaises(Blocked):
            self.build()

    def test_shared_track_waits_for_release(self):
        from copy import deepcopy
        a=self.build()
        b=deepcopy(a)
        b.uid='27'
        b.claims={'b'}
        self.assertEqual(a.step(self.sw,self.trains,1,[b])['mode'],'stop')
        self.assertIn('F27',a.conflict)
        b.claims.clear()
        self.assertEqual(a.step(self.sw,self.trains,2,[b])['mode'],'cruise')

    def test_commands(self):
        server.snapshot=time.monotonic(),self.trains,self.sw
        with patch('gleisplan.current',return_value=self.plan):
            self.assertEqual(server.shuttle_request(dict(self.req,action='preview'))[0],200)
            self.assertFalse(server.shuttles)
            self.assertEqual(server.shuttle_request(dict(self.req,action='start'))[0],200)
        server.dispatch(self.sw,self.trains,1)
        nonce=server.shuttles['26'].pending['nonce']
        speed=server.shuttles['26'].pending['value']
        self.sw['receipts'][nonce]='ok'
        self.cab.update(session=nonce,mode='cruise',value=speed)
        server.dispatch(self.sw,self.trains,2)
        self.assertIn(nonce,server.heartbeats)
        self.assertIsNone(server.shuttles['26'].pending)
        for action in ('pause','resume','stop','end'):
            self.assertEqual(server.shuttle_request(dict(self.req,action=action))[0],202)
            if action=='resume':
                self.assertEqual(server.shuttles['26'].state,'run')
                continue
            self.assertEqual(server.shuttles['26'].pending['mode'],'stop')
            self.sw['receipts'][server.shuttles['26'].pending['nonce']]='ok'
            self.cab.update(session=None,mode=None,brake=100)
            server.dispatch(self.sw,self.trains,3)
        self.assertNotIn('26',server.shuttles)

    def test_speed(self):
        self.assertEqual(brake_speed(1,60),0)
        self.assertLess(brake_speed(30,60),20)
        self.assertEqual(brake_speed(1200,60),60)

    def test_diverging_approach_and_wide_parallel(self):
        plan=dict(rails=[[0,0,0,10,0,20,0,30],[10,0,11,10,12,20,13,30]],
                  heights=[[0]*4]*2,railIds=['a','b'])
        self.assertEqual(right_hand_tracks(plan),{})
        plan['rails'][1]=[10,0,10,10,10,20,10,30]
        self.assertEqual(right_hand_tracks(plan),{'a':0,'b':1})

    def test_shared_middle_with_directional_detour(self):
        rails={row['id']:row for row in self.rows}
        rails['d']=rail('d',port(3,2,'a'),port(4,5,'c'))
        rails['d']['length']=110
        ends=(('a',50),('c',50))
        rules=corridor_rules(rails,{},ends,{'b':-1,'d':1})
        self.assertEqual(route(rails,{},*ends,rules)[0][1][0],'d')
        self.assertEqual(route(rails,{},*reversed(ends),rules)[0][1][0],'b')

    def test_only_legal_link_is_bidirectional(self):
        rails={row['id']:row for row in self.rows}
        rails['d']=rail('d',port(3,2,'a'),port(7,8,'e'))
        rails['e']=rail('e',port(8,7,'d'),port(4,5,'c'))
        ends=(('a',50),('c',50))
        rules=corridor_rules(rails,{},ends,{'b':-1,'d':1,'e':0})
        self.assertNotIn('b',rules)

    def test_right_hand_traffic(self):
        lines=[[x,z,x,z+20,x,z+40,x,z+60] for x in (0,8) for z in range(0,360,60)]
        plan=dict(rails=lines,railIds=list(range(12)),heights=[[0]*4]*12,
                  points=[dict(sections=[list(range(1,7)),list(range(7,13))])])
        allowed=right_hand_tracks(plan)
        self.assertEqual(allowed,{i:int(i>=6) for i in range(12)})

    def test_short_parallel_section_between_crossovers(self):
        lines=[[x,z,x,z+15,x,z+30,x,z+45]
               for x,count in ((0,7),(8,4)) for z in range(0,count*45,45)]
        # A reversed spline in the short 180 m section must keep the same traffic flow.
        lines[8]=[8,90,8,75,8,60,8,45]
        plan=dict(rails=lines,railIds=list(range(11)),heights=[[0]*4]*11,
                  points=[dict(sections=[list(range(1,8)),[8,-9,10,11]]),
                          dict(sections=[[-11,-10,9,-8]])])
        allowed=right_hand_tracks(plan)
        self.assertEqual([allowed[i] for i in range(7,11)],[1,0,1,1])
        plan['routes']=[dict(stops=[dict(x=8,z=50)])]
        self.assertEqual(right_hand_tracks(plan)[7],1)

    def test_single_short_pair_without_switches_at_station(self):
        plan=dict(rails=[[0,0,0,2,0,4,0,6],[4,6,4,4,4,2,4,0]],
                  heights=[[0]*4,[0]*4],railIds=['a','b'],
                  routes=[dict(stops=[dict(x=0,z=3)])])
        self.assertEqual(right_hand_tracks(plan),{'a':0,'b':0})
        plan['heights'][1]=[6]*4
        self.assertEqual(right_hand_tracks(plan),{})

    def test_ambiguous_middle_rail_blocks_both_directions(self):
        plan=dict(rails=[[x,0,x,2,x,4,x,6] for x in (0,5,10)],
                  heights=[[0]*4]*3,railIds=['a','b','c'])
        rules=right_hand_tracks(plan)
        self.assertEqual(rules['b'],-1)
        rails={r['id']:r for r in self.rows}
        for start,end in [('a','c'),('c','a')]:
            with self.assertRaisesRegex(Blocked,'rechter Fahrweg'):
                route(rails,{},(start,50),(end,50),{'b':-1})

    def test_no_wrong_way_fallback(self):
        rails={r['id']:r for r in self.rows}
        for key in rails:
            with self.assertRaisesRegex(Blocked,'rechter Fahrweg'):
                route(rails,{},('a',50),('c',50),{key:0})

    def test_shared_platform_and_separate_running_lines(self):
        rails={row['id']:row for row in self.rows}
        rails['d']=rail('d',port(3,2,'a'),port(4,5,'c'))
        rails['d']['length']=110
        ends=(('a',50),('c',50))
        geometry={'a':-1,'b':1,'c':0,'d':0}
        rules=corridor_rules(rails,{},ends,geometry)
        self.assertEqual(rules,{'b':1,'d':0})
        self.assertEqual(route(rails,{},*ends,rules)[0][1][0],'b')
        self.assertEqual(route(rails,{},*reversed(ends),rules)[0][1][0],'d')
        rails['d']['disabled']=True
        with self.assertRaisesRegex(Blocked,'rechter Fahrweg'):
            corridor_rules(rails,{},ends,geometry)

    def test_centre_pushed_and_pulled(self):
        for leading in (True,False):
            loco=self.trains[0]['vehicles'][0]
            loco['length']=10
            car=train(31,'a',50,0)['vehicles'][0]
            car['length']=20
            self.trains[0].update(vehicles=[loco,car],expectedCars=2)
            self.sync()
            job=self.build()
            sign=1 if leading else -1
            for vehicle,centre in [(loco,50+sign*10),(car,50-sign*5)]:
                vehicle['axles']=[dict(path='c',distance=centre+i,reversed=False) for i in (-2,2)]
            self.sync()
            self.assertEqual(job.step(self.sw,self.trains,1)['mode'],'stop')
            self.assertAlmostEqual(job.remaining,0)
            self.trains[0]=train(26,'a',50,0)

    def test_three_coach_arrival(self):
        vehicles=self.trains[0]['vehicles']
        vehicles[0]['length']=10.45
        for uid in (80,81,82):
            coach=train(uid,'a',50,0)['vehicles'][0]
            coach['length']=24.5
            vehicles.append(coach)
        self.trains[0]['expectedCars']=4
        self.cab.update(passengerCars=3,openCars=0)
        self.sync()
        job=self.build()
        def approach(remaining,speed,brake):
            centre=50-remaining
            for v,offset in zip(vehicles,(36.75,19.275,-5.225,-29.725)):
                v['axles']=[dict(path='c',distance=centre+offset+i,reversed=False) for i in (-2,2)]
            self.trains[0]['speedKmh']=speed
            self.cab.update(speed=speed,brake=brake)
            self.sync()
            return job.step(self.sw,self.trains,1)
        self.assertLess(approach(8,6,0)['value'],brake_speed(8,30))
        self.assertEqual(approach(2.4,5,0)['mode'],'stop')
        self.assertEqual(approach(1.6,1,100)['mode'],'stop')
        self.assertEqual(approach(-5.1,.5,100)['mode'],'stop')
        self.assertEqual(job.state,'run')
        self.assertIsNone(approach(-6.36,0,100))
        self.assertIsNone(job.step(self.sw,self.trains,3))
        self.assertAlmostEqual(job.remaining,-6.36)
        self.assertEqual(job.state,'dwell')

    def test_excessive_overrun_still_pauses(self):
        for passengers,offset in [(3,8.1),(0,5.1)]:
            self.trains[0]=train(26,'a',50,0)
            self.sync()
            job=self.build()
            self.cab.update(passengerCars=passengers,brake=100)
            self.trains[0]=train(26,'c',50+offset,0)
            self.sync()
            self.assertEqual(job.step(self.sw,self.trains,1)['mode'],'stop')
            self.assertEqual(job.state,'paused')

    def test_passenger_interlock(self):
        job=self.build()
        self.cab.update(passengerCars=2,openCars=0,brake=100)
        self.trains[0]=train(26,'c',50,0)
        self.sync()
        step=lambda now:job.step(self.sw,self.trains,now)
        self.assertIsNone(step(0))
        self.assertIsNone(step(9))
        self.cab['openCars']=2
        self.assertIsNone(step(10))
        self.assertIsNone(step(50))
        self.assertEqual(job.dest,1)
        self.cab['openCars']=0
        self.assertEqual(step(51)['mode'],'gear')

    def test_reversal_across_platform_joint(self):
        self.rows[2]['ends'][1]=port(6,7,'d')
        self.rows.append(rail('d',port(7,6,'c'),port(8)))
        self.devices[1]['fraction']=.98
        self.trains[0]['vehicles']+=train(27,'a',40,0)['vehicles']
        self.trains[0]['expectedCars']=2
        self.sync()
        job=self.build()
        self.cab['brake']=100
        self.trains[0]['vehicles']=[train(26,'d',3,0)['vehicles'][0],train(27,'c',93,0)['vehicles'][0]]
        self.sync()
        with patch('shuttle.route',side_effect=AssertionError('unexpected replanning')):
            self.assertIsNone(job.step(self.sw,self.trains,1))
            self.assertEqual(job.step(self.sw,self.trains,11)['mode'],'gear')
        self.assertEqual(job.dest,0)
        self.assertAlmostEqual(job.remaining,248)
        self.assertIn('d',job.index)

    def test_invalid_departure_keeps_previous_leg(self):
        job=self.build()
        self.cab['brake']=100
        self.trains[0]=train(26,'c',50,0)
        self.sync()
        job.step(self.sw,self.trains,1)
        old=job.path
        self.rows[1]=dict(self.rows[1],length=95)
        with self.assertRaises(Blocked):
            job.step(self.sw,self.trains,12)
        self.assertEqual(job.dest,1)
        self.assertIs(job.path,old)

    def test_disconnect_brakes_no_automatic_resume(self):
        job=server.shuttles['26']=self.build()
        job.session='test'
        server.heartbeats['test']=0
        server.pause_disconnected('Telemetrie fehlt')
        self.assertEqual(job.pending['mode'],'stop')
        self.assertFalse(server.heartbeats)
        self.sw['receipts'][job.pending['nonce']]='ok'
        server.dispatch(self.sw,self.trains,10)
        self.assertEqual(job.state,'paused')
        self.assertIsNone(job.pending)

    def test_switch_occupied_brakes_and_rechecks(self):
        job=server.shuttles['26']=self.build()
        job.turnouts['W']=1
        server.enqueue(job,dict(id='W',expected=0,target=1))
        self.sw['receipts'][job.pending['nonce']]='occupied'
        server.dispatch(self.sw,self.trains,1)
        self.assertEqual(job.pending['mode'],'stop')
        self.sw['receipts'][job.pending['nonce']]='ok'
        server.dispatch(self.sw,self.trains,2)
        self.assertIsNone(job.pending)
        server.dispatch(self.sw,self.trains,3)
        self.assertEqual(job.pending['mode'],'cruise')

    def test_two_services_100_legs_with_timed_stops(self):
        self.rows.extend([rail('d',port(11),port(12,13,'e')),
                          rail('e',port(13,12,'d'),port(14,15,'f')),
                          rail('f',port(15,14,'e'),port(16))])
        self.devices.extend([dict(d,id=k,path=k) for d,k in zip(self.devices,'df')])
        self.cab.update(passengerCars=1,brake=100)
        self.sw['cabs'].append(dict(self.cab,id='27'))
        self.trains.append(train(27,'d',50,0))
        self.sync()
        a=self.build()
        self.req.update(id='27',stops=[['d','d'],['f','f']])
        b=self.build()
        for i in range(100):
            for j in (a,b):
                self.trains[int(j.uid)-26]=train(int(j.uid),j.ends[j.dest][0],50,0)
            self.sync()
            for j,other,cab in [(a,b,self.cab),(b,a,self.sw['cabs'][1])]:
                def tick(dt):
                    return j.step(self.sw,self.trains,i*30+dt,[other])
                self.assertIsNone(tick(0))
                self.assertIsNone(tick(9))
                gear=tick(10)
                self.assertEqual(gear['mode'],'gear')
                cab['gear']=gear['value']
                self.assertEqual(tick(15)['mode'],'cruise')
                self.assertEqual(j.dest,i%2)

    def test_diagnostics_record_fault_without_session(self):
        import diagnostics,json,tempfile
        from pathlib import Path
        job=self.build()
        job.halt('paused','Probe')
        self.cab['session']='sensitive'
        with tempfile.TemporaryDirectory() as folder:
            listener=diagnostics.start(folder)
            try:
                for _ in range(2):
                    diagnostics.record(job,self.sw,self.trains,[job])
            finally:
                listener.stop()
                logger=diagnostics.logging.getLogger('pendelbetrieb')
                logger.handlers.clear()
                for handler in listener.handlers:
                    handler.close()
            line=(Path(folder)/'pendelbetrieb.jsonl').read_text(encoding='utf8')
            self.assertNotIn('sensitive',line)
            event=json.loads(line)
            self.assertEqual(event['message'],'Probe')
            self.assertTrue(event['vehicles'][0]['axles'])

    def test_mutual_wait_yields_only_clear_advance_claims(self):
        from copy import deepcopy
        self.rows.append(rail('d',port(11),port(12)))
        self.trains.append(train(27,'d',50,0))
        self.sw['cabs'].append(dict(self.cab,id='27',brake=100))
        self.sync()
        a=self.build()
        b=deepcopy(a)
        b.uid='27'
        b.cars=[27]
        b.path=[('d',1,0),('b',0,100)]
        b.index={k:(side,start) for k,side,start in b.path}
        b.claims={'d','b'}
        b.waiting_for=a.uid
        a.step(self.sw,self.trains,1,[b])
        self.assertEqual(b.claims,{'d'})
        self.assertIn('b',a.claims)

    def test_no_door_commands_at_remote_stop(self):
        self.cab.update(passengerCars=2,openCars=0,brake=100)
        job=self.build()
        self.trains[0]=train(26,'c',50,0)
        self.sync()
        for now in range(10):
            self.assertIsNone(job.step(self.sw,self.trains,now))
        self.assertEqual(job.step(self.sw,self.trains,10)['mode'],'gear')

if __name__=='__main__':
    unittest.main()
