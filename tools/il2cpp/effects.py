"""Which effect classes the client uses for a message with a number in it, in 2D and in 3D.

Usage (the client folder in OO_CLIENT, as for query.py; not with -I; about ten seconds):
  python tools/il2cpp/effects.py                  the tables of docs/reverse-engineering/combat-effects.md
  python tools/il2cpp/effects.py --write          put them into that file (after a client update)
  python tools/il2cpp/effects.py modifier 147     one number of one message in SWITCHES, with what it loads and calls
  python tools/il2cpp/effects.py EventAssemblySkills.VenomEffect      the same for any method
The client decides in one long switch for each message. This follows the machine code once for each number and mode: a jump that depends on the
number or on the 2D switch is taken as the client would take it, every other jump both ways. So a class in the list is one that CAN be used.
What it cannot see: numbers that are compared in another method that is not followed, sounds, and anything done without an effect class.
docs_check.py compares the tables in the document with this.
"""
import os, re, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'docs', 'reverse-engineering', 'combat-effects.md')
BEGIN, END = '<!-- tables: tools/il2cpp/effects.py --write -->\n', '<!-- end of tables -->\n'
# name: (method, field with the number, class and start of the constants that name the numbers, further fields with a fixed value)
ABILITIES = 'GameDefine', r'ShipAbility|NpcAbility'
SWITCHES = {
    'modifier': ('VisualModifierAssemblyHelper.AssembleVisualModifier', 'VisualModifierCommand.modifier', ('VisualModifierCommand.VisualModifier', ''),
                 {'VisualModifierCommand.activated': 1}),
    'visualEffect': ('PlayVisualEffectCommandHandler.Handle', 'PlayVisualEffectCommand.visualEffect',
                     ('PlayVisualEffectCommand.VisualEffectType', ''), {}),
    'activation': ('AbilityEffectActivationCommandHandler.Handle', 'AbilityEffectActivationCommand.selectedAbilityId', ABILITIES, {}),
    'start': ('AbilityStartCommandHandler.Handle', 'AbilityStartCommand.selectedAbilityId', ABILITIES, {}),
}
LOW = {'al': 'eax', 'bl': 'ebx', 'cl': 'ecx', 'dl': 'edx', 'ax': 'eax', 'bx': 'ebx', 'cx': 'ecx', 'dx': 'edx', 'si': 'esi', 'di': 'edi'}
SIGNED = lambda v: (v & 0xFFFFFFFF) - ((v & 0x80000000) << 1)                                                                     # noqa: E731
JUMPS = {'je': lambda a, b: a == b, 'jne': lambda a, b: a != b, 'jg': lambda a, b: SIGNED(a) > SIGNED(b), 'jge': lambda a, b: SIGNED(a) >= SIGNED(b),
         'jl': lambda a, b: SIGNED(a) < SIGNED(b), 'jle': lambda a, b: SIGNED(a) <= SIGNED(b), 'ja': lambda a, b: a > b, 'jae': lambda a, b: a >= b,
         'jb': lambda a, b: a < b, 'jbe': lambda a, b: a <= b, 'js': lambda a, b: SIGNED(a - b) < 0, 'jns': lambda a, b: SIGNED(a - b) >= 0}


