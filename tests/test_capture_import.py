"""A save from a network recording of the player's own official session (server/panel/capture_import.py through saves.Saves).

The recording is made here: a rich save is turned into the messages the game server sends for it (the official server's format: the same
templates and protocol tables), packed as TCP packets, and imported again. The new save must have the same ships, slots, items and values.
"""
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('OO_SAVE_DIR', tempfile.mkdtemp(prefix='oo_capture_save_'))
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(ROOT / 'server' / 'panel'))
import capture_import as CI  # noqa: E402
import lang  # noqa: E402
import profile_tool as PA  # noqa: E402
import protocol as P  # noqa: E402
import save_editor as SE  # noqa: E402
import saves as SAV  # noqa: E402
import skill_tree as SKL  # noqa: E402
import skylab as SKY  # noqa: E402

CLIENT, SERVER = (b'\x0a\x00\x00\x02', 50123), (b'\x05\x06\x07\x08', 8080)
SECRET = 'SECRETSESSIONKEY0123456789'
OFFICIAL_ID = 187654321


class Cfg(dict):
    def update(self, d):
        super().update(d)


def packet(src, dst, seq, ack, data):
    tcp = struct.pack('>HHIIBBHHH', src[1], dst[1], seq & 0xFFFFFFFF, ack & 0xFFFFFFFF, 5 << 4, 0x18, 65535, 0, 0) + data
    ip = struct.pack('>BBHHHBBH', 0x45, 0, 20 + len(tcp), 0, 0x4000, 64, 6, 0) + src[0] + dst[0]
    return b'\0' * 12 + b'\x08\x00' + ip + tcp


def pcapng(frames):
    block = lambda t, b: struct.pack('<II', t, 12 + len(b) + -len(b) % 4) + b + b'\0' * (-len(b) % 4) + struct.pack('<I', 12 + len(b) + -len(b) % 4)
    out = block(0x0A0D0D0A, struct.pack('<IHHq', 0x1A2B3C4D, 1, 0, -1)) + block(1, struct.pack('<HHI', 1, 0, 0))
    return out + b''.join(block(6, struct.pack('<IIIII', 0, 0, 0, len(f), len(f)) + f) for f in frames)


def pcap(frames):
    return struct.pack('<IHHiIII', 0xA1B2C3D4, 2, 4, 0, 0, 1 << 18, 1) + b''.join(struct.pack('<IIII', 0, 0, len(f), len(f)) + f for f in frames)


def compressed(payloads):
    """The official server's compressed frame (DOB3, protocol.downstream) with one LZ4 block of literals only."""
    raw = b''.join(P.frame(p) for p in payloads)
    n, head = len(raw) - 15, bytearray([0xF0])
    while n >= 255:
        head.append(255)
        n -= 255
    head.append(n)
    return b'\xff\xff' + struct.pack('>III', P.MAGIC_BLOCK, len(raw), zlib.crc32(raw)) + bytes(head) + raw


def session(msgs, version=P.CLIENT_HASH, start=0xFFFFF000):
    """The packets of a game connection. The server's sequence numbers wrap around; large messages span many packets."""
    first = P.encode_message('VersionRequest', {'version': version})
    login = P.frame(P.encode_message('LoginRequest', {'userID': OFFICIAL_ID, 'sessionID': SECRET, 'version': 'x'}))
    opening = len(first).to_bytes(4, 'big') + first
    out = [packet(CLIENT, SERVER, 1000, start, opening), packet(CLIENT, SERVER, 1000 + len(opening), start, login)]
    payloads = [P.encode_message(n, f) for n, f in msgs]
    half = len(payloads) // 2
    data = b''.join(P.frame(p) for p in payloads[:half]) + P.frame(compressed(payloads[half:]))
    return out + [packet(SERVER, CLIENT, start + o, 1, data[o:o + 1400]) for o in range(0, len(data), 1400)]


