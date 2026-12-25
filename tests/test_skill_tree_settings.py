"""The panel's skill tree settings: extra skill levels (skill_levels_extra) and the growth of the pilot points' price (skill_cost_increase)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = tempfile.mkdtemp(prefix='oo_skill_tree_settings_')
os.environ.setdefault('OO_SAVE_DIR', os.path.join(TMP, 'save'))
os.environ.setdefault('OO_LOG_DIR', os.path.join(TMP, 'logs'))
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(ROOT / 'server' / 'test'))
sys.argv = ['game.py', TMP]
import test_pve_events as T  # noqa: E402  (shared layout: fake socket, Session)
import settings as SET  # noqa: E402
import skill_tree as SKL  # noqa: E402
from player_profile import Profile  # noqa: E402

SET.configure(path=False)


class SkillTreeSettings(unittest.TestCase):
    def setUp(self):
        self.p = Profile(0, os.path.join(tempfile.mkdtemp(prefix='oo_skill_tree_p_'), 'p.json'))
        self.p.d['pilot'].update(credits=10 ** 9, uridium=10 ** 6)
        self.p.d.setdefault('skylab', {}).setdefault('storage', {})[SKL.SKYLAB_SEPROM] = 10 ** 6
        self.o = T.Session(self.p)
        self.addCleanup(self.o.stop)
        self.addCleanup(lambda: SET._state.update(d={}))
        self.skill = self.o.s.skill
        self.st = SKL.state(self.p)

    def option(self, **values):
        SET._state['d'] = SET.clean(values)

    def level_up(self, sid):
        return next(f for n, f in self.skill.up_level({'id': sid}) if n == 'UpLevelSkillTreeCommand')

    def test_default_is_the_game(self):
        self.st['level'] = {'2': 5, '5a': 2, '5b': 3, '18a': 2}
        self.st['points'] = 1
        self.assertFalse(self.level_up('2')['success'])
        m = SKL.mods(self.p)
        self.assertEqual((m['ep'], m['mine'], m['hp_flat']), (0.12, 0.5, 10000))
        msgs = self.skill.list_msgs()
        self.assertEqual([n for n, f in msgs], ['LegacyModule', 'SkillTreeListCommand'])
        self.assertEqual(msgs[0][1]['message'], '0|OOK|reset')

    def test_extra_levels_cost_and_bonus(self):
        self.option(skill_levels_extra=3)
        self.st['level'] = {'2': 5}
        self.st['points'] = 4
        credits, base = self.p.d['pilot']['credits'], self.p.mods().get('ep', 0)
        self.assertEqual([self.level_up('2')['curLevel'] for _ in range(3)], [6, 7, 8])
        # tier 1 levels cost 10,000 more each time (skills.json): 60,000 + 70,000 + 80,000; each adds the first level's 2%
        self.assertEqual(credits - self.p.d['pilot']['credits'], 210000)
        self.assertAlmostEqual(self.p.mods()['ep'] - base, 0.06)
        self.assertFalse(self.level_up('2')['success'], 'the raised top level is a limit too')
        self.assertEqual(self.st['points'], 1)

    def test_extra_levels_cost_seprom_of_the_tier(self):
        self.option(skill_levels_extra=1)
        self.assertEqual(SKL.level_cost('9', 6), {'credits': 6000000, 'seprom': 6000, 'points': 1})

    def test_every_table_rises_by_its_first_cost(self):
        """The rule the extra levels continue is the client's own table."""
        for sid, s in SKL.SKILLS.items():
            first = s['cost'][0]
            for lv, c in enumerate(s['cost'], 1):
                self.assertEqual(c, dict(first, credits=first['credits'] * lv, seprom=first['seprom'] * lv), sid)

    def test_both_tiers_count(self):
        """Tier II replaces tier I's own levels; the extra levels of both count (Detonation: first level 7%, tier II's top 50%)."""
        self.option(skill_levels_extra=2)
        self.st['level'] = {'5a': 4}
        self.assertAlmostEqual(SKL.mods(self.p)['mine'], 0.28)
        self.st['level'] = {'5a': 4, '5b': 5}
        self.assertAlmostEqual(SKL.mods(self.p)['mine'], 0.50 + 0.14 + 0.14)

    def test_client_is_told_before_the_list(self):
        self.option(skill_levels_extra=2)
        msgs = self.skill.list_msgs()
        lines = [f['message'] for n, f in msgs[:-1]]
        self.assertEqual(msgs[-1][0], 'SkillTreeListCommand')
        self.assertEqual(lines[0], '0|OOK|reset')
        self.assertEqual(len(lines), 1 + len(SKL.SKILLS))
        self.assertIn('0|OOK|set|2|14:60000:0:1,16:70000:0:1', lines)
        self.assertIn('0|OOK|set|18b|55000:400000:400:1,60000:500000:500:1', lines)

    def test_lowering_the_setting(self):
        """Levels past the lowered top do not count and are not sent (the client has no data for them), but a reset gives their points back."""
        self.option(skill_levels_extra=5)
        self.st['level'] = {'2': 10}
        self.option(skill_levels_extra=1)
        self.assertEqual(next(x['curLevel'] for x in self.skill.list_cmd()[1]['list'] if x['id'] == '2'), 6)
        self.assertAlmostEqual(SKL.mods(self.p)['ep'], 0.14)
        self.st['points'] = 0
        self.assertTrue(self.skill.reset()[0][1]['success'])
        self.assertEqual(self.st['points'], 10)

    def test_pilot_point_price(self):
        def prices(n=4):
            out = []
            for k in range(n):
                self.st['converted'] = k
                out.append(self.skill.required())
            return out
        self.assertEqual(prices(50), SKL.Y['log_disk'])
        self.option(skill_cost_increase=0)
        self.assertEqual(prices(50), [30] * 50)
        self.option(skill_cost_increase=50)
        self.assertEqual(prices(), [30, 45, 68, 101])
        # the game's table is the 10% growth, rounded: the setting continues the same rule
        self.assertEqual([round(30 * 1.1 ** n) for n in range(50)], SKL.Y['log_disk'])
        self.option(skill_cost_increase=100, skill_points_max=60)
        self.st['converted'] = 55
        self.assertEqual(self.skill.required(), SET.I32)        # a 32-bit field

    def test_converting_pays_the_changed_price(self):
        self.option(skill_cost_increase=0)
        self.skill.k.d['log_disk'] = 60
        for _ in range(2):
            self.assertTrue(self.skill.convert()[0][1]['success'])
        self.assertEqual((self.skill.k.d['log_disk'], self.st['points']), (0, 2))


if __name__ == '__main__':
    unittest.main()
