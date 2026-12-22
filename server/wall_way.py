"""The player's own click behind a wall (map_layout.json obstacles: 5-1, 5-2, 5-3, the Black Light maps, LoW, DSE 3).

The client flies straight at the clicked point and stops at the wall's edge (PoiZoneManager.CheckCollisions, map_layout.py), so a click behind
a wall left the ship standing there (player report). When the straight line of a MoveRequest is cut by a wall, the server now leads the ship
around it, the way Auto Mode flies (pilot/walls.route): HeroMoveCommand to the next corner, the client flies there and answers with a normal
MoveRequest. The way ends at the clicked point or, when that is inside a wall or cut off, at the reachable place nearest to it.
A click with a free line, a map without walls, Auto Mode's own orders and the client's AutoTactic are left as they are.

One WallWay per World, used under the world lock: steer() from World.on_move, tick() from World.step."""
import math, time

import autopilot as AP
import map_layout as ML
from legacy_protocol import legacy
from pilot import walls as WALLS

EDGE = -2                     # walls this much smaller: a ship standing at a wall's edge can fly along it and away from it
ANSWER_SEC = 2.0              # a MoveRequest to a corner within this time answers our HeroMoveCommand, it is not a click
ANSWER_DIST = 90              # (pilot/act/base.OWN_MOVE_DIST)
HALT_SEC = 1.0                # the client may report that it stopped at the wall just as the order goes out: that is no click either
SAME_POINT = 50               # a click this close to the last one keeps the way already found
SEARCH_EVERY = 0.5            # a held mouse button sends one MoveRequest after another: at most one search in this time ...
SEARCH_SHARE = 10             # ... and in 10 times what the last one took (a search runs under the world lock: up to ~0.1 s on 5-3)
CLOSER = 100                  # the way must bring the ship at least this much nearer to the click
TELL_EVERY = 5.0
NO_WAY = 'No way found around the obstacle to this place.'     # plain text: data/flashres_keys.json has no such message


def free(map_id, ax, ay, bx, by):
    """No wall cuts the straight line."""
    return ML.clear(map_id, ax, ay, bx, by, EDGE)


def edge(map_id, ax, ay, bx, by):
    """Where the client stops a ship flying from a to b: the last free point of the line."""
    lo, hi = 0.0, 1.0
    for _ in range(16):
        f = (lo + hi) / 2
        if ML.clear(map_id, ax, ay, ax + (bx - ax) * f, ay + (by - ay) * f, EDGE + 1):      # rounded, still free to leave
            lo = f
        else:
            hi = f
    return int(round(ax + (bx - ax) * lo)), int(round(ay + (by - ay) * lo))