class Walk:
    """One run through the code. A value is ('int', n), ('object', class), ('class', class), ('static', class), ('mode',) or None (unknown)."""

    def __init__(self, Q, given, mode):
        self.Q, self.given, self.mode = Q, given, mode
        self.types, self.strings, self.calls, self.done = [], [], [], set()

    def add(self, out, x):
        if x not in out:
            out.append(x)

    def code(self, va):
        cache = self.Q.__dict__.setdefault('_effects_code', {})
        if va not in cache:
            c = list(self.Q.insns(va))
            cache[va] = c, {x.address: i for i, x in enumerate(c)}
        return cache[va]

    def follows(self, va, home):
        ms = self.Q.AT.get(va, ())
        if len(ms) != 1:
            return False
        cls = self.Q.cls(self.Q.m.methods[ms[0]]['type']).split('.<>')[0]
        return cls == home or cls.endswith(('AssemblyHelper', 'VisualModifier', 'ShotVisualEffect'))

    def method(self, va, args=(), home=None):
        Q = self.Q
        mi = Q.AT[va][0]
        home = home or Q.cls(Q.m.methods[mi]['type']).split('.<>')[0]
        x = Q.m.methods[mi]
        kinds = [Q.m.params[k]['typeIndex'] for k in range(x['pstart'], x['pstart'] + x['pcount'])]
        kinds = [Q.owner_class(k) for k in kinds] if x['flags'] & 0x10 else [x['type']] + [Q.owner_class(k) for k in kinds]
        state = {}
        for k in range(max(len(args), len(kinds))):
            v = args[k] if k < len(args) else None
            if v is None and k < len(kinds) and kinds[k] is not None:
                v = 'object', kinds[k]
            if v:
                state['ebp+%d' % (8 + 4 * k)] = v
        key = va, tuple(sorted((k, v) for k, v in state.items() if v[0] in ('int', 'mode')))
        if key in self.done:
            return
        self.done.add(key)
        code, at = self.code(va)
        seen, todo = set(), [(0, state, [], None)]
        while todo:
            i, state, stack, flags = todo.pop()
            while i < len(code):
                known = tuple(sorted((k, v[1]) for k, v in state.items() if v and v[0] == 'int'))
                if (i, known) in seen or len(seen) > 200000:
                    break
                seen.add((i, known))
                x, i = code[i], i + 1
                if x.mnemonic == 'ret':
                    break
                if x.mnemonic == 'jmp':
                    to = self.target(x, state)
                    if to not in at:
                        if to and self.follows(to, home):
                            self.method(to, (), home)
                        break
                    i = at[to]
                elif x.mnemonic in JUMPS or x.mnemonic[0] == 'j':
                    to = at.get(int(x.op_str, 16))
                    if x.mnemonic in JUMPS and flags:
                        i = to if JUMPS[x.mnemonic](*flags) else i
                    elif to is not None:
                        todo.append((to, dict(state), list(stack), flags))
                    if i is None:
                        break
                else:
                    flags = self.step(x, state, stack, flags, home)

    def target(self, x, state):
        if x.op_str.startswith('0x'):
            return int(x.op_str, 16)
        g = re.fullmatch(r'dword ptr \[(e\w\w)\*4 \+ (0x[0-9a-f]+)\]', x.op_str)
        v = state.get(g.group(1)) if g else None
        o = self.Q.pe.va2off(int(g.group(2), 16) + 4 * v[1]) if v and v[0] == 'int' else None
        return struct.unpack_from('<I', self.Q.pe.b, o)[0] if o is not None else None

    def place(self, text):
        """'ebp-8' for a place in the stack frame, or None."""
        g = re.fullmatch(r'\[ebp(?: ([+-]) (0x[0-9a-f]+|\d+))?\]', text)
        return 'ebp%s%d' % (g.group(1) or '+', int(g.group(2) or '0', 0)) if g else None

    def read(self, op, state, stack):
        """The value of an operand."""
        Q = self.Q
        if re.fullmatch(r'-?(0x[0-9a-f]+|\d+)', op):
            return 'imm', int(op, 0) & 0xFFFFFFFF
        if '[' not in op:
            return state.get(LOW.get(op, op))
        op = op[op.index('['):]
        if self.place(op):
            return state.get(self.place(op))
        g = re.fullmatch(r'\[0x([0-9a-f]+)\]', op)
        if g:
            u = Q.usage(int(g.group(1), 16))
            if u and u[0] == 'type':
                c = Q.owner_class((struct.unpack_from('<I', Q.pe.b, Q.pe.va2off(int(g.group(1), 16)))[0] & 0x1FFFFFFE) >> 1)
                return ('class', c) if c is not None else None
            return None
        g = re.fullmatch(r'\[(e\w\w) \+ (0x[0-9a-f]+)\]', op)
        v = state.get(g.group(1)) if g else None
        if v and v[0] == 'int' and int(g.group(2), 16) > Q.pe.base:                     # the byte table in front of a jump table
            o = Q.pe.va2off(int(g.group(2), 16) + v[1])
            return ('int', Q.pe.b[o]) if o is not None else None
        g = re.fullmatch(r'\[(e\w\w)(?: \+ (0x[0-9a-f]+|\d+))?\]', op)
        v, off = (state.get(g.group(1)), int(g.group(2) or '0', 0)) if g else (None, 0)
        if not v or v[0] in ('int', 'imm'):
            return None
        if v[0] == 'mode':
            return 'int', self.mode
        if v[0] == 'class':
            return ('static', v[1]) if off == 0x5C else None
        f = Q.field_at(v[1], off, v[0] == 'static')
        if not f:
            return None
        if f[0] == 'Settings.Force2D':
            return ('mode',)
        if f[0] in self.given:
            return 'int', self.given[f[0]]
        c = Q.owner_class(f[1])
        return ('object', c) if c is not None else None

    def step(self, x, state, stack, flags, home):
        Q, op = self.Q, x.mnemonic
        dst, _, src = x.op_str.partition(', ')
        reg = LOW.get(dst, dst)
        note = Q.note(x)
        if note and note[0] == 'type' and op != 'cmp':
            self.add(self.types, note[1])
        if note and note[0] == 'string' and (not op.startswith('cmov') or not flags or JUMPS['j' + op[4:]](*flags)):
            self.add(self.strings, note[1].strip("'"))
        if note and note[0] == 'method':
            for mi in Q.methods(note[1].split(' ')[0]) if '>b__' in note[1] else ():
                if self.follows(Q.S.method_addr[mi], home):
                    self.method(Q.S.method_addr[mi], (), home)
        if op == 'cmp' or op == 'test':
            a, b = self.read(dst, state, stack), self.read(src, state, stack)
            if op == 'test' and dst != src or not a or not b or 'int' not in (a[0], b[0]) or not {a[0], b[0]} <= {'int', 'imm'}:
                return None
            return (a[1], b[1]) if op == 'cmp' else (a[1], 0)
        if op == 'push':
            v = self.read(dst, state, stack)
            stack.append(v)
            state['made'] = v if v and v[0] == 'class' else state.get('made')
            state['generic'] = ('name', note[1]) if note and note[0] == 'method' else state.get('generic')
        elif op == 'pop':
            state.pop(reg, None)
            if stack:
                stack.pop()
        elif dst == 'esp' and op in ('add', 'sub') and src[0].isdigit():
            n = int(src, 0) // 4
            if op == 'add':
                del stack[max(0, len(stack) - n):]
            else:
                stack.extend([None] * min(n, 64))
            return None
        elif op == 'call':
            self.call(x, state, stack, home)
            return None
        elif op in ('mov', 'movzx', 'movsx') or op.startswith('cmov'):
            if op.startswith('cmov') and flags and not JUMPS['j' + op[4:]](*flags):
                return flags
            v = self.read(src, state, stack)
            v = None if op.startswith('cmov') and not flags else v
            to = self.place(dst[dst.index('['):]) if '[' in dst else reg
            if to:
                state.pop(to, None)
                if v and v[0] != 'imm':
                    state[to] = v
            return flags
        elif op in ('add', 'sub', 'inc', 'dec', 'lea') and '[' not in dst:
            v, n = state.get(reg), {'inc': 1, 'dec': -1}.get(op)
            if op == 'lea':
                g = re.fullmatch(r'\[(e\w\w) ([+-]) (0x[0-9a-f]+|\d+)\]', src)
                v, n = (state.get(g.group(1)), int(g.group(2) + str(int(g.group(3), 0)))) if g else (None, None)
            elif n is None and re.fullmatch(r'-?(0x[0-9a-f]+|\d+)', src):
                n = int(src, 0) * (1 if op == 'add' else -1)
            state.pop(reg, None)
            if v and v[0] == 'int' and n is not None:
                state[reg] = 'int', (v[1] + n) & 0xFFFFFFFF
                return (state[reg][1], 0) if op != 'lea' else flags
            return flags if op == 'lea' else None
        elif '[' not in dst and not op.startswith(('set', 'mov')):
            state.pop(reg, None)
            return None
        return flags

    def call(self, x, state, stack, home):
        Q = self.Q
        va = int(x.op_str, 16) if x.op_str.startswith('0x') else None
        ms = Q.AT.get(va, ())
        if ms:
            self.add(self.calls, Q.label(va))
            if self.follows(va, home):
                self.method(va, tuple(v if v and v[0] != 'imm' else None for v in reversed(stack[-24:])), home)
        for r in ('eax', 'ecx', 'edx'):
            state.pop(r, None)
        g = re.search(r'\.(?:GetComponent|AddComponent|GetParent)<([\w.]+)>$', (state.pop('generic', None) or ('', ''))[1])
        made = state.pop('made', None)
        c = class_of(Q, g.group(1)) if g else Q.owner_class(Q.m.methods[ms[0]]['ret']) if len(ms) == 1 else \
            made[1] if not ms and made else None
        if c is not None:
            state['eax'] = 'object', c


