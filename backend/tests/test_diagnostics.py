import _backend
import diagnostics as log
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


class SwitchLog(unittest.TestCase):
    def test_manual_automatic_and_observed(self):
        with tempfile.TemporaryDirectory() as folder, patch('gleisplan.current',return_value={
                'worldId':1,'points':[dict(id='track',label='W64')]}):
            listener=log.start(folder)
            try:
                def packet(value,world=1,**extra):
                    return dict(worldId=world,states={'track':value},counts={'track':2},**extra)
                log.observe_switches(packet(0),None,[])
                cmd=dict(worldId=1,id='track',expected=0,target=1,nonce='secret',expires=0)
                log.switch_event(cmd,'Manuell · Gleisplan','Angefordert')
                log.observe_switches(packet(1,result=dict(nonce='secret',status='ok')),cmd,[])
                job=SimpleNamespace(uid='75',pending=dict(cmd,expected=1,target=0),labels={'track':'W64'})
                log.observe_switches(packet(0,receipts={'secret':'ok'}),None,[job])
                log.observe_switches(packet(1),None,[])
                log.observe_switches(packet(1,receipts={'secret':'occupied'}),None,[job])
                log.observe_switches(packet(1),job.pending,[])
                log.observe_switches(packet(0,world=2),None,[])
            finally:
                listener.stop()
                log.logging.getLogger('pendelbetrieb').handlers.clear()
                for handler in listener.handlers:
                    handler.close()
                log.observe_switches(None,None,[])
            text=(Path(folder)/'betrieb.log').read_text(encoding='utf8')
            events=[json.loads(line) for line in (Path(folder)/'pendelbetrieb.jsonl').read_text(encoding='utf8').splitlines()]
            self.assertEqual(len(events),6)
            self.assertNotIn('secret',str(events))
            self.assertEqual(text.count('Stellung bestätigt'),2)
            self.assertEqual(text.count('Im Spiel beobachtet'),1)
            self.assertIn('Automatik · F75 | W64 | 1 → 0',text)
            self.assertIn('Manuell · Gleisplan | W64 | 0 → 1',text)
            self.assertIn('occupied',text)
            self.assertIn('Timeout',log.events()[0]['line'])


if __name__=='__main__':
    unittest.main()
