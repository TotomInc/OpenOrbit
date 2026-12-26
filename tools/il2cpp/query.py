"""Questions about the client's code, answered in few lines (docs/reverse-engineering/static-analysis.md).

Usage (from anywhere; the client folder in OO_CLIENT, as for symbols.py; not with -I, capstone is a user package):
  python tools/il2cpp/query.py find <text>             classes and methods whose name contains the text (--max=N, default 60)
  python tools/il2cpp/query.py type <Class>            base class, fields with offsets, constants and enum values, method signatures
  python tools/il2cpp/query.py outline <Class.Method>  only the named calls, strings and types of a method, in order: read this first
  python tools/il2cpp/query.py code <Class.Method>     the instructions with names of fields, without null checks and set-up (--from=<address>
                                                       --max=N): for the branch that decides
  python tools/il2cpp/query.py asm <Class.Method>      the same with every instruction
  python tools/il2cpp/query.py callers <Class.Method>  direct calls, and methods that take its address for a delegate
  python tools/il2cpp/query.py uses <Class>            methods that use a class (create it, cast to it, read its static fields)
  python tools/il2cpp/query.py string <text>           methods that use a string literal containing the text
  python tools/il2cpp/query.py number <value>          game methods that contain a number (482, 0.12), and constants with this value. Below 128 or
                                                       very common: with --in=<part of a class name>
  python tools/il2cpp/query.py at <address>            the method at an address (VA, or RVA as in "GA+<rva>") and those merged with it

Several questions in one run: separate them with "+", e.g. query.py find Auction + type UIAuction. A class may be written without its
namespace. Nested classes: Outer.<>c__DisplayClass1_0 (symbols.py leaves out the outer class, so its names of closures are not unique).
"merged: N" means that the linker gave N methods the same code: a patch on one hits all of them.
"""
import bisect, os, re, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from il2types import S, describe, field_offsets, il2cpp_type, type_name     # noqa: E402
from meta import read_compressed_int, read_compressed_uint           # noqa: E402

pe, m = S.pe, S.m
STARTS = sorted(S.addr2name)
BY_TYPE = {t['byval']: i for i, t in enumerate(m.types)}             # 'declaring' is an index of the type table, not of the classes
CODE = [(pe.base + s['va'], pe.b[s['roff']:s['roff'] + s['rsize']]) for s in pe.sections if s['name'] in ('.text', 'il2cpp')]
DATA = [(pe.base + s['va'], pe.b[s['roff']:s['roff'] + s['rsize']]) for s in pe.sections if s['name'] == '.data']
_cls = {}


def cls(ti):
    """Full name of a class, with its outer classes."""
    if ti not in _cls:
        t = m.types[ti]
        outer = BY_TYPE.get(t['declaring'])
        _cls[ti] = (cls(outer) + '.' if outer is not None else t['ns'] + '.' if t['ns'] else '') + t['name']
    return _cls[ti]


def method(mi):
    return cls(m.methods[mi]['type']) + '.' + m.methods[mi]['name']


AT = {}                                                              # address -> methods
for _mi, _a in S.method_addr.items():
    if _a:
        AT.setdefault(_a, []).append(_mi)


def label(va):
    """Name of the method at an address, with the number of merged ones."""
    ms = AT.get(va)
    if ms and len(ms) > 1 and pe.b[pe.va2off(va)] in (0xC2, 0xC3):   # only a ret
        return 'an empty method (merged: %d)' % len(ms)
    return '' if not ms else method(ms[0]) + (' (merged: %d)' % len(ms) if len(ms) > 1 else '')


def owner(va):
    i = bisect.bisect_right(STARTS, va) - 1
    return STARTS[i] if i >= 0 else None


def types(q):
    """Classes by full name, or by name without the namespace."""
    full = [i for i in range(len(m.types)) if cls(i) == q]
    return full or [i for i in range(len(m.types)) if cls(i).endswith('.' + q)]