def class_of(Q, name):
    """Index of a class by its full name (Q.types reads all 30,000 names for each question)."""
    known = Q.__dict__.setdefault('_effects_classes', {})
    if not known:
        for i in reversed(range(len(Q.m.types))):
            known[Q.m.types[i]['name']] = known[Q.cls(i)] = i               # a class inside another one has only its short name in the code
    return known.get(name)


def base(Q, name, wanted):
    """True if a class is one of the wanted ones or is derived from one."""
    ti = class_of(Q, name)
    while ti is not None:
        if Q.m.types[ti]['name'] in wanted:
            return True
        p = Q.m.types[ti]['parent']
        ti = Q.owner_class(p) if p >= 0 else None
    return False


def run(Q, switch, number, mode):
    name, field, _, more = SWITCHES[switch]
    also = {'AbilityEffectActivationCommand.selectedAbilityId': number} if switch == 'start' else {}      # it makes one and passes it on
    w = Walk(Q, {**more, **also, field: number}, mode)
    for mi in Q.methods(name)[:1]:
        w.method(Q.S.method_addr[mi])
    return w


def views(Q, w):
    """The classes that draw something."""
    known = Q.__dict__.setdefault('_effects_views', {})
    for t in w.types:
        if t not in known:
            known[t] = base(Q, t, {'ParticleEffectClass'}) and not t.endswith('.ParticleEffectClass')
    return sorted({t.rsplit('.', 1)[-1] for t in w.types if known[t]})


