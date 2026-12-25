"""Pilot skill tree (in the profile "skills"; data data/skills.json <- the client's skilltree.xml and the wiki).

Client (protocol; the recording has no reply to SkillTreeListRequest, a level 1 player): SkillTreeListRequest -> SkillTreeListCommand {resetPrice,
list: [SkillTreeInfoCommand {id, curLevel}], researchPoints, resetCount, logFiles, required}; ConvertResearchPointsRequest ->
ConvertResearchPointsCommand {required, success, researchPoints, logfiles}; UpLevelSkillTreeRequest {id} -> UpLevelSkillTreeCommand
{id, researchPoints, stack, success, curLevel}; ResetSkillTreeRequest -> ResetSkillTreeCommand.
Rules: log disks are converted to pilot points (wiki: 1st point 30, 2nd 33 … log disks); each level costs 1 point + credits + Seprom (tier 1:
credits only; Seprom from cargo, any shortfall from the Skylab storage); prerequisites as in the client's tree. A reset gives the points back (credits and Seprom do not
return), its price is uridium, doubling each time (wiki: 1,000, 2,000 …). Log disks are in the Galaxy Gate generator's counter (kapilar.log_disk).
Settings (panel): skill_levels_extra adds levels on top of every skill's highest one (adaptation: each adds the bonus of the skill's first
level; credits and Seprom go on rising by the first level's cost, as in the client's table). The client knows only its own levels, so the plugin
is told about the extra ones before the skill list (client_levels). skill_cost_increase is the growth of the pilot points' log disk price: the
game's table is 30 x 1.1^n, rounded.
"""
import json, os
import ranks as RT
import settings as SET
from legacy_protocol import legacy

HERE = os.path.dirname(os.path.abspath(__file__))
Y = json.load(open(os.path.join(HERE, 'data', 'skills.json'), encoding='utf8'))
SKILLS = Y['skills']
SEPROM = 7                       # ore type
SKYLAB_SEPROM = '14'             # its id in the Skylab storage (skylab.json ores)


def mod(name, **f):
    f['_'] = name
    return f


def state(p):
    return p.d.setdefault('skills', {'level': {}, 'points': 0, 'converted': 0, 'resets': 0})


def top_level(sid):
    """The highest level the skill can reach: the client's, plus the panel's extra levels."""
    return len(SKILLS[sid]['values']) + SET.get('skill_levels_extra')


def level(p, sid):
    """The level in effect. Levels past the top (the extra levels setting was lowered) stay in the save but do not count: the client has no
    data for them."""
    return min(state(p)['level'].get(sid, 0), top_level(sid))


def value(sid, lv):
    """The skill's bonus at a level; each extra level adds the first level's bonus (tier II: tier I's first, whose values it continues)."""
    vals = SKILLS[sid]['values']
    first = SKILLS[sid[:-1] + 'a' if sid.endswith('b') else sid]['values'][0]
    return vals[min(lv, len(vals)) - 1] + max(0, lv - len(vals)) * first


def level_cost(sid, lv):
    """Price of a level (1 = the first) {credits, seprom, points}; the table rises by the first level's cost at every level, the extra levels too."""
    cost = SKILLS[sid]['cost']
    return cost[lv - 1] if lv <= len(cost) else dict(cost[0], credits=cost[0]['credits'] * lv, seprom=cost[0]['seprom'] * lv)


def client_levels():
    """The extra levels for the client plugin (SkillLevels.cs), sent before the skill list: '0|OOK|reset' puts the client's own levels back, then one
    '0|OOK|set|<skill>|<bonus>:<credits>:<seprom>:<points>,...' per skill, one entry per extra level."""
    out = [legacy('0|OOK|reset')]
    if SET.get('skill_levels_extra'):
        for sid, s in SKILLS.items():
            rows = [(value(sid, lv), level_cost(sid, lv)) for lv in range(len(s['values']) + 1, top_level(sid) + 1)]
            out.append(legacy('0|OOK|set|%s|%s' % (sid, ','.join('%d:%d:%d:%d' % (v, c['credits'], c['seprom'], c['points']) for v, c in rows))))
    return out


def maxed(p, sid):
    """Whether the skill is at its final level (the client's final-level visuals: thick laser, rocket trail, shield; world.skilled_laser, rocket_look, skill_shield; the rocket's homing starts from the first point)."""
    return level(p, sid) >= len(SKILLS[sid]['values'])