def methods(q):
    """Methods (every overload) of Class.Method; the constructor is Class..ctor."""
    c, _, name = q.replace('$$', '.').rpartition('.')
    if c.endswith('.'):                                              # Class..ctor
        c, name = c[:-1], '.' + name
    return [mi for ti in types(c) for mi in m.type_methods(ti) if m.methods[mi]['name'] == name]


def signature(mi):
    x = m.methods[mi]
    ps = m.params[x['pstart']:x['pstart'] + x['pcount']]
    a = S.method_addr.get(mi, 0)
    n = len(AT.get(a, ()))
    return '%08x %s%s %s(%s)%s' % (a, 'static ' if x['flags'] & 0x10 else '', type_name(x['ret']).split('.')[-1], x['name'],
                                   ', '.join('%s %s' % (type_name(p['typeIndex']).split('.')[-1], p['name']) for p in ps),
                                   '  merged: %d' % n if n > 1 else '')


def constant(fi):
    """Value of a constant or an enum member (None: the field has none)."""
    if fi not in m.field_defaults:
        return None
    ti, di = m.field_defaults[fi]
    if di < 0:
        return None
    o, t = m.h['fieldAndParameterDefaultValueData'][0] + di, type_name(ti)
    if t == 'int':
        return read_compressed_int(m.b, o)[0]
    if t == 'uint':
        return read_compressed_uint(m.b, o)[0]
    if t == 'string':
        n, k = read_compressed_int(m.b, o)
        return m.b[o + k:o + k + n].decode('utf8', 'replace') if n >= 0 else None
    fmt = {'bool': '?', 'byte': 'B', 'sbyte': 'b', 'short': 'h', 'ushort': 'H', 'char': 'H', 'long': 'q', 'ulong': 'Q', 'float': 'f',
           'double': 'd'}.get(t)
    return struct.unpack_from('<' + fmt, m.b, o)[0] if fmt else None


def insns(va, limit=20000):
    """The whole method: up to the next known one."""
    import capstone
    i = bisect.bisect_right(STARTS, va)
    end = STARTS[i] if i < len(STARTS) else va + 0x4000
    o = pe.va2off(va)
    for n, x in enumerate(capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32).disasm(pe.b[o:o + end - va], va)):
        if n >= limit or x.mnemonic == 'int3':                       # int3: the filling after the last instruction
            break
        yield x


def usage(p):
    """What a global of the code stands for: 'string', 'type', 'method' or 'field' and its name (None: something else)."""
    o = pe.va2off(p)
    if o is None or p % 4 or not any(b <= p < b + len(d) for b, d in DATA):
        return None                                                  # (constants are in .rdata: an odd number there is no token)
    v = struct.unpack_from('<I', pe.b, o)[0]
    kind, idx = v >> 29, (v & 0x1FFFFFFE) >> 1
    if not v & 1:
        return None
    if kind == 5:
        if not hasattr(S, '_lits'):
            S._lits = m.string_literals()
        return ('string', repr(S._lits[idx][:160])) if idx < len(S._lits) else None
    if kind in (1, 2):
        try:
            return 'type', type_name(idx)
        except (IndexError, TypeError, struct.error):
            return None
    if kind == 3:
        return ('method', method(idx)) if idx < len(m.methods) else None
    if kind == 6:
        return 'method', method_ref(idx)
    return None


def method_ref(idx):
    """A generic method or a method of a generic class: Il2CppMethodSpec {method, class arguments, method arguments}."""
    from il2types import MR
    if idx >= MR['methodSpecsCount']:
        return '?'
    mi, ci, gi = struct.unpack_from('<iii', pe.b, pe.va2off(MR['methodSpecs']) + 12 * idx)
    return method(mi) + ''.join('<%s>' % inst(i) for i in (ci, gi) if i >= 0)


def inst(i):
    from il2types import MR, _ptr_type_name
    p = struct.unpack_from('<I', pe.b, pe.va2off(MR['genericInsts']) + 4 * i)[0]
    n, argv = struct.unpack_from('<II', pe.b, pe.va2off(p))
    return ', '.join(_ptr_type_name(a, 1) for a in struct.unpack_from('<%dI' % n, pe.b, pe.va2off(argv)))


