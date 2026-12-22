"""A click behind a wall (server/wall_way.py; player report: on 5-X maps the ship stops). A real World on 5-3 and a stand-in for the client:
it stops at walls (map_layout.py: PoiZoneManager.CheckCollisions) and answers a HeroMoveCommand with a MoveRequest."""
import json
import os
import sys
import tempfile
os.environ.setdefault('OO_SAVE_DIR', tempfile.mkdtemp())
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import map_layout as ML                   # noqa: E402
import paths as PTH                       # noqa: E402
import wall_way as WW                     # noqa: E402
import world as world_module              # noqa: E402
from player_profile import Profile        # noqa: E402
from pilot.system import Pilot            # noqa: E402

M53 = 93


class Base(unittest.TestCase):
    MAP = M53

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        with (ROOT / 'server/data/defaults/login.json').open(encoding='utf8') as stream:
            entry = json.load(stream)
        self.p = Profile(entry.get('seed'), path=str(self.dir / 'profile.json'))
        self.p.d['position'].update(mapId=self.MAP, x=1000, y=1000)
        self.sent = []
        self.w = world_module.World(self.p, self.sent.extend, lambda s: None, self.MAP, None)
        self.now = time.time()
        clock = patch('time.time', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.moves = []
        self.w.shared = SimpleNamespace(movement=lambda w, x, y, ms: self.moves.append((x, y)), members=[self.w])

    def place(self, x, y):
        self.w.hero = world_module.Mover(x, y)

    def request(self, x, y):
        """The client's MoveRequest, from where the ship is."""
        sx, sy = (int(v) for v in self.w.hero_pos(self.now))
        self.w.on_move(dict(positionX=sx, positionY=sy, targetX=x, targetY=y))

    def orders(self):
        return [(f['x'], f['y']) for n, f in self.sent if n == 'HeroMoveCommand']

    def texts(self):
        return [f['message'] for n, f in self.sent if n == 'LegacyModule' and WW.NO_WAY in f['message']]

    def fly(self, limit=200, each=None):
        """The client answers every order; the ship's path is checked against the walls -> where it ends."""
        done = len(self.orders()) - 1 if self.orders() else 0
        old = self.w.hero_pos(self.now)
        for _ in range(int(limit * 10)):
            orders = self.orders()
            while done < len(orders):
                self.request(*orders[done])
                done += 1
            self.now += 0.1
            self.w.wall_way.tick(self.now)
            at = self.w.hero_pos(self.now)
            self.assertTrue(WW.free(self.MAP, *old, *at), (old, at))
            old = at
            if each:
                each()
            if not self.w.wall_way.points and not self.w.wall_way.pending and self.w.hero.t1 <= self.now:
                break
        return self.w.hero_pos(self.now)


class ClickBehindWall(Base):
    def across(self):
        """The ship stopped at a wall's edge and a reachable click straight behind it."""
        for x0, y0, x1, y1 in sorted(ML.walls(self.MAP), key=lambda r: (r[0] - r[2]) * (r[3] - r[1])):
            y = (y0 + y1) // 2
            a, b = (x0, y), (x1 + 500, y)
            if min(a) > 500 and x1 + 600 < self.w.map_w and x1 - x0 > 300 and not ML.blocked(self.MAP, x0 - 100, y, 60) and not ML.blocked(self.MAP, *b, 100):
                if len(WW.way(self.MAP, self.w.map_w, self.w.map_h, *a, *b)) > 2:
                    return a, b
        self.fail('no such wall')

    def test_the_ship_flies_around_the_wall_to_the_click(self):
        a, b = self.across()
        self.place(*a)
        self.request(*b)
        first = self.orders()
        self.assertEqual(len(first), 1)
        self.assertEqual((self.w.hero.x1, self.w.hero.y1), first[0])          # the server's ship, the save and the others: the corner
        self.assertEqual((self.p.d['position']['x'], self.p.d['position']['y']), first[0])
        self.assertEqual(self.moves, first)
        self.assertEqual(self.fly(), b)
        self.assertGreater(len(self.orders()), 1)
        self.assertEqual(self.orders()[-1], b)
        self.assertEqual(len(self.orders()), len(set(self.orders())))         # one order per corner: the answers start nothing
        self.assertFalse(self.texts())

    def test_a_click_inside_a_wall_ends_at_the_nearest_reachable_place(self):
        a, _ = self.across()
        x0, y0, x1, y1 = next(r for r in ML.walls(self.MAP) if r[0] == a[0] and r[1] <= a[1] <= r[3])
        goal = ((x0 + x1) // 2, (y0 + y1) // 2)
        self.place(a[0] - 3000, a[1])
        self.request(*goal)
        x, y = self.fly()
        self.assertFalse(ML.blocked(self.MAP, x, y))
        self.assertLess(abs(x - goal[0]) + abs(y - goal[1]), (x1 - x0) + (y1 - y0) + 600)

    def test_a_new_click_ends_the_way(self):
        a, b = self.across()
        self.place(*a)
        self.request(*b)
        self.fly(limit=0.5)
        n = len(self.orders())
        x, y = (int(v) for v in self.w.hero_pos(self.now))
        self.request(x - 150, y)
        self.assertEqual((self.w.hero.x1, self.w.hero.y1), (x - 150, y))
        for _ in range(100):
            self.now += 0.1
            self.w.wall_way.tick(self.now)
        self.assertEqual(len(self.orders()), n)

    def test_death_jump_reload_and_no_speed_end_the_way(self):
        a, b = self.across()
        for name in ('hero_dead', 'jumping', 'reload_pending', 'speed'):
            with self.subTest(name):
                self.now += 10
                self.place(*a)
                self.request(*b)
                self.assertTrue(self.w.wall_way.points)
                ship = self.p.d['ship']
                speed = ship.get('speed')
                setattr(self.w, name, True) if name != 'speed' else ship.update(speed=0)
                self.w.wall_way.tick(self.now)
                self.assertFalse(self.w.wall_way.points)
                setattr(self.w, name, False) if name != 'speed' else ship.update(speed=speed)

    def test_the_client_reporting_its_stop_at_the_wall_is_no_click(self):
        a, b = self.across()
        self.place(*a)
        self.request(*b)
        self.w.on_move(dict(positionX=a[0], positionY=a[1], targetX=a[0], targetY=a[1]))
        self.assertEqual(self.fly(), b)

    def test_a_held_mouse_button_searches_now_and_then_and_the_last_click_counts(self):
        a, b = self.across()
        self.place(*a)
        real, n = WW.way, []
        with patch.object(WW, 'way', side_effect=lambda *k: n.append(1) or real(*k)):
            for i in range(20):                      # 1 s, the cursor moves
                self.w.on_move(dict(positionX=a[0], positionY=a[1], targetX=b[0] + 2000 - i * 100, targetY=b[1]))
                self.now += 0.05
            self.w.on_move(dict(positionX=a[0], positionY=a[1], targetX=b[0], targetY=b[1]))
            self.assertLessEqual(len(n), 3)
            self.assertEqual(self.fly(), b)

    def test_no_way_tells_the_player_and_stays_at_the_wall(self):
        ring = [(4000, 4000, 8000, 4300), (4000, 7700, 8000, 8000), (4000, 4000, 4300, 8000), (7700, 4000, 8000, 8000)]
        with patch.dict(ML._WALLS, {self.MAP: ring}), patch.dict('pilot.walls._GRIDS', clear=True):
            self.place(4000, 6000)
            self.request(6000, 6000)
            self.request(6000, 6000)
            self.assertFalse(self.orders())
            self.assertEqual(len(self.texts()), 1)
            self.assertLess(self.w.hero.x1, 4010)

    def test_auto_mode_keeps_its_orders_and_is_not_paused_again(self):
        a, b = self.across()
        with patch.object(PTH, 'LOGS', str(self.dir / 'logs')):
            pilot = Pilot(SimpleNamespace(profile=self.p, send=lambda *k: None), log=lambda s: None)
        pilot.attach(self.w)
        pilot.running = True
        self.place(*a)
        self.request(*b)                              # the player's click: paused once, and led around the wall
        until = pilot.pause_until
        self.assertGreater(until, self.now)
        self.now += 0.3
        self.request(*self.orders()[0])
        self.assertEqual(pilot.pause_until, until)
        self.assertTrue(self.w.wall_way.points)
        pilot.act.mode = 'hero_move'
        pilot.act.last_move = 0
        x, y = b                                      # Auto Mode takes over: the way is over, its own order is not led anywhere
        self.assertTrue(pilot.act._go(x, y, self.now))
        self.assertFalse(self.w.wall_way.points)
        n = len(self.orders())
        self.request(x, y)
        self.assertEqual((self.w.hero.x1, self.w.hero.y1), b)
        self.assertEqual(len(self.orders()), n)
        self.assertEqual(pilot.pause_until, until)

    def test_a_free_line_is_left_alone(self):
        a, _ = self.across()
        self.place(*a)
        with patch.object(WW, 'way', side_effect=AssertionError):
            self.request(a[0] - 200, a[1])            # away from the wall it stands at
        self.assertEqual((self.w.hero.x1, self.w.hero.y1), (a[0] - 200, a[1]))
        self.assertFalse(self.sent)


class MapWithoutWalls(Base):
    MAP = 1

    def test_nothing_changes(self):
        self.place(1000, 1000)
        self.request(9000, 7000)
        self.assertEqual((self.w.hero.x1, self.w.hero.y1), (9000, 7000))
        self.assertEqual(self.moves, [(9000, 7000)])
        self.assertFalse(self.sent)


if __name__ == '__main__':
    unittest.main()