def shield_cmd(p):
    """The shield's look (AttributeSkillShieldUpdateCommand; client ShieldEffect: shieldSkillId 1 shield1_2D, 2 shield2_2D, 0 none):
    according to the official FAQ, a bubble at the final level of Shield Engineering (17), a white shield at the final level of Shield
    Mechanics (8). Sent on login, when config changes and when a skill changes (always 0 on an account without skills in the recording)."""
    sid = 2 if maxed(p, '8') else 1 if maxed(p, '17') else 0
    return ('AttributeSkillShieldUpdateCommand', {'shieldSkillId': sid, 'minSkinShieldTwinkle': 10, 'maxSkinShieldTwinkle': 100})


def mods(p):
    """The skills' bonuses (added to profile.mods): percentages are ratios, Ship Hull is absolute HP. Tier II continues tier I (skilltree
    successor; values are continuous: Ship Hull 5,000, 10,000 → 15,000, 25,000, 50,000): if II is open, only the extra levels of I count."""
    out = {}
    for sid in state(p)['level']:
        s = SKILLS.get(sid)
        lv = level(p, sid) if s else 0
        if not lv or not s['effect']:
            continue
        v = value(sid, lv)
        if sid.endswith('a') and level(p, sid[:-1] + 'b'):
            v = max(0, v - s['values'][-1])
        out[s['effect']] = out.get(s['effect'], 0) + (v if s['unit'] == 'absolute' else v / 100.0)
    return out


def requirements_met(p, sid):
    for r in SKILLS[sid]['prerequisite']:
        pts = [level(p, x) for x in r['skills']]
        if (sum(pts) if r['type'] == 'total' else min(pts)) < r['points']:
            return False
    return True