def note(x):
    """Name of what an instruction calls or loads: (kind, text) or None."""
    if x.mnemonic in ('call', 'jmp') and x.op_str.startswith('0x'):
        n = label(int(x.op_str, 16))
        return (x.mnemonic, n) if n else None
    g = re.search(r'(?:dword ptr )?\[(0x[0-9a-f]+)\]', x.op_str)
    if g:
        va = int(g.group(1), 16)
        if x.mnemonic.endswith(('ss', 'sd')) and pe.va2off(va) is not None:
            f, n = ('<d', 8) if x.mnemonic.endswith('sd') else ('<f', 4)
            return 'number', '%g' % struct.unpack_from(f, pe.b, pe.va2off(va))[0]
        return usage(va) if x.op_str.count('dword ptr') else None
    return None


ENUMS = {t['byval']: i for i, t in enumerate(m.types) if t['parent'] >= 0 and type_name(t['parent']) == 'System.Enum'}


def enum_of(x):
    """The enum whose class an instruction pushes (the first step of boxing one of its values), or None."""
    g = re.fullmatch(r'dword ptr \[(0x[0-9a-f]+)\]', x.op_str) if x.mnemonic == 'push' else None
    o = pe.va2off(int(g.group(1), 16)) if g else None
    if o is None:
        return None
    v = struct.unpack_from('<I', pe.b, o)[0]
    return ENUMS.get((v & 0x1FFFFFFE) >> 1) if v & 1 and v >> 29 in (1, 2) else None


def enum_value(ti, v):
    size = {'byte': 1, 'sbyte': 1, 'short': 2, 'ushort': 2}.get(next(tn for n, tn, _ in describe(ti) if n == 'value__'), 4)
    names = [m.fields[f]['name'] for f in m.type_fields(ti) if constant(f) is not None and (constant(f) ^ v) & ((1 << 8 * size) - 1) == 0]
    return '%s.%s' % (m.types[ti]['name'], names[0] if names else v)


def notes(va):
    """(address, (kind, text)) of what each instruction calls or loads; a boxed enum constant (the name of an event) as 'enum'."""
    regs, slots, slot, box = {}, {}, None, None
    for x in insns(va):
        n = note(x)
        if n:
            yield x.address, n
        dst, _, src = x.op_str.partition(', ')
        place = re.fullmatch(r'(?:dword|word|byte) ptr \[((?:ebp|esp) [-+] \w+)\]', dst)
        value = int(src, 0) if re.fullmatch(r'-?(0x[0-9a-f]+|\d+)', src) else regs.get(src)
        if x.mnemonic == 'mov' and place:
            slots[place.group(1)] = value
        elif x.mnemonic == 'mov':
            regs[dst] = value
        elif x.mnemonic == 'xor' and dst == src:
            regs[dst] = 0
        elif x.mnemonic == 'lea':
            slot = src.strip('[]')
            regs.pop(dst, None)
        elif x.mnemonic not in ('push', 'cmp', 'test', 'call'):
            regs.pop(dst, None)
        if enum_of(x) is not None:
            box = enum_of(x), slot
        elif x.mnemonic == 'call':
            if box and slots.get(box[1]) is not None:
                yield x.address, ('enum', enum_value(box[0], slots[box[1]]))
            box = None
            for k in ('eax', 'ecx', 'edx'):
                regs.pop(k, None)


def owner_class(idx):
    """Index of the class behind a type (a generic one: of its definition), or None for numbers, structs and arrays."""
    data, t, _ = il2cpp_type(idx)
    if t == 0x15:
        data, t = struct.unpack_from('<II', pe.b, pe.va2off(struct.unpack_from('<I', pe.b, pe.va2off(data))[0]))
        t = t >> 16 & 0xFF
    return data if t == 0x12 else None