def _off_wall(map_id, w, h, x, y):
    """The nearest free cell of the search's grid in a straight free line from (x, y), or None when (x, y) is in one: a ship stopped by a
    wall stands right at it, where the grid is blocked, and the nearest free cell can be on the wall's other side."""
    g, nx, ny = WALLS._grid(map_id, w, h)
    cx, cy = min(nx - 1, max(0, int(x // WALLS.CELL))), min(ny - 1, max(0, int(y // WALLS.CELL)))
    if not g[cy][cx]:
        return None
    near = [WALLS._center((i, j)) for j in range(max(0, cy - 4), min(ny, cy + 5)) for i in range(max(0, cx - 4), min(nx, cx + 5)) if not g[j][i]]
    near.sort(key=lambda p: math.hypot(p[0] - x, p[1] - y))
    return next((p for p in near if free(map_id, x, y, *p)), None)


def way(map_id, w, h, ax, ay, bx, by):
    """The points to fly through from a to b (or to the reachable place nearest to b); [] when nothing nearer to b can be reached."""
    pts, start = [], (ax, ay)
    off = _off_wall(map_id, w, h, ax, ay)
    if off:
        pts, start = [off], off
    pts += WALLS.route(map_id, w, h, *start, bx, by)
    out, here = [], (ax, ay)
    for p in pts:
        p = (int(p[0]), int(p[1]))
        if not free(map_id, *here, *p):
            break                                        # never an order through a wall
        out.append(p)
        here = p
    if here != (bx, by) and free(map_id, *here, bx, by):
        out.append((bx, by))                             # a click close to a wall: the grid ends a little before it
        here = (bx, by)
    if math.hypot(here[0] - bx, here[1] - by) > max(0, math.hypot(ax - bx, ay - by) - CLOSER):
        return []
    return out


class WallWay:
    def __init__(self, world):
        self.w = world
        self.points = []              # the corners left and the goal; the ship flies to the first one
        self.goal = None              # the click the way was found for
        self.pending = None           # a click that waits for the next search
        self.orders = []              # [(x, y, time)] HeroMoveCommands the client has not answered yet
        self.ordered_at = 0.0
        self.next_search = 0.0
        self.next_tell = 0.0

    def stop(self):
        self.points, self.goal, self.pending = [], None, None

    def answered(self, f, now):
        """The HeroMoveCommand this MoveRequest answers, or None (the player's click)."""
        return next((o for o in self.orders if now - o[2] <= ANSWER_SEC
                     and math.hypot(o[0] - f['targetX'], o[1] - f['targetY']) <= ANSWER_DIST), None)

    def _idle(self):
        w = self.w
        return (w.hero_dead or w.jumping or w.reload_pending or w.p.d['ship'].get('speed', 300) <= 0
                or w.p.d.get('autopilot', {}).get('state') == AP.START)      # the client's own AutoTactic flies the ship

    def steer(self, f, now):
        """A MoveRequest -> where the ship really flies to. f['ordered']: it answers an order of Auto Mode."""
        m, x, y, sx, sy = self.w.map_id, f['targetX'], f['targetY'], f['positionX'], f['positionY']
        if not ML.walls(m):
            return x, y
        if f.get('ordered') or self._idle():
            self.stop()
            return x, y
        order = self.answered(f, now)
        if order:
            self.orders.remove(order)
            return x, y
        if self.points and now - self.ordered_at <= HALT_SEC and math.hypot(x - sx, y - sy) <= ANSWER_DIST:
            return self.points[0]
        if free(m, sx, sy, x, y) or ML.blocked(m, sx, sy, EDGE):
            self.stop()
            return x, y
        if (self.points and math.hypot(self.goal[0] - x, self.goal[1] - y) < SAME_POINT
                and free(m, sx, sy, *self.points[0])):
            return self._order(now)                      # the click turned the ship to the wall: back on its way
        if now < self.next_search:
            self.stop()
            self.pending = (x, y)
        elif self._search(sx, sy, x, y, now):
            return self.points[0]
        return edge(m, sx, sy, x, y)

    def _search(self, sx, sy, x, y, now):
        w, t = self.w, time.perf_counter()
        self.stop()
        self.points = way(w.map_id, w.map_w, w.map_h, sx, sy, x, y)
        self.next_search = now + max(SEARCH_EVERY, SEARCH_SHARE * (time.perf_counter() - t))
        if self.points:
            self.goal = (x, y)
            self._order(now)
        elif now >= self.next_tell:
            self.next_tell = now + TELL_EVERY
            w.send([legacy('0|A|STM|%s' % NO_WAY)])
        return bool(self.points)

    def _order(self, now):
        x, y = self.points[0]
        self.orders = [o for o in self.orders if now - o[2] <= ANSWER_SEC][-4:] + [(x, y, now)]
        self.ordered_at = now
        self.w.send([('HeroMoveCommand', {'x': x, 'y': y})])
        return x, y

    def tick(self, now):
        """Once the next corner is in sight (or the ship is at this one), on to it."""
        if not self.points and not self.pending:
            return
        w = self.w
        if self._idle():
            return self.stop()
        hx, hy = w.hero_pos(now)
        if self.pending:
            if now >= self.next_search:
                self._search(hx, hy, *self.pending, now)
            return
        pts = self.points
        if math.hypot(w.hero.x1 - pts[0][0], w.hero.y1 - pts[0][1]) > ANSWER_DIST:
            if now - self.ordered_at > ANSWER_SEC:       # the ship was sent elsewhere, or the client did not follow
                self.stop()
            return
        there = w.hero.t1 <= now
        if len(pts) == 1:
            if there:
                self.stop()
            return
        first = pts[0]
        while len(pts) > 1 and WALLS.clear(w.map_id, hx, hy, *pts[1]):
            pts.pop(0)
        if pts[0] == first and there:
            pts.pop(0)
        if pts[0] != first:
            self._order(now)
