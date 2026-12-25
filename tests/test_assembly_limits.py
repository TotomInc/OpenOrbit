"""The panel's 'No crafting limits' setting (assembly_unlimited): recipes with a usage limit can be built again and again."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = tempfile.mkdtemp(prefix='oo_assembly_limits_')
os.environ.setdefault('OO_SAVE_DIR', os.path.join(TMP, 'save'))
os.environ.setdefault('OO_LOG_DIR', os.path.join(TMP, 'logs'))
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(ROOT / 'server' / 'test'))
sys.argv = ['game.py', TMP]
import test_pve_events as T  # noqa: E402  (shared layout: fake socket, Session)
import assembly as ASM  # noqa: E402
import settings as SET  # noqa: E402
from player_profile import Profile  # noqa: E402

SET.configure(path=False)


def limited(usage, **match):
    """A recipe with this usage limit whose result can be owned more than once."""
    return next(k for k, r in sorted(ASM.T.items()) if r['usage'] == usage and all(r[f] == v for f, v in match.items())
                and all(l.startswith(('ammunition_', 'resource_', 'booster_')) for l in r['result']))


class CraftingLimits(unittest.TestCase):
    def setUp(self):
        self.p = Profile(0, os.path.join(tempfile.mkdtemp(prefix='oo_assembly_limits_p_'), 'p.json'))
        self.p.d['pilot'].update(credits=10 ** 9, uridium=10 ** 8)
        self.o = T.Session(self.p)
        self.addCleanup(self.o.stop)
        self.addCleanup(lambda: SET._state.update(d={}))
        self.a = ASM.Assembly(self.p, lambda *a: None)
        self.a.m = self.o.s.shop
        self.a.visible = lambda: list(ASM.T)           # event recipes too, whatever the calendar says

    def unlimited(self, on=True):
        SET._state['d'] = {'assembly_unlimited': on}

    def make(self, key):
        """Build and collect once -> whether the production started."""
        for loot, n in ASM.T[key]['parts'].items():
            if not loot.startswith('currency_'):
                self.p.add_resource(loot, 2 * n)
        self.a.build({'recipeLootId': key})
        started = key in self.a.st['production']
        self.a.collect({'recipeLootId': key}, now=time.time() + 10 ** 7)
        return started

    def test_once_per_period(self):
        key = limited('USABLE_ONCE_PER_SCHEDULE')
        self.assertEqual([self.make(key) for _ in range(2)], [True, False])
        self.assertEqual(self.a.status(key)['_'], 'AssemblyRecipeUnavailableStatusModule')
        self.unlimited()
        self.assertEqual([self.make(key) for _ in range(3)], [True] * 3)
        # the client locks Build when the count reaches the recipe's MaxUses: it is told 0
        st = self.a.status(key)
        self.assertEqual((st['_'], st['currentBuildCount']), ('AssemblyRecipeAvailableStatusModule', 0))
        self.unlimited(False)
        self.assertFalse(self.make(key), 'the limit is back when the setting is turned off')

    def test_materials_do_not_grow(self):
        key = limited('USABLE_LIMIT_PER_SCHEDULE', scale=1.1)
        first = self.a.cost(key, 1)
        self.assertTrue(self.make(key))
        self.assertNotEqual(self.a.cost(key, 1), first)
        self.unlimited()
        self.assertEqual(self.a.cost(key, 1), first)

    def test_owned_unique_items_stay_locked(self):
        key = 'recipe_blueprint-bastion'
        self.unlimited()
        self.a.m.reward('ship_g-bastion', 1)
        st = self.a.status(key)
        self.assertEqual((st['_'], st['type']), ('AssemblyRecipeUnavailableStatusModule', ASM.ALREADY_OWNS))

    def test_open_window_is_refreshed(self):
        got = []
        self.a.send = got.extend
        self.a.content()
        self.a.next_list = time.time() + 1000
        self.a.tick(time.time())
        self.assertNotIn('AssemblyRecipeContentModule', [n for n, f in got])
        self.unlimited()
        self.a.next_tick = 0
        self.a.tick(time.time())
        self.assertIn('AssemblyRecipeContentModule', [n for n, f in got])


if __name__ == '__main__':
    unittest.main()