class Abilities:
    def __init__(self, profile, shop, gates, log=print):
        self.p, self.m, self.k, self.log = profile, shop, gates, log

    def logs(self):
        return self.k.d['log_disk']

    def required(self):
        """Log disks for the next pilot point; -1 at the cap. The game's cap is 50 points (its price table); the skill_points_max setting
        (fork) raises it, the points past the table cost the table's last price. skill_cost_increase changes the growth per point (10% in the
        table; 0: every point costs the first price)."""
        tbl = Y['log_disk']
        n = state(self.p)['converted']
        if n >= max(len(tbl), int(SET.get('skill_points_max') or len(tbl))):
            return -1
        n, pct = min(n, len(tbl) - 1), SET.get('skill_cost_increase')
        return tbl[n] if pct == SET.DEFAULTS['skill_cost_increase'] else min(SET.I32, int(round(tbl[0] * (1 + pct / 100) ** n)))

    def reset_price(self):
        tbl, n = Y['resets'], state(self.p)['resets']
        return tbl[n] if n < len(tbl) else tbl[-1] * 2 ** (n - len(tbl) + 1)

    def info_list(self):
        return [mod('SkillTreeInfoCommand', id=sid, curLevel=level(self.p, sid)) for sid in SKILLS]

    def list_cmd(self):
        st = state(self.p)
        return ('SkillTreeListCommand', dict(resetPrice=self.reset_price(), list=self.info_list(), researchPoints=st['points'],
                                             resetCount=st['resets'], logFiles=self.logs(), required=self.required()))

    def list_msgs(self):
        """SkillTreeListRequest (the client sends it whenever the skill tree page opens): the extra levels, then the list."""
        return client_levels() + [self.list_cmd()]

    def convert(self):
        """ConvertResearchPointsRequest: one pilot point if there are enough log disks."""
        need = self.required()
        st = state(self.p)
        ok = 0 < need <= self.logs()
        if ok:
            with self.p.lock:
                self.k.d['log_disk'] -= need
                st['points'] += 1
                st['converted'] += 1
                self.p.dirty = True
            self.log('   pilot point: %d log disks -> 1 point (points left %d)' % (need, st['points']))
        return [('ConvertResearchPointsCommand', dict(required=self.required(), success=ok, researchPoints=st['points'],
                                                      logfiles=self.logs()))]

    def skylab_seprom(self):
        """Seprom in the Skylab storage (Skylab ore 14)."""
        return int((self.p.d.get('skylab') or {}).get('storage', {}).get(SKYLAB_SEPROM, 0))

    def seprom(self):
        """Spendable Seprom: that in cargo and in the Skylab storage (official forum: the skill tree uses the Skylab one; user request
        2026-10-25: only the cargo was counted)."""
        return self.p.ore_count(SEPROM) + self.skylab_seprom()

    def up_level(self, f):
        """UpLevelSkillTreeRequest {id}: points, credits and Seprom are spent (cargo first, the rest from Skylab); prerequisites as in the client's
        tree. The text of whatever is lacking (credits, Seprom, points, prerequisite); before, all of them gave "An error occurred"
        (user report 2026-10-25)."""
        sid = str(f.get('id') or '')
        st = state(self.p)
        s = SKILLS.get(sid)
        cur = level(self.p, sid) if s else 0
        cost = level_cost(sid, cur + 1) if s and cur < top_level(sid) else None
        why = ('no skill' if not s else 'top level' if cost is None else 'prerequisite' if not requirements_met(self.p, sid)
               else 'not enough points' if st['points'] < cost['points'] else 'not enough credits' if self.p.d['pilot'].get('credits', 0) < cost['credits']
               else 'not enough Seprom' if self.seprom() < cost['seprom'] else None)
        if why:
            self.log('   skill %s did not level up: %s' % (sid, why))
            stack = {'prerequisite': lambda: self.m.reason('prerequisite'), 'not enough points': lambda: self.m.reason('research_points'),
                     'not enough credits': lambda: self.m.stack('not_enough_credits'),
                     'not enough Seprom': lambda: self.m.stack('tf_message_not_enough_seprom')}.get(why, lambda: self.m.stack('eqt_error_generic'))
            return [('UpLevelSkillTreeCommand', dict(id=sid, researchPoints=st['points'], stack=stack(), success=False, curLevel=cur))]
        with self.p.lock:
            st['points'] -= cost['points']
            self.p.d['pilot']['credits'] -= cost['credits']
            st['level'][sid] = cur + 1
            self.p.dirty = True
        RT.money(self.p, 'credits', -cost['credits'], 'buy_SPECIAL')
        msgs = []
        cargo = min(cost['seprom'], self.p.ore_count(SEPROM))
        if cargo:
            totals = self.p.remove_ores({SEPROM: cargo})
            msgs += [('AttributeOreCountUpdateCommand', {'oreCountList': totals}), self.m.ore_pack([SEPROM])]
        if cost['seprom'] > cargo:
            with self.p.lock:
                storage = self.p.d['skylab']['storage']
                storage[SKYLAB_SEPROM] = storage.get(SKYLAB_SEPROM, 0) - (cost['seprom'] - cargo)
                self.p.dirty = True
            self.log('   skill: %d Seprom from the Skylab storage' % (cost['seprom'] - cargo))
        self.log('   skill %s (%s) level %d (-%d credits, -%d Seprom)' % (sid, s['name'], cur + 1, cost['credits'], cost['seprom']))
        return ([('UpLevelSkillTreeCommand', dict(id=sid, researchPoints=st['points'], stack=None, success=True, curLevel=cur + 1))]
                + self.m.money_msgs() + msgs + self.m.apply_stats() + ([shield_cmd(self.p)] if sid in ('8', '17') else []))

    def reset(self):
        """ResetSkillTreeRequest: all levels are reset, the spent points come back; the price is uridium, doubling each time."""
        st = state(self.p)
        price = self.reset_price()
        spent = sum(level_cost(s, k)['points'] for s, lv in st['level'].items() if s in SKILLS for k in range(1, lv + 1))
        ok = spent > 0 and self.p.d['pilot'].get('uridium', 0) >= price
        if ok:
            with self.p.lock:
                self.p.d['pilot']['uridium'] -= price
                st['level'] = {}
                st['points'] += spent
                st['resets'] += 1
                self.p.dirty = True
            RT.money(self.p, 'uridium', -price, 'buy_SPECIAL')
            self.log('   skills reset: %d points back, -%d U' % (spent, price))
        msgs = [('ResetSkillTreeCommand', dict(resetPrice=self.reset_price(), stack=None if ok else self.m.stack('eqt_error_generic'),
                                               list=self.info_list(), logFiles=self.logs(), researchPoints=st['points'],
                                               resetCount=st['resets'], success=ok))]
        return msgs + (self.m.money_msgs() + self.m.apply_stats() + [shield_cmd(self.p)] if ok else [])
