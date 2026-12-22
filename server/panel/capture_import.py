"""Builds a save from a network recording of the player's own session on the official server (the panel runs it in a separate process).

  python -I capture_import.py <recording.pcap|.pcapng> <new profile.json>

The player records their own game with Wireshark/tcpdump while playing with the official client as usual, then imports the file. Nothing here
connects anywhere, and no account name, password or session key is read: of what the client sent, only the VersionRequest is decoded (it
marks a game connection and carries the protocol version). The login with the session key comes after it in the file and is never decoded.

Steps: pcap/pcapng -> TCP segments of the game server's side (connections()) -> frames and messages with the server's own protocol tables
(protocol.py) -> the last known state (State) -> a new profile (build()). The hangar list has every item, ship, drone and the P.E.T.; which
item sits in which slot comes per ship, when its equipment is opened in the hangar. Items get new ids: no id of the official account
(user, ship, item) is written to the save.
Output: on the last line JSON {'ok': true, ...} or {'ok': false, 'error': ..., 'template': ..., 'arg': [...]} (like profile_tool.py).
"""
import json, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
sys.path.insert(0, SERVER)
sys.path.insert(0, HERE)


def _(s):
    """Marker for text to be translated: the panel builds the message in its own language (saves.run_tool, lang.py; test_panel_lang.py collects it)."""
    return s


EXTENSIONS = ('.pcap', '.pcapng', '.cap')
PACKET_MAX = 1 << 26                      # a longer record is a corrupt file, not a packet
NOT_A_RECORDING = _('The file is not a network recording (.pcap or .pcapng).')
VERSION_ID = b'\x02\x9a'                 # VersionRequest (666), the first message of a game connection (protocol.Framer)


# ------------------------------------------------------------------ recording file -> IP packets
def _pcap(fh, magic):
    end = '<' if magic in (b'\xd4\xc3\xb2\xa1', b'\x4d\x3c\xb2\xa1') else '>'
    head = fh.read(20)
    if len(head) < 20:
        return
    link = struct.unpack(end + 'I', head[16:20])[0] & 0xFFFF
    while True:
        h = fh.read(16)
        if len(h) < 16:
            return
        n = struct.unpack(end + 'I', h[8:12])[0]
        if n > PACKET_MAX:
            raise ValueError(NOT_A_RECORDING)
        data = fh.read(n)
        if len(data) < n:
            return                         # the recording was cut off while writing: what came before is used
        yield link, data


def _pcapng(fh):
    end, links, first = '<', [], True
    while True:
        h = fh.read(8)
        if len(h) < 8:
            return
        kind = h[:4]
        if kind == b'\x0a\x0d\x0d\x0a':                       # section header: the byte order and the interfaces start anew
            order = fh.read(4)
            end, links = ('<' if order == b'\x4d\x3c\x2b\x1a' else '>'), []
            n, done = struct.unpack(end + 'I', h[4:])[0], 12
        else:
            n, done = struct.unpack(end + 'I', h[4:])[0], 8
        if n < done + 4 or n > PACKET_MAX or (first and kind != b'\x0a\x0d\x0d\x0a'):
            raise ValueError(NOT_A_RECORDING)
        first = False
        body = fh.read(n - done)
        if len(body) < n - done:
            return
        t = struct.unpack(end + 'I', kind)[0]
        if t == 1 and len(body) >= 8:                           # interface description
            links.append(struct.unpack(end + 'H', body[:2])[0])
        elif t == 6 and len(body) >= 20:                        # enhanced packet
            i, size = struct.unpack(end + 'I', body[:4])[0], struct.unpack(end + 'I', body[12:16])[0]
            if i < len(links):
                yield links[i], body[20:20 + size]
        elif t == 3 and len(body) >= 8 and links:               # simple packet: always the first interface
            yield links[0], body[4:4 + min(struct.unpack(end + 'I', body[:4])[0], len(body) - 8)]


def packets(path):
    """(link type, bytes) of every packet in the file."""
    with open(path, 'rb') as fh:
        magic = fh.read(4)
        if magic in (b'\xd4\xc3\xb2\xa1', b'\xa1\xb2\xc3\xd4', b'\x4d\x3c\xb2\xa1', b'\xa1\xb2\x3c\x4d'):
            yield from _pcap(fh, magic)
        elif magic == b'\x0a\x0d\x0d\x0a':
            fh.seek(0)
            yield from _pcapng(fh)
        else:
            raise ValueError(NOT_A_RECORDING)