def field_at(ti, off, static):
    """(Class.field, type index) at an offset of an object, or of the static fields of a class; None if unknown."""
    while ti is not None:
        for fi, o in zip(m.type_fields(ti), field_offsets(ti) or ()):
            f = m.fields[fi]
            attrs = il2cpp_type(f['typeIndex'])[2]
            if o == off and bool(attrs & 0x10) == static and not attrs & 0x40:       # 0x10 static, 0x40 const
                return m.types[ti]['name'] + '.' + re.sub(r'^<(.+)>k__BackingField$', r'\1', f['name']), f['typeIndex']
        parent = m.types[ti]['parent']
        ti = owner_class(parent) if parent >= 0 and not static else None
    return None


def fields(va, mi=None):
    """{address: 'Class.field'} for the field accesses of a method. A hint: registers are followed from top to bottom, not along jumps."""
    known, names, generic, made = {}, {}, None, None
    if mi is not None:                                               # the arguments
        x = m.methods[mi]
        args = [m.params[k]['typeIndex'] for k in range(x['pstart'], x['pstart'] + x['pcount'])]
        args = [('object', c) for c in map(owner_class, args)] if x['flags'] & 0x10 else \
            [('object', x['type'])] + [('object', c) for c in map(owner_class, args)]
        known = {'[ebp + %s]' % (hex(8 + 4 * k) if k > 0 else '8'): v for k, v in enumerate(args) if v[1] is not None}

    def read(place):
        """What a memory operand holds, and the name of the field."""
        if place in known:
            return known[place], None
        g = re.fullmatch(r'\[0x([0-9a-f]+)\]', place)
        u = usage(int(g.group(1), 16)) if g else None
        if u and u[0] == 'type':
            v = struct.unpack_from('<I', pe.b, pe.va2off(int(g.group(1), 16)))[0]
            c = owner_class((v & 0x1FFFFFFE) >> 1)
            return ('class', c) if c is not None else None, None
        g = re.fullmatch(r'\[(e\w\w)(?: \+ (0x[0-9a-f]+|\d+))?\]', place)
        kind, c = known.get(g.group(1), (None, None)) if g else (None, None)
        off = int(g.group(2) or '0', 0) if g else 0
        if kind == 'class':
            return ('static', c) if off == 0x5C else None, None
        f = field_at(c, off, kind == 'static') if kind else None
        if not f:
            return None, None
        c = owner_class(f[1])
        return ('object', c) if c is not None else None, f[0]

    for x in insns(va):
        places = re.findall(r'\[[^\]]+\]', x.op_str)
        value, name = read(places[0]) if places and x.mnemonic != 'lea' else (None, None)
        if name:
            names[x.address] = name
        dst, _, src = x.op_str.partition(', ')
        if x.mnemonic == 'push':
            u = note(x)
            generic = u[1] if u and u[0] == 'method' else generic
            made = value[1] if value and value[0] == 'class' else made
        elif x.mnemonic == 'call':
            for r in ('eax', 'ecx', 'edx'):
                known.pop(r, None)
            ms = AT.get(int(x.op_str, 16)) if x.op_str.startswith('0x') else None
            g = re.search(r'\.(?:GetComponent|AddComponent|GetParent)<([\w.]+)>$', generic or '')
            c = (types(g.group(1)) or [None])[0] if g else owner_class(m.methods[ms[0]]['ret']) if ms and len(ms) == 1 else \
                made if not ms else None                             # an unnamed helper that gets a class: new or a cast
            if c is not None:
                known['eax'] = 'object', c
            generic = made = None
        elif x.mnemonic == 'mov':
            to = dst.replace('dword ptr ', '')
            if '[' not in src:
                value = known.get(src)
            if to.startswith('[') and not to.startswith('[ebp'):
                continue                                             # a field: its type is known
            known.pop(to, None)
            if value:
                known[to] = value
        elif dst in known and x.mnemonic not in ('cmp', 'test'):
            del known[dst]
    return names


