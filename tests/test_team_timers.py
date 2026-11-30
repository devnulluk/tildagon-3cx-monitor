import importlib.util,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('team_timer_controller',Path(__file__).resolve().parents[1]/'badge/controller.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
class TeamTimerTests(unittest.TestCase):
 def state(self,calls=True):
  return {'version':1,'connected':True,'age_seconds':0,'own':{'calls':[]},'team':[{'extension':'214','name':'JH','state':'busy' if calls else 'idle','calls':[{'id':'call1','state':'connected','kind':'internal','peer_extension':'237'}] if calls else []}]}
 def test_alternates_every_five_seconds_and_preserves_timer_on_refresh(self):
  c=mod.Controller();p=self.state();c.accept(p,1000);m=p['team'][0];call=m['calls'][0]
  self.assertEqual(c.team_call_label(m,call,5999),'237')
  c.accept(self.state(),6000)
  self.assertEqual(c.team_call_label(m,call,6000),'00:05')
  self.assertEqual(c.team_call_label(m,call,11000),'237')
  self.assertEqual(c.team_call_label(m,call,66000),'01:05')
 def test_reconnect_keeps_busy_tiles_but_never_extends_liveness(self):
  c=mod.Controller();c.accept(self.state(),0);c.failed()
  self.assertFalse(c.live(5000));self.assertTrue(c.held_team(5000));self.assertFalse(c.held_team(15000))
 def test_actual_call_end_clears_hold_and_timer(self):
  c=mod.Controller();c.accept(self.state(),0);c.accept(self.state(False),1000)
  self.assertFalse(c.held_team(6000));self.assertEqual(c._team_connected_since,{})