def _ip(link, d):
    """The IP packet inside a captured frame, by link type, or None."""
    if link == 1:                                                # Ethernet
        o = 12
        while d[o:o + 2] in (b'\x81\x00', b'\x88\xa8'):          # VLAN tags
            o += 4
        return d[o + 2:] if d[o:o + 2] in (b'\x08\x00', b'\x86\xdd') else None
    if link in (12, 14, 101, 228, 229):                          # raw IP
        return d
    if link in (0, 108):                                         # loopback: 4-byte address family
        return d[4:]
    if link == 113:                                              # Linux "any" interface
        return d[16:]
    if link == 276:
        return d[20:]
    return None


def segment(link, frame):
    """A TCP segment with data -> ((source, port), (target, port), seq, ack, data) or None."""
    d = _ip(link, frame)
    if not d or len(d) < 40:
        return None
    if d[0] >> 4 == 4:
        size, o = struct.unpack('>H', d[2:4])[0], (d[0] & 15) * 4
        if d[9] != 6 or struct.unpack('>H', d[6:8])[0] & 0x3FFF:       # not TCP, or an IP fragment
            return None
        src, dst = d[12:16], d[16:20]
        d = d[:size] if size else d                              # size 0: a large segment the network card splits itself
    elif d[0] >> 4 == 6 and d[6] == 6:
        size, o = struct.unpack('>H', d[4:6])[0], 40
        src, dst = d[8:24], d[24:40]
        d = d[:40 + size] if size else d
    else:
        return None
    if len(d) < o + 20:
        return None
    sp, dp, seq, ack = struct.unpack('>HHII', d[o:o + 12])
    data = d[o + (d[o + 12] >> 4) * 4:]
    return ((src, sp), (dst, dp), seq, ack, data) if data else None


# ------------------------------------------------------------------ game connections
def opening(data):
    """The protocol version if this is the first packet of a game connection (4-byte length, VersionRequest), otherwise None."""
    if len(data) < 8 or data[0] or data[4:6] != VERSION_ID:
        return None
    n, size = int.from_bytes(data[:4], 'big'), int.from_bytes(data[6:8], 'big')
    if n != size + 4 or size > 64 or len(data) < 8 + size:
        return None
    try:
        return data[8:8 + size].decode('ascii')
    except UnicodeDecodeError:
        return None


def assemble(start, segs):
    """The server's bytes from its segments (any order, repeats) -> (bytes, complete). Stops at the first gap: the framing is lost there."""
    out = bytearray()
    for rel, data in sorted((((seq - start) & 0xFFFFFFFF), data) for seq, data in segs):
        if rel >= 1 << 31:                                       # before the start
            continue
        if rel > len(out):
            return bytes(out), False
        out += data[len(out) - rel:]
    return bytes(out), True


def connections(path):
    """The game connections in the recording, in time order -> [{'version', 'data', 'complete'}]. Two passes, so that a long recording with
    other traffic (videos, downloads) does not fill the memory: first the openings, then only the segments of those connections."""
    found, last = {}, {}
    for k, (link, frame) in enumerate(packets(path)):
        s = segment(link, frame)
        version = opening(s[4]) if s else None
        if version is None:
            continue
        key = (s[1], s[0])                                       # the server's direction
        if last.get(key) != s[2]:                                # not a repeat of the same packet
            found.setdefault(key, []).append({'at': k, 'version': version, 'start': s[3], 'segs': []})
            last[key] = s[2]
    if not found:
        return []
    for k, (link, frame) in enumerate(packets(path)):
        s = segment(link, frame)
        for c in reversed(found.get((s[0], s[1]), ()) if s else ()):
            if c['at'] < k:                                      # the same ports used again: the newest connection opened before
                c['segs'].append((s[2], s[4]))
                break
    out = []
    for c in sorted((c for cs in found.values() for c in cs), key=lambda c: c['at']):
        data, complete = assemble(c['start'], c['segs'])
        out.append({'version': c['version'], 'data': data, 'complete': complete})
    return out