def plain(code):
    """The instructions without what IL2CPP adds everywhere: metadata setup, class initialisation, null checks, the stack frame."""
    at, skip, saved = {x.address: k for k, x in enumerate(code)}, set(), {'ebp', 'ebx', 'esi', 'edi'}
    for k, x in enumerate(code[:-1]):
        jump = next((j for j in range(k + 1, min(k + 9, len(code))) if code[j].mnemonic in ('je', 'jne')), None)
        end = at.get(int(code[jump].op_str, 16)) if jump else None
        g = re.fullmatch(r'byte ptr \[(0x\w+)\], 0', x.op_str) if x.mnemonic == 'cmp' and jump and code[jump].mnemonic == 'jne' else None
        done = g and next((i for i in range(jump, len(code)) if code[i].op_str == 'byte ptr [%s], 1' % g.group(1)), None)
        if done and all(c.mnemonic in ('push', 'call', 'add', 'mov') for c in code[jump + 1:done]):
            skip |= {k, *range(jump, done + 1)}
        elif x.mnemonic == 'cmp' and re.fullmatch(r'dword ptr \[e\w\w \+ 0x74\], 0', x.op_str) and end and jump == k + 1 and k < end < k + 10:
            skip |= set(range(k, end))
        elif x.mnemonic == 'test' and jump == k + 1 and end and end > k and code[jump].mnemonic == 'je' and code[end].mnemonic == 'call' \
                and not note(code[end]) and code[end - 1].mnemonic in ('ret', 'call', 'jmp'):
            skip |= {k, jump}
        if x.mnemonic == 'push' and x.op_str in saved:               # the first push of each saves a register, later ones are arguments
            saved.discard(x.op_str)
            skip.add(k)
    return [x for k, x in enumerate(code) if k not in skip and not
            re.match(r'pop e|(add|sub) esp, |mov (ebp, esp|esp, ebp)$', x.mnemonic + ' ' + x.op_str)]


def number_in(x):
    """The numbers in one instruction: immediates (also read as float), offsets added to a register, and constants it reads."""
    out = set()
    for h in re.findall(r'(?:^|, )(-?(?:0x)?[0-9a-f]+)$', x.op_str) if x.mnemonic[0] != 'j' and x.mnemonic not in ('call', 'ret') else ():
        v = int(h, 0)
        out |= {v, v - (1 << 32)} if v >> 31 == 1 else {v}
        if 0x38000000 <= v & 0x7FFFFFFF < 0x4F000000:
            out.add(struct.unpack('<f', struct.pack('<I', v & 0xFFFFFFFF))[0])
    g = re.search(r'ptr \[(0x[0-9a-f]+)\]', x.op_str)
    size = 'd' if x.mnemonic.endswith('sd') else 'f' if x.mnemonic.endswith('ss') else None
    o = pe.va2off(int(g.group(1), 16)) if g and size else None
    if o is not None:
        v = struct.unpack_from('<' + size, pe.b, o)[0]
        if v == v and abs(v) < 1e30:
            out.add(v)
    return out


def same(a, b):
    return abs(a - b) <= 1e-6 * max(abs(a), abs(b))                  # a float keeps about seven digits


def number_places(value):
    """Addresses of code that may contain a number: its bytes, or a reference to its place in the read-only data."""
    small, big = struct.pack('<f', value), struct.pack('<d', value)
    want = [small]
    if value == int(value) and -1 << 31 <= value < 1 << 32:
        want.append(struct.pack('<I', int(value) & 0xFFFFFFFF))
    for s in pe.sections:
        base, d = pe.base + s['va'], pe.b[s['roff']:s['roff'] + s['rsize']]
        if s['name'] == '.rdata':
            for b in (small, big):
                want += [struct.pack('<I', base + x.start()) for x in re.finditer(b'(?s)' + re.escape(b), d) if x.start() % 4 == 0]
    for base, code in CODE:
        for x in re.finditer(b'(?s)' + b'|'.join(map(re.escape, want)), code):
            yield base + x.start()