def rich_save(path):
    """A save with two ships in use, drones, P.E.T. and items with levels and attributes -> (profile, shop)."""
    PA.new_(path, 'RichPilot', 2, credits=123456789, uridium=54321, level=20, honor=777)
    pr, m = SE.open_save(path)
    PA.give(path, [['ship_goliath', 1], ['ship_goliath_design_amber', 1], ['drone_iris', 3], ['pet_pet10', 1], ['equipment_weapon_laser_lf-4', 6],
                   ['equipment_generator_shield_sg3n-b02', 4], ['drone_designs_havoc', 1], ['drone_formation_f-07-di', 1], ['ammunition_laser_ucb-100', 4321],
                   ['resource_collectable_schism', 17], ['resource_ore_promerium', 12], ['equipment_petgear_g-al1', 1]], pr=pr)
    d, sid = pr.d, next(k for k, s in pr.d['ships'].items() if s['lootId'] == 'ship_goliath')
    m.activate({'shipId': sid}, in_station=True)
    ids = lambda loot: [int(i) for i, l in d['items'].items() if l == loot]
    lf4, shields = ids('equipment_weapon_laser_lf-4'), ids('equipment_generator_shield_sg3n-b02')
    for s in d['ships'].values():
        s.update(configs={'1': {}, '2': {}}, drone_config={'1': {}, '2': {}}, drone_design={}, pet_config={})
    s = d['ships'][sid]
    s['configs'] = {'1': {'laser': lf4[:3], 'generators': shields[:2]}, '2': {'laser': lf4[1:2]}}
    s['active_config'], s['design'], s['favorite'] = 2, 'ship_goliath_design_amber', True
    s['drone_config']['1'] = {str(d['drones'][0]['uid']): lf4[3:5]}
    pr.set_drone_design(d['drones'][0], 'design', ids('drone_designs_havoc')[0], 1, sid)
    d['drones'][0].update(level=4, upgrade=3)
    gear = ids('equipment_petgear_g-al1')[0]
    s['pet_config'] = {'1': {'lasers': lf4[5:6], 'gears': [gear]}}
    d['pet'].update(name='Rex', level=9, ep=12345, fuel=4000)
    d.setdefault('item_level', {})[str(gear)] = 2
    d.setdefault('upgrade_level', {})[str(lf4[0])] = 5
    mid = pr.new_item('equipment_shipupgrade_dmg-xt10')
    d.setdefault('unstable', {})[str(mid)] = {'attribute': [['damage', 0.03], ['shield', 0.01]], 'ships': ['ship_goliath'], 'right': 1}
    d['skills'] = {'level': {next(iter(SKL.SKILLS)): 1}, 'points': 3, 'converted': 4, 'resets': 1}
    d['formation'] = next(v['id'] for k, v in SE.PA._load('items.json')['formations'].items() if k == 'drone_formation_f-07-di')
    d['boosters'] = {'booster_dmg-b01': {'remaining': 3600, 'end_time': 0}}
    pr.sync_equipment()
    return pr, m


def messages(pr, m):
    """What the server sends for this save when the player logs in and opens the hangar, the skill tree and the Skylab."""
    import booster as BOOSTER
    sky = SKY.Skylab.__new__(SKY.Skylab)
    sky.p = pr
    sky.st['modules']['BASE_MODULE']['level'] = 7
    sky.st['storage']['1'] = 555.0
    init = dict(pr.ship_init(), userId=OFFICIAL_ID)
    formation = {'_': 'MenuItemStatusCommand', 'menuItemId': 'drone_formation_f-07-di', 'visible': True}
    other = {'menuItemId': 'drone_formation_f-09-mo', 'visible': True, 'toolTipItemBar': {'_': 'MessageKeyListWildcardCommand', 'commandList': [
        {'_': 'MessageKeyListWildcardModule', 'baseKey': 'ttip_item_not_owned', 'baseKeyType': {'_': 'ReplacementTypeModule', 'typeValue': 5}}]}}
    skills = SKL.Abilities(pr, m, m.gates)
    return [('ShipInitializationCommand', init), ('AttributeOreCountUpdateCommand', {'oreCountList': pr.d['ores']}),
            ('DroneFormationChangeCommand', {'uid': OFFICIAL_ID, 'selectedFormationId': pr.d['formation']}),
            ('DroneFormationChangeCommand', {'uid': 5, 'selectedFormationId': 1}),                # another player's
            ('MenuItemStatusCommand', {k: v for k, v in formation.items() if k != '_'}), ('MenuItemStatusCommand', other),
            ('MenuItemStatusCommand', {'menuItemId': 'tech_energy-leech', 'counterValue': 8, 'visible': True}),
            BOOSTER.update_cmd(pr), ('AttributeCreditsUpdateCommand', {'credits': 111, 'uridium': 222, 'jackpot': 0.0}), m.ships_cmd()] + \
        [m.equipment_cmd(sid) for sid in pr.d['ships']] + [skills.list_cmd(), sky.main_view()]