# ------------------------------------------------------------------ messages -> the account's last state
class State:
    """What the server said about the player's own account; a later message replaces an earlier one."""

    def __init__(self):
        self.init, self.money, self.ores, self.formation = None, None, None, None
        self.hangar, self.equipment, self.menu, self.boosters = None, {}, {}, {}
        self.skills, self.skylab, self.settings, self.keys = None, None, None, None
        self.bad = 0                       # messages that could not be decoded

    def feed(self, name, f):
        fn = getattr(self, 'on_' + name, None)
        if fn:
            fn(f)

    def on_ShipInitializationCommand(self, f):
        self.init, self.money = f, None                    # it carries the money too

    def on_AttributeCreditsUpdateCommand(self, f):
        self.money = f

    def on_AttributeOreCountUpdateCommand(self, f):
        self.ores = {int(m['oreType']['typeValue']): int(m['count']) for m in f['oreCountList']}

    def on_DroneFormationChangeCommand(self, f):
        if self.init is None or f['uid'] == self.init['userId']:             # other players' formations come too
            self.formation = f['selectedFormationId']

    def on_HangarShipsCommand(self, f):
        self.hangar = f

    def on_HangarShipEquipmentCommand(self, f):
        self.equipment[int(f['shipId'])] = f

    def on_MenuInitializationCommand(self, f):
        for c in f['categories']:
            for it in c['menuItems']:
                if it.get('status'):
                    self.on_MenuItemStatusCommand(it['status'])

    def on_MenuItemStatusCommand(self, f):
        self.menu[f['menuItemId']] = f

    def on_AttributeBoosterUpdateCommand(self, f):
        for m in f['boostedDetailsRemove']:
            self.boosters.pop(m['lootId'], None)
        for m in f['boostedDetailsUpdate']:
            if m.get('_') == 'BoosterPlayerDetailModule':      # the player's own, not one shared by the group or a station
                self.boosters[m['lootId']] = m['secondsLeft']

    def on_SkillTreeListCommand(self, f):
        self.skills = f

    def on_SkylabMainViewCommand(self, f):
        self.skylab = f

    def on_UserSettingsCommand(self, f):
        self.settings = f

    def on_UserKeyBindingsUpdate(self, f):
        self.keys = f['changedKeyBindings']


WANTED = {k[3:] for k in vars(State) if k.startswith('on_')}


def read(path):
    """The recording -> (State, all connections complete)."""
    import protocol as P
    conns = connections(path)
    if not conns:
        raise ValueError(_('No login to the game was found in the recording. Start recording before you press START in the game client.'))
    good = [c for c in conns if c['version'] == P.CLIENT_HASH]
    if not good:
        raise ValueError(_('The recording was made with another client version. Record again with a client version this panel supports.'))
    ids, st = {P.spec().id_of(n) for n in WANTED}, State()
    for c in good:
        fr = P.Framer(client_side=False)
        for o in range(0, len(c['data']), 65536):
            for payload in fr.feed(c['data'][o:o + 65536]):
                try:
                    parts = P.downstream(payload)
                except (P.DecodeError, IndexError):
                    st.bad += 1
                    continue
                for p, _c in parts:
                    if len(p) < 2 or int.from_bytes(p[:2], 'big') not in ids:
                        continue
                    _mid, name, f, left, err = P.decode_message(p)
                    if err or left:
                        st.bad += 1
                    else:
                        st.feed(name, f)
    return st, all(c['complete'] for c in good)


# ------------------------------------------------------------------ state -> profile
def modifiers(text, names, scale=1.0):
    """The hangar's attribute text "NAME,value;..." (ship_module.modifiers_str, particle.modifiers_str, qfc.modifiers_str) -> [[name, value]] or
    None if one is unknown."""
    by, out = {n.upper(): n for n in names}, []
    for part in (text or '').split(';'):
        if not part.strip():
            continue
        name, _sep, value = part.rpartition(',')
        try:
            v = float(value)
        except ValueError:
            return None
        if name.strip().upper() not in by or not 0 <= v < 10 ** 6:
            return None
        out.append([by[name.strip().upper()], round(v * scale, 4)])
    return out