def names(Q, switch):
    """{number: the client's name for it}"""
    cls, start = SWITCHES[switch][2]
    return {Q.constant(f): Q.m.fields[f]['name'] for ti in Q.types(cls) for f in Q.m.type_fields(ti)
            if Q.constant(f) is not None and re.match(start, Q.m.fields[f]['name'])}


def drawn(Q, name, mode):
    """The classes that a method can draw with."""
    w = Walk(Q, {}, mode)
    for mi in Q.methods(name)[:1]:
        w.method(Q.S.method_addr[mi])
    return w


def text_handlers(Q):
    """{'SMB': method} of the 0|n| keys of the old text protocol."""
    out, handler = {}, None
    for _, (kind, text) in Q.outline(Q.S.method_addr[Q.methods('MapEventsAssemblyHelper.InitDelegateDict')[0]]):
        if kind == 'method' and '.Assemble' in text:
            handler = text
        elif kind == 'string' and handler:
            out[text.strip("'")] = handler
    return out


def from_client(Q):
    """[(title, [(number or key, name, classes in 2D, classes in 3D)])], without what every number of a message has in common."""
    out = []
    for switch, (_, field, _, _) in SWITCHES.items():
        known = names(Q, switch)
        rows = {n: tuple(views(Q, run(Q, switch, n, mode)) for mode in (1, 0)) for n in known}
        always = [set.intersection(*(set(r[k]) for r in rows.values())) for k in (0, 1)]
        out.append((field, [(n, known[n], *([v for v in rows[n][k] if v not in always[k]] for k in (0, 1))) for n in sorted(rows)]))
    out.append(('0|n|<key>', [(k, None, *(views(Q, drawn(Q, name, mode)) for mode in (1, 0))) for k, name in sorted(text_handlers(Q).items())]))
    return out


def pairs(flat, deep):
    """What is drawn, in short: `RapidFireEffect2D`/`3D` where only the ending differs."""
    same = [v for v in flat if v in deep]
    flat, deep = [v for v in flat if v not in same], [v for v in deep if v not in same]
    both = [v for v in flat if v.endswith('2D') and v[:-2] + '3D' in deep]
    out = ['`%s`/`3D`' % v for v in both] + ['`%s` in both' % v for v in same]
    for mode, rest in (('2D', [v for v in flat if v not in both]), ('3D', [v for v in deep if v[:-2] + '2D' not in both])):
        if rest:
            out.append('%s: %s' % (mode, ', '.join('`%s`' % v for v in rest)))
    return ('; ' if any(o[:3] in ('2D:', '3D:') for o in out) else ', ').join(out)


def markdown(tables):
    out = []
    for title, rows in tables:
        out.append('### `%s`\n\n| Value | %sDraws |\n|---|---|%s\n' % (title, 'Name | ' if rows[0][1] else '', '---|' if rows[0][1] else ''))
        out += ['| %s | %s%s |\n' % (n if name else '`%s`' % n, '`%s` | ' % name if name else '', pairs(flat, deep)) for n, name, flat, deep in rows
                if flat or deep]
        none = ['%s `%s`' % (n, name) if name else '`%s`' % n for n, name, flat, deep in rows if not flat and not deep]
        lines, line = [], 'No effect class:'
        for k, word in enumerate(none):
            word += ',' if k < len(none) - 1 else '.'
            if len(line) + len(word) > 145:
                lines, line = lines + [line], word
            else:
                line += ' ' + word
        out.append('\n' + '\n'.join(lines + [line]) + '\n\n')
    return ''.join(out)


def split(text):
    """The document before the tables, the tables, and the rest."""
    a, b = text.index(BEGIN) + len(BEGIN), text.index(END)
    return text[:a], text[a:b], text[b:]


def main(args):
    import query as Q
    if args == ['--write']:
        with open(DOC, encoding='utf8') as f:
            before, _, after = split(f.read())
        with open(DOC, 'w', encoding='utf8', newline='\n') as f:
            f.write(before + markdown(from_client(Q)) + after)
    elif args:
        for mode in (1, 0):
            w = run(Q, args[0], int(args[1]), mode) if args[0] in SWITCHES else drawn(Q, args[0], mode)
            print('== %s in %s' % (' '.join(args), '2D' if mode else '3D'))
            print('  draws:   ' + ', '.join(views(Q, w)))
            print('  strings: ' + ', '.join(w.strings))
            print('  calls:   ' + ', '.join(c for c in w.calls if c.startswith('DarkOrbit.')))
    else:
        print(markdown(from_client(Q)), end='')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])