def shape(d):
    """A save's hangar without its ids: per ship the lootIds in each slot, with the item's records."""
    def it(i):
        k = str(i)
        return (d['items'][k], d.get('upgrade_level', {}).get(k, 0), d.get('item_level', {}).get(k, 1), json.dumps(d.get('unstable', {}).get(k, {}).get('attribute')))
    order = {str(x['uid']): i for i, x in enumerate(d['drones'])}
    slots = lambda cfg, key=str: {key(s): [it(i) for i in ids] for s, ids in cfg.items() if ids}
    return {s['lootId']: {
        'look': s.get('design'), 'designs': sorted(s.get('designs') or []), 'active': s['active_config'], 'favorite': bool(s['favorite']),
        'configs': {c: slots(v) for c, v in s['configs'].items()}, 'drones': {c: slots(v, order.get) for c, v in s['drone_config'].items() if any(v.values())},
        'drone_design': {c: {order[u]: {k: it(i) for k, i in x.items()} for u, x in v.items()} for c, v in s.get('drone_design', {}).items() if v},
        'pet': {c: slots(v) for c, v in s.get('pet_config', {}).items() if any(v.values())}} for s in d['ships'].values()}


class CaptureImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(lang.bind, lang._selected)
        lang.bind(lambda: 'en')
        cls.tmp = tempfile.mkdtemp(prefix='oo_capture_')
        cls.k = SAV.Saves(Cfg(backup_count=5), root=os.path.join(cls.tmp, 'slots'), trash=os.path.join(cls.tmp, 'trash'),
                          legacy=os.path.join(cls.tmp, 'profile.json'))
        cls.pr, m = rich_save(os.path.join(cls.tmp, 'rich.json'))
        cls.msgs = messages(cls.pr, m)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def load(self, data, name='session.pcapng'):
        path = os.path.join(self.tmp, name)
        Path(path).write_bytes(data)
        r = self.k.import_capture(path)
        return r, json.loads(Path(self.k.profile(r['id'])).read_text(encoding='utf8'))

    def test_the_whole_account_comes_back(self):
        # out of order, a repeated packet and unrelated traffic, as in a real recording
        f = session(self.msgs)
        f[4], f[5] = f[5], f[4]
        noise = packet((b'\x08\x08\x08\x08', 443), CLIENT, 7, 7, b'\x16\x03\x03' + b'x' * 900)
        r, d = self.load(pcapng([noise] + f[:6] + [f[3], noise] + f[6:]))
        a, p = self.pr.d, d['pilot']
        self.assertEqual(shape(d), shape(a))
        self.assertEqual((p['userName'], p['factionId'], p['level'], p['ep'], p['honourPoints']), ('RichPilot', 2, 20, a['pilot']['ep'], 777))
        self.assertEqual((p['credits'], p['uridium']), (111, 222))                 # the later money message, not the login's
        self.assertEqual(sorted(d['items'].values()), sorted(a['items'].values()))
        self.assertEqual({k: n for k, n in d['ammunition'].items() if n}, {k: n for k, n in a['ammunition'].items() if n})
        self.assertEqual(d['other_items'].get('resource_collectable_schism'), 17)
        self.assertEqual(d['ores'], a['ores'])
        self.assertEqual(d['ships'][d['active_ship']]['lootId'], 'ship_goliath')
        self.assertEqual([(x['lootId'], x['level'], x['points'], x.get('upgrade', 0)) for x in d['drones']],
                         [(x['lootId'], x['level'], x['points'], x.get('upgrade', 0)) for x in a['drones']])
        self.assertEqual([d['pet'][k] for k in ('name', 'level', 'ep', 'fuel', 'slot')], [a['pet'][k] for k in ('name', 'level', 'ep', 'fuel')] + [
            {s: self.pr_open(s) for s in ('lasers', 'generators', 'gears', 'protocols', 'heat')}])
        self.assertEqual((d['formations'], d['formation']), (['drone_formation_f-07-di'], a['formation']))
        self.assertEqual(d['technology'], {'tech_energy-leech': 8})
        self.assertEqual(d['boosters']['booster_dmg-b01']['remaining'], 3600)
        self.assertEqual((d['skills']['level'], d['skills']['points'], d['skills']['resets']), (a['skills']['level'], 3, 1))
        self.assertEqual((d['skylab']['modules']['BASE_MODULE']['level'], d['skylab']['storage']['1']), (7, 555.0))
        self.assertEqual((r['notes'], r['ships']), ([], 2))
        self.assertTrue(self.k.editor_open(r['id'])['ships'])                         # the character editor opens it

    def pr_open(self, slot):
        import pet as PETM
        return PETM.Pet(self.pr).open_slots(slot)

    def test_no_session_key_or_account_id_in_the_save(self):
        r, d = self.load(pcap(session(self.msgs)), 'old_format.pcap')
        text = ''.join(p.read_text(encoding='utf8') for p in Path(self.k.dir(r['id'])).rglob('*.json'))
        self.assertNotIn(SECRET, text)
        self.assertNotIn(str(OFFICIAL_ID), text)

    def test_the_official_recording_in_the_repository(self):
        """The shared templates are a recording of the official server: a level 1 Liberator with its starting equipment."""
        login, replies = PA._load('login.json'), PA._load('responses.json')
        msgs = [('ShipInitializationCommand', login['seed']['ShipInitializationCommand'])]
        msgs += [(m['_m'], m) for m in login['ready'] if m['_m'] == 'MenuInitializationCommand']
        for q in ('HangarListRequest', 'HangarShipEquipmentRequest', 'SkylabActionRequest'):
            msgs += [(m['_m'], m) for m in replies[q][0]['response']]
        r, d = self.load(pcapng(session(msgs)))
        s = d['ships'][d['active_ship']]
        self.assertEqual((s['lootId'], len(d['ships']), len(d['drones'])), ('ship_liberator', 1, 0))
        for c in ('1', '2'):
            self.assertEqual({k: [d['items'][str(i)] for i in v] for k, v in s['configs'][c].items() if v}, {
                'laser': ['equipment_weapon_laser_lf-1'], 'generators': ['equipment_generator_speed_g3n-7900'] * 2,
                'extra': ['equipment_extra_cpu_jp-01', 'equipment_extra_repbot_rep-2']})
        self.assertNotIn('pet', d)
        self.assertEqual(d['formations'], [])
        self.assertEqual(d['skylab']['storage']['1'], 237.0)

    def test_what_is_missing_is_reported(self):
        few = [x for x in self.msgs if x[0] not in ('SkillTreeListCommand', 'SkylabMainViewCommand', 'HangarShipEquipmentCommand')]
        r, d = self.load(pcapng(session(few)))
        self.assertEqual(len(r['notes']), 3)
        self.assertFalse(any(ids for s in d['ships'].values() for c in s['configs'].values() for ids in c.values()))
        frames = session(self.msgs + [self.msgs[0]] * 40)
        r, d = self.load(pcapng(frames[:-2] + frames[-1:]))              # a lost packet at the end: what came before is used
        self.assertIn('gaps', ' '.join(r['notes']))

    def test_refusals_leave_no_save_behind(self):
        before = os.listdir(self.k.root)
        for data, text in ((b'not a recording', 'not a network recording'), (pcapng([]), 'No login'),
                           (pcapng(session(self.msgs, version='0' * 32)), 'another client version'),
                           (pcapng(session(self.msgs[:1] * 2)), 'hangar is missing')):
            with self.assertRaisesRegex(SAV.SaveError, text):
                self.load(data)
        self.assertEqual(os.listdir(self.k.root), before)

    def test_ports_used_again_are_two_connections(self):
        a = session([self.msgs[0]] * 2)
        b = session(self.msgs, start=5000)
        b[0] = packet(CLIENT, SERVER, 9000, 5000, b[0][54:])
        path = os.path.join(self.tmp, 'two.pcapng')
        Path(path).write_bytes(pcapng(a + b))
        self.assertEqual([c['complete'] for c in CI.connections(path)], [True, True])


if __name__ == '__main__':
    unittest.main()