def _ship_by_uid(text):
    """The hangar's ship list (numeric ids, ship_module.ship_ids) -> lootIds."""
    import ship_module as GM
    by = {}
    for loot, v in GM.ITEMS.items():
        if loot.startswith('ship_') and '_design_' not in loot and v.get('uid') is not None:
            by.setdefault(str(v['uid']), loot)
    return [by[x.strip()] for x in (text or '').split(',') if x.strip() in by]


def item_record(pr, iid, loot, it):
    """The levels and random attributes of an item instance. What cannot be read is left out: the game rolls a missing record itself."""
    import particle as PC
    import pet as PETM
    import qfc as QF
    import resonator as RS
    import ship_module as GM
    import upgrades as UPG
    d, k, level = pr.d, str(iid), int(it.get('level') or 0)
    if PETM.has_levels(loot):
        if level > 1:
            d.setdefault('item_level', {})[k] = min(level, len(PETM.level_prices(loot) or [1]))
    elif UPG.max_level(loot) and level > 0:
        d.setdefault('upgrade_level', {})[k] = min(level, UPG.max_level(loot))
    if GM.unstable(loot):
        attrs, ships = modifiers(it.get('modifiers'), GM.SECONDARY, 0.01), _ship_by_uid(it.get('ships'))
        if attrs and ships:
            d.setdefault('unstable', {})[k] = {'attribute': attrs, 'ships': sorted(ships), 'right': GM.restab(loot)['right']}
    elif PC.is_item(loot):
        pool = PC.pool(loot) or [a for a in PC.D['attributes']['drive'] if not a.startswith('_')]
        attrs = modifiers(it.get('modifiers'), pool)
        if attrs is not None:
            star = min(max(int(it.get('star') or 0), 0), len(PC.C['star']) - 1) if loot in PC.CANNONS else 0
            d.setdefault('particle', {})[k] = {'attribute': attrs, 'right': PC.rerolls(loot), 'star': star}
    elif loot in QF.TYPES:
        kind = QF.kind(loot)
        attrs = modifiers(it.get('modifiers'), set(QF.D['initial_attributes'][kind]) | set(QF.D['extra_attribute'][kind]))
        ships = _ship_by_uid(it.get('ships'))
        if attrs and ships:
            d.setdefault('qfc', {})[k] = {'ship': ships[0], 'level': min(max(level, 1), QF.MAX_LV), 'attributes': attrs}
    elif RS.is_item(loot):
        x = {m['param0']: m['param1'] for m in it.get('extAttributes') or []}
        num = lambda n: int(x[n]) if str(x.get(n, '')).isdigit() else 0
        d.setdefault(RS.STATE, {})[k] = {'effect': num('xenoEffectId'), 'tier': num('xenoEffectLevel'), 'ship': num('xenoShipId'),
                                         'ship_bp': num('xenoShipDamageBasisPoints')}


def _owned(status):
    """Whether a drone formation's menu item is the player's ("Show items not owned" lists the others too, with this tooltip line)."""
    lines = [l.get('baseKey') for t in ('toolTipSlotBar', 'toolTipItemBar') for l in (status.get(t) or {}).get('commandList', [])]
    return bool(status.get('visible')) and 'ttip_item_not_owned' not in lines