def outline(va):
    last = None
    for a, n in notes(va):
        if n != last:
            yield a, n
            last = n


def code_refs(va):
    """Addresses of the code that contain this absolute address."""
    pat = struct.pack('<I', va)
    for base, code in CODE:
        i = code.find(pat)
        while i >= 0:
            yield base + i
            i = code.find(pat, i + 1)


def calls_to(va):
    """Addresses of direct calls and jumps to va."""
    for base, code in CODE:
        for op in (b'\xe8', b'\xe9'):
            i = code.find(op)
            while 0 <= i <= len(code) - 5:
                if base + i + 5 + struct.unpack_from('<i', code, i + 1)[0] == va:
                    yield base + i
                i = code.find(op, i + 1)


def token_globals(match):
    """Globals whose metadata token fulfils match(kind, index)."""
    for base, d in DATA:
        for i, (v,) in enumerate(struct.iter_unpack('<I', d[:len(d) // 4 * 4])):
            if v & 1 and match(v >> 29, (v & 0x1FFFFFFE) >> 1):
                yield base + 4 * i


def users(globals_):
    return sorted({label(owner(a)) for g in globals_ for a in code_refs(g)})


def uses_of(tis):
    want = {m.types[ti]['byval'] for ti in tis}
    return users(token_globals(lambda k, i: k in (1, 2) and i in want))


def callers_of(mi):
    out = {label(owner(a)) for a in calls_to(S.method_addr[mi])}
    return sorted(out), users(token_globals(lambda k, i: k == 3 and i == mi or k == 6 and method_ref(i) == method(mi)))


def machine(mi):
    """The state machine class of an async method or an iterator: its code is in MoveNext."""
    x = m.methods[mi]
    t = m.types[x['type']]
    pre = '<%s>d__' % x['name']
    return [n for n in m.nested[t['nestedStart']:t['nestedStart'] + t['nested_count']] if m.types[n]['name'].startswith(pre)]


# ------------------------------------------------------------------ commands
def each(q):
    found = methods(q)
    if not found:
        print('   no such method; try: find %s' % q.split('.')[-1])
    return found


def each_type(q):
    found = types(q)
    if not found:
        print('   no such class; try: find %s' % q.split('.')[-1])
    return found


def c_find(q, opt):
    low, top = q.lower(), int(opt.get('max', 60))
    rows = [cls(i) for i in range(len(m.types)) if low in cls(i).lower()]
    rows += [method(mi) for mi in S.method_addr if low in m.methods[mi]['name'].lower()]
    for r in rows[:top]:
        print('  ', r)
    if len(rows) > top:
        print('   ... %d more (--max=N)' % (len(rows) - top))


def c_type(q, opt):
    for ti in each_type(q):
        t = m.types[ti]
        print('   %s : %s   (%s)' % (cls(ti), type_name(t['parent']) if t['parent'] >= 0 else '-', t['image']))
        for fi, (name, tn, off) in zip(m.type_fields(ti), describe(ti)):
            v = constant(fi)
            print('     %s %s' % (name, '= %r' % (v,) if v is not None else ': %s%s' % (tn, ' @%#x' % off if off and off > 0 else '')))
        for mi in m.type_methods(ti):
            print('     ' + signature(mi))


def c_outline(q, opt):
    for mi in each(q):
        for i in [mi] + [k for n in machine(mi) for k in m.type_methods(n) if m.methods[k]['name'] == 'MoveNext']:
            print('  ', method(i), signature(i))
            for a, (kind, text) in outline(S.method_addr[i]) if S.method_addr.get(i) else ():
                print('     %08x %-6s %s' % (a, kind, text))


def c_asm(q, opt, short=False):
    start, top = int(opt.get('from', '0'), 16), int(opt.get('max', 400))
    for mi in each(q):
        print('  ', method(mi), signature(mi))
        va = S.method_addr.get(mi)
        code, field = (list(insns(va)), fields(va, mi)) if va else ([], {})
        code = [x for x in (plain(code) if short else code) if x.address >= start]
        for x in code[:top]:
            t = note(x)
            print(('     %08x %-7s %-36s %s' % (x.address, x.mnemonic, x.op_str.replace('dword ptr ', '') if short else x.op_str,
                                               ' '.join(t) if t else field.get(x.address, ''))).rstrip())
        if len(code) > top:
            print('     ... more: --from=%x' % code[top].address)


def c_code(q, opt):
    c_asm(q, opt, True)


def c_callers(q, opt):
    for mi in each(q):
        print('  ', signature(mi))
        if not S.method_addr.get(mi):
            continue
        direct, refs = callers_of(mi)
        print('     called by: ' + (', '.join(direct) or 'nobody directly (inlined, virtual, a delegate, or dead)'))
        if refs:
            print('     address taken by: ' + ', '.join(refs))


def c_uses(q, opt):
    for ti in each_type(q):
        print('  ', cls(ti))
        for u in uses_of([ti]):
            print('     ' + u)


def c_string(q, opt):
    lits = m.string_literals()
    hits = [i for i, s in enumerate(lits) if q.lower() in s.lower()]
    for i in hits[:int(opt.get('max', 60))]:
        print('   %r: %s' % (lits[i][:120], ', '.join(users(token_globals(lambda k, j: k == 5 and j == i))) or '-'))
    if not hits:
        print('   no literal (the text may come from the localization: search its key)')


def c_number(q, opt):
    value, part, top = float(q.replace(',', '')), opt.get('in', '').lower(), int(opt.get('max', 60))
    if abs(value) < 128 and value == int(value) and not part:
        sys.exit('   too common: add --in=<part of a class name>')
    game = {i for i, t in enumerate(m.types) if t['image'] == 'Assembly-CSharp.dll' and (cls(i).startswith('DarkOrbit.') or '.' not in cls(i))
            and part in cls(i).lower()}
    for ti in sorted(game, key=cls):
        for fi in m.type_fields(ti):
            v = constant(fi)
            if type(v) in (int, float) and same(v, value):
                print('   constant %s.%s' % (cls(ti), m.fields[fi]['name']))
    starts = [a for a, ms in AT.items() if m.methods[ms[0]]['type'] in game] if part else \
        {a for a in map(owner, number_places(value)) if a and m.methods[AT[a][0]]['type'] in game}
    hits = []
    for a in sorted(starts, key=label):
        found = [x for x in insns(a) if any(same(v, value) for v in number_in(x))]
        if found:
            hits.append('%s: %08x %s %s' % (label(a), found[0].address, found[0].mnemonic, found[0].op_str.replace('dword ptr ', ''))
                        + (', and %d more' % (len(found) - 1) if len(found) > 1 else ''))
    for h in hits[:top]:
        print('   ' + h)
    if len(hits) > top:
        print('   ... %d more (--max=N)' % (len(hits) - top))


def c_at(q, opt):
    a = int(q.split('+')[-1], 16)
    a += pe.base if a < pe.base else 0
    o = owner(a)
    if o is None:
        print('   %08x: before the first method (a helper of the IL2CPP runtime)' % a)
        return
    print('   %08x (rva %x) is %s + %#x' % (a, a - pe.base, label(o), a - o))
    for mi in AT[o][1:int(opt.get('max', 10))]:
        print('     also ' + method(mi))


COMMANDS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('c_')}


def main(args):
    opt = dict(a[2:].partition('=')[::2] for a in args if a.startswith('--'))
    words = [a for a in args if not a.startswith('--')] + ['+']
    ask = []
    for w in words:
        if w != '+':
            ask.append(w)
            continue
        if len(ask) != 2 or ask[0] not in COMMANDS:
            sys.exit(__doc__)
        print('== ' + ' '.join(ask))
        COMMANDS[ask[0]](ask[1], opt)
        ask = []


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        main(sys.argv[1:])
    except BrokenPipeError:                                          # ... | head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