class Build:
    def __init__(self, st, path):
        import profile_tool as PA
        import save_editor as SE
        import names as NAMES
        self.st, self.notes, self.unknown = st, [], set()
        name = (st.init['userName'] or '').strip()
        if NAMES.problem(name):
            self.note(_('The pilot name cannot be used here: the save has the name "Pilot".'))
            name = 'Pilot'
        company = st.init['factionId'] if st.init['factionId'] in SE.COMPANIES else 1
        PA.new_(path, name, company)
        self.pr, self.m = SE.open_save(path)
        self.d, self.known = self.pr.d, PA.known_loots()
        self.ids, self.ship_ids, self.drone_ids = {}, {}, {}          # official id -> the save's

    def note(self, template, *args):
        self.notes.append([template] + [str(a) for a in args])

    def run(self):
        self.pilot()
        self.items()
        self.ships()
        self.drones()
        self.pet()
        self.equip()
        self.progress()
        return self.finish()

    def pilot(self):
        i, money, p = self.st.init, self.st.money or self.st.init, self.d['pilot']
        p.update(ep=int(i['ep']), honourPoints=int(i['honourPoints']), level=max(1, int(i['level'])),
                 credits=int(money['credits']), uridium=int(money['uridium']))
        if self.st.settings:
            self.d['settings'] = self.st.settings
        if self.st.keys:
            self.d['key_bindings'] = self.st.keys

    def items(self):
        import inventory as INV
        import technology as TECH
        d = self.d
        for k in ('items', 'ammunition', 'other_items', 'technology') + INV.ITEM_RECORDS:      # not the starting equipment of a new save
            d[k] = {}
        d['next_id'], ores, modules = 99000001, {}, 0
        for it in (x for pack in self.st.hangar['items'] for x in pack['items']):
            loot, n = it['lootId'], max(0, int(it['itemCount']))
            if loot in INV.ORES:
                ores[INV.ORES[loot]] = n
            elif loot.startswith('currency_') or not n:
                continue
            elif loot.startswith('ammunition_'):
                d['ammunition'][loot] = d['ammunition'].get(loot, 0) + n
            elif loot.startswith('module_'):
                modules += 1
            elif loot not in self.known:
                self.unknown.add(loot)
            elif loot == 'resource_logfile':
                self.m.gates.d['log_disk'] = n
            elif loot.startswith('resource_'):
                d['other_items'][loot] = d['other_items'].get(loot, 0) + n
            elif loot.startswith('tech_') and loot in TECH.ITEMS:
                d['technology'][loot] = n
            elif loot.startswith('drone_formation_'):
                self.formation(loot)
            elif loot.startswith(('equipment_', 'drone_designs_', 'pet_designs_')):
                for c in range(min(n, 10000)):
                    iid = self.pr._add_item(loot)
                    if not c:
                        self.ids[int(it['itemid'])] = iid
                    item_record(self.pr, iid, loot, it)
        if modules:
            self.note(_('Clan Battle Station modules are not imported (%s).'), modules)
        ores = self.st.ores if self.st.ores is not None else ores
        d['ores'] = []
        self.pr.add_ores({t: n for t, n in ores.items() if t in INV.ORES.values()})

    def formation(self, loot):
        import shop as SHP
        if loot in SHP.FORMS and loot != 'drone_formation_default' and loot not in self.d['formations']:
            self.d['formations'].append(loot)

    def ships(self):
        import shop as SHP
        d, h = self.d, self.st.hangar
        old = d['ships'].pop(d['active_ship'])
        sid, hid, active = int(d['active_ship']), old['hangarId'], None
        d['ships'] = {}
        for i, s in enumerate(h['ships']):
            look = s['lootId']
            base = SHP.design_base(look) or look
            if base not in SHP.ITEMS['ships']:
                self.unknown.add(base)
                continue
            pack = h['allDesignPack'][i]['designList'] if len(h['allDesignPack']) == len(h['ships']) else [look]
            designs = [x for x in dict.fromkeys(list(pack) + [look]) if SHP.design_base(x) == base and x in self.known]
            self.ship_ids[int(s['shipId'])] = str(sid)
            d['ships'][str(sid)] = {'lootId': base, 'hangarId': hid, 'configs': {'1': {}, '2': {}}, 'active_config': 1,
                                    'favorite': bool(s['isFavorite']), 'drone_config': {'1': {}, '2': {}}, 'designs': designs,
                                    'design': look if look in designs else None}
            if s['isActive']:
                active = str(sid)
            sid, hid = sid + 1, hid + 1
        if not d['ships']:
            raise ValueError(_('The recording has no ship this panel knows.'))
        d['active_ship'] = active or next(iter(d['ships']))
        d['next_ship'], d['next_hangar'] = sid, hid

    def drones(self):
        import shop as SHP
        d = self.d
        d['drones'], d['next_drone'] = [], 1
        for x in sorted(self.st.hangar['drones'], key=lambda x: x['position']):
            if x['lootId'] not in SHP.DRONES:
                self.unknown.add(x['lootId'])
                continue
            uid = d['next_drone']
            d['next_drone'] = uid + 1
            self.drone_ids[int(x['droneId'])] = uid
            d['drones'].append({'uid': uid, 'lootId': x['lootId'], 'level': min(max(int(x['level']), 1), len(SHP.LEVELS)),
                                'points': max(0, int(x['points']))})

    def pet(self):
        import pet as PETM
        v = self.st.hangar.get('petView')
        if not v or not v.get('rootId'):
            self.d.pop('pet', None)
            return
        pet = self.d['pet'] = PETM.new_pet(self.pr)
        top = PETM.PET['max_slots']
        pet.update(name=(v['name'] or pet['name']).strip()[:20], level=min(max(int(v['level']), 0), len(PETM.PET['levels']) - 1),
                   ep=max(0, int(v['exp'])), fuel=min(max(0, int(v['fuel'])), PETM.PET['max_fuel']))
        pet['slot'] = {k: min(max(int(v[f]), pet['slot'].get(k, 0)), top[k]) for k, f in (
            ('lasers', 'maxLaserSlots'), ('generators', 'maxGeneratorSlots'), ('gears', 'maxGearSlots'),
            ('protocols', 'maxProtocolSlots'), ('heat', 'maxHeatSlots'))}

    def equip(self):
        """The slots of every ship whose equipment was opened. An item whose lootId is unknown here is not in ids: its slot stays empty."""
        import pet as PETM
        import resonator as RS
        import shop as SHP
        have = lambda ids: [self.ids[int(i)] for i in ids or [] if int(i) in self.ids]
        missing = 0
        for official, sid in self.ship_ids.items():
            e, s = self.st.equipment.get(official), self.d['ships'][sid]
            if not e:
                missing += 1
                continue
            s['active_config'] = e['currentConfigId'] if e['currentConfigId'] in (1, 2) else 1
            for c in e['shipConfigs']:
                if c['setId'] in (1, 2):
                    cfg = s['configs'][str(c['setId'])] = {slot: have(c.get(slot)) for slot in SHP.EQUIP_SLOTS}
                    cfg[RS.SLOT_SET] = have([x['itemId'] for x in c.get('xenoResonators') or []])
            for c in e['droneConfigs']:
                cid = str(c['setId'])
                for x in c['setDroneEquipment'] if c['setId'] in (1, 2) else ():
                    uid = self.drone_ids.get(int(x['droneId']))
                    drone = next((y for y in self.d['drones'] if y['uid'] == uid), None)
                    if not drone:
                        continue
                    s['drone_config'][cid][str(uid)] = have(x['defaults'])
                    for slot in ('design', 'visual'):
                        for iid in have(x[slot])[:1]:
                            self.pr.set_drone_design(drone, slot, iid, cid, sid)
                    up = max(int(x['damageUpgradeLevel']), int(x['shieldUpgradeLevel'])) - 1        # shown as level + 1 (shop.drone_config_msg)
                    if up > 0:
                        drone['upgrade'] = up
            for c in e['petConfigs'] if self.d.get('pet') else ():
                if c['setId'] in (1, 2):
                    s.setdefault('pet_config', {})[str(c['setId'])] = {
                        slot: have(c[f]) for slot, f in (('lasers', 'laser'), ('generators', 'generator'), ('gears', 'gear'),
                                                         ('protocols', 'protocol'), ('heat', 'heat'), ('visual', 'visual'))}
            self.m.trim_slots(sid)                     # more than the game's data here allows: to the inventory
        if missing:
            self.note(_("%s ships have no equipment: their equipment wasn't opened in the hangar while recording."), missing)
        pet = self.d.get('pet')
        if pet:                                      # G-HP1 upgrades: what the maximum HP has beyond the base and the equipped protocols
            view, up = self.st.hangar['petView'], PETM.PET['hp_upgrade']['step']
            factor = self.m.pet.hp_max() / PETM.PET['hp']
            pet['hp_upgrade'] = min(max(0, round((view['maxHitPoints'] / factor - PETM.PET['hp']) / up)), pet['level'])
            pet['hp'] = self.m.pet.hp_max()

    def progress(self):
        import booster as BOOSTER
        import skill_tree as SKL
        import technology as TECH
        d, st = self.d, self.st
        for mid, s in st.menu.items():
            if mid.startswith('drone_formation_') and _owned(s):
                self.formation(mid)
            elif mid in TECH.ITEMS and int(s['counterValue']) > 0:
                d['technology'][mid] = int(s['counterValue'])
        d['formation'] = 0
        if st.formation:
            import player_profile as PP
            if PP.formation_loot(st.formation) in d['formations']:
                d['formation'] = st.formation
        d['boosters'] = {l: {'remaining': int(sec), 'end_time': 0} for l, sec in st.boosters.items() if sec > 0 and BOOSTER.is_booster(l)}
        if st.skills:
            rows = {x['id']: min(int(x['curLevel']), len(SKL.SKILLS[x['id']]['values'])) for x in st.skills['list'] if x['id'] in SKL.SKILLS}
            spent = sum(c['points'] for k, lv in rows.items() for c in SKL.SKILLS[k]['cost'][:lv])
            points = max(0, int(st.skills['researchPoints']))
            d['skills'] = {'level': {k: lv for k, lv in rows.items() if lv > 0}, 'points': points, 'converted': spent + points,
                           'resets': max(0, int(st.skills['resetCount']))}
            self.m.gates.d['log_disk'] = max(0, int(st.skills['logFiles']))
        else:
            self.note(_("The pilot skills are missing: the skill tree wasn't opened while recording."))
        if st.skylab:
            import skylab as SKY
            d['skylab'] = {'modules': {k: {'level': v[0], 'enabled': v[1], 'upgrade': None} for k, v in SKY.S['start']['modules'].items()},
                           'storage': {k: float(v) for k, v in SKY.S['start']['storage'].items()},
                           'robots': {}, 'backup': {}, 'transport': None, 'last': time.time()}
            for x in st.skylab['listModule']:
                if x['moduleType'] in SKY.MODULES:
                    d['skylab']['modules'][x['moduleType']] = {
                        'level': min(max(int(x['level']), 0), SKY.MODULES[x['moduleType']]['maximum']), 'enabled': x['state'] != 'INACTIVE', 'upgrade': None}
            for x in st.skylab['oreList']:
                if str(x['oreId']) in SKY.ORES:
                    d['skylab']['storage'][str(x['oreId'])] = float(max(0, int(x['current'])))
        else:
            self.note(_("The Skylab is missing: it wasn't opened while recording."))

    def finish(self):
        pr, d, g = self.pr, self.d, self.d['ship']
        for k in ('laser', 'rocket'):                 # the selected ammo of a new save may not be in this account
            pre = 'ammunition_%s_' % k
            if not d['ammunition'].get(d['selected'].get(k)):
                d['selected'][k] = next((l for l, n in d['ammunition'].items() if l.startswith(pre) and n > 0), d['selected'].get(k))
        g['typeId'] = pr.ship_look()
        pr.sync_equipment()
        self.m.apply_stats()
        g.update(hitPoints=g['hitMax'], shield=g['shieldMax'])
        if self.st.bad:
            self.note(_('%s messages of the recording could not be read.'), self.st.bad)
        if self.unknown:
            self.note(_('Not in this version of the game data, left out: %s'), ', '.join(sorted(self.unknown)))
        pr.save(force=True)
        return {'pilot': d['pilot']['userName'], 'level': d['pilot']['level'], 'ships': len(d['ships']), 'drones': len(d['drones']),
                'items': len(d['items']), 'pet': bool(d.get('pet')), 'notes': self.notes}


def build(path, out):
    st, complete = read(path)
    if st.init is None:
        raise ValueError(_('The recording has a login but no pilot data. Record until your ship is on the map.'))
    if st.hangar is None:
        raise ValueError(_('The hangar is missing from the recording. While recording, open the hangar and the equipment of each ship.'))
    b = Build(st, out)
    if not complete:
        b.note(_('The recording has gaps: what came after them is missing.'))
    return b.run()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    try:
        if len(sys.argv) != 3:
            raise ValueError('usage: capture_import.py <recording> <new profile.json>')
        print(json.dumps(dict(build(sys.argv[1], sys.argv[2]), ok=True), ensure_ascii=False))
    except Exception as e:
        template = e.args[0] if isinstance(e, ValueError) and e.args and isinstance(e.args[0], str) else None
        print(json.dumps({'ok': False, 'error': '%s: %s' % (type(e).__name__, e), 'template': template, 'arg': [str(a) for a in e.args[1:]]},
                         ensure_ascii=False))
