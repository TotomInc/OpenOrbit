"""Compares docs/reverse-engineering with a client: run it after every client update (update-game-version, step 6).

Usage (the client folder in OO_CLIENT, as for query.py; not with -I):  python tools/il2cpp/docs_check.py
Prints what the documents say and the client does not (or no longer), and the plugin targets that need a look:
  windows.md      the table (renew it with windows.py --write)
  messages.md     the lists of ignored messages, and of requests that the client never creates
  legacy-protocol.md  the keys of the old text protocol, how many parts each needs, and which do nothing (legacy.py)
  combat-effects.md  the tables of what each number draws in 2D and 3D (renew them with effects.py --write)
  built-in-values.md  the bold numbers: each has to be in the code or in a constant of a class or method named in the same table row
  every document  `Class.Member` and `...System`, `...Handler`, `...Component` names that do not exist in the client
  the plugin      targets of a patch that are missing, merged with other methods, or have no direct caller
The exit code is 1 while a document is wrong. The plugin part is only a hint: a handler never has a direct caller.
It does not read prose: check the claims in client-map.md, built-in-values.md and combat-effects.md with query.py, then set the version in "Checked against client **...**".
"""
import glob, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = os.path.join(ROOT, 'docs', 'reverse-engineering')
EXAMPLES = re.compile(r'^(UI)?(Foo|Xxx|My|Some|Namespace$|Il2CppSystem$|Config$)')     # made-up names, names from other libraries


def read(*path):
    with open(os.path.join(*path), encoding='utf8') as f:
        return f.read()


def listed(text):
    """The three lists of messages.md: messages with an empty handler, messages without one, requests that are never sent."""
    parts = re.split(r'\*\*The handler exists but is empty\*\*|\*\*No handler, and not part of another message\*\*|'
                     r'A message in these lists|## Requests the client never sends|Which method sends a request', text)
    names = [set(re.findall(r'(?m)(?:^|, )`(\w+)`(?=,|\n)', p)) for p in parts]
    return names[1], names[2], names[4]


def names_in(text):
    """(class, member or '') of the names in backticks."""
    out = set()
    for quoted in re.findall(r'`([^`\n]+)`', text):
        out |= {(c, x) for c, x in re.findall(r'(?<![\w.>])([A-Z]\w+)(?:\.(\.?\w+))?', quoted) if not EXAMPLES.match(c)}
    return out


def targets():
    """Class.Method of the patches in server/panel/plugin."""
    out = set()
    for p in glob.glob(os.path.join(ROOT, 'server', 'panel', 'plugin', '*.cs')):
        s = read(p)
        alias = dict(re.findall(r'(\w+) = typeof\(([\w.]+)\)', s))
        for t, a, n, q in re.findall(r'AccessTools\.(?:Declared)?Method\((?:typeof\(([\w.]+)\)|(\w+)),\s*(?:nameof\(([\w.]+)\)|"(\w+)")', s):
            t = t or alias.get(a, '')
            if t and '__c' not in t:                                 # closures have other names in the interop
                out.add('%s.%s' % (t, (n or q).split('.')[-1]))
    return out


def handlers(Q):
    """{message: class of the handler that the client registers for it}."""
    handler, registered = None, {}
    for _, (kind, text) in Q.outline(Q.S.method_addr[Q.methods('MessageDispatcherComponentHelper.InitHandlers')[0]]):
        if kind == 'type' and text.startswith('DarkOrbit.'):
            handler = text
        g = re.search(r'Register<(.+)>$', text)
        if g and handler:
            registered[g.group(1).split('.')[-1]] = handler
    return registered


def client_lists(Q):
    """The same three lists from the client."""
    import json
    messages = json.loads(read(ROOT, 'server', 'data', 'protocol.json'))
    short = {k.split('.')[-1] for k in messages}
    registered = handlers(Q)

    def is_empty(h):
        code = [Q.pe.b[Q.pe.va2off(Q.S.method_addr[i])] for i in Q.methods(h + '.Handle')]
        return bool(code) and all(c in (0xC2, 0xC3) for c in code)   # only a ret
    inside = {w for fields in messages.values() for _, t, _ in fields['fields'] for w in re.findall(r'\w+', t)}
    inside |= {Q.type_name(t['parent']).split('.')[-1] for t in Q.m.types if t['image'] == 'darkorbit-protocol.dll' and t['parent'] >= 0}
    dead = {k for k in short if k.endswith('Command') and k not in registered and k not in inside}

    requests = {k for k in short if k.endswith('Request')}
    token = {t['byval']: t['name'] for t in Q.m.types if t['image'] == 'darkorbit-protocol.dll' and t['name'] in requests}
    globals_ = {}
    for base, d in Q.DATA:
        for i in range(0, len(d) - 3, 4):
            v = int.from_bytes(d[i:i + 4], 'little')
            if v & 1 and v >> 29 in (1, 2) and (v & 0x1FFFFFFE) >> 1 in token:
                globals_[(base + i).to_bytes(4, 'little')] = token[(v & 0x1FFFFFFE) >> 1]
    pattern, sent = re.compile(b'|'.join(map(re.escape, globals_)), re.S), set()
    for base, code in Q.CODE:
        for x in pattern.finditer(code):
            if not Q.label(Q.owner(base + x.start())).startswith('net.bigpoint'):
                sent.add(globals_[x.group()])
    return {k for k, h in registered.items() if is_empty(h)}, dead, requests - sent


def plain(names):
    return {n[:-7] if n.endswith('Command') else n for n in names}


def unknown_names(Q, text):
    """Names in a document that the client does not have."""
    members, bad = {}, []
    for i, t in enumerate(Q.m.types):
        s = members.setdefault(t['name'], set())
        s |= {Q.m.fields[f]['name'] for f in Q.m.type_fields(i)}
        s |= {re.sub('^[gs]et_', '', Q.m.methods[k]['name']) for k in Q.m.type_methods(i)}
    for c, x in sorted(names_in(text)):
        if c not in members:
            if re.search(r'\w(System|Handler|Helper|Component|Command|Request)$', c) and not any(c in s for s in members.values()):
                bad.append(c)
        elif x and x not in members[c]:
            bad.append('%s.%s' % (c, x))
    return bad


def bold_numbers(row):
    """The numbers in bold: **1,500**, **0.05**. The sign is not compared: y is negative in the client."""
    return [float(n.replace(',', '')) for n in re.findall(r'\*\*(\d[\d,]*(?:\.\d+)?)\*\*', row)]


def numbers_of(Q, c, member):
    """The numbers in Class.Method with its lambdas and async part, or in a constant; for a class: its constants and static constructor."""
    out = set()
    for ti in Q.types(c):
        constants = {Q.m.fields[f]['name']: Q.constant(f) for f in Q.m.type_fields(ti)}
        out |= {v for n, v in constants.items() if type(v) in (int, float) and (not member or n == member)}
        t, todo = Q.m.types[ti], []
        for k in Q.m.type_methods(ti):
            if Q.m.methods[k]['name'] in (member or '.cctor', 'get_' + member):
                todo.append(k)
        for n in Q.m.nested[t['nestedStart']:t['nestedStart'] + t['nested_count']] if member else ():
            inside = Q.m.types[n]['name'].startswith('<%s>d__' % member)
            todo += [k for k in Q.m.type_methods(n) if inside or Q.m.methods[k]['name'].startswith('<%s>' % member)]
        for va in filter(None, map(Q.S.method_addr.get, todo)):
            for x in Q.insns(va):
                out |= Q.number_in(x)
    return out


def wrong_values(Q, text):
    """The table rows of built-in-values.md with a bold number that the named code does not contain."""
    bad = []
    for row in re.findall(r'(?m)^\|.*\|$', text):
        want = bold_numbers(row)
        have = set().union(*(numbers_of(Q, c, x) for c, x in names_in(row))) if want else ()
        missing = [n for n in want if not any(Q.same(n, abs(v)) for v in have)]
        if missing:
            bad.append('%s: %s' % (row.split('|')[1].strip(), ', '.join('%g' % n for n in missing)))
    return bad


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import query as Q
    wrong = 0
    titles = 'empty handler', 'no handler', 'request never sent'
    for title, doc, now in zip(titles, listed(read(DOCS, 'messages.md')), client_lists(Q)):
        doc, now = plain(doc), plain(now)
        print('messages.md, %s: %d in the client' % (title, len(now)))
        for sign, names in (('add', now - doc), ('remove', doc - now)):
            if names:
                wrong += 1
                print('   %s: %s' % (sign, ', '.join(sorted(names))))
    for p in sorted(glob.glob(os.path.join(DOCS, '*.md'))):
        text = read(p)
        if p.endswith('messages.md'):                                # its lists are compared above
            text = re.sub(r'(?s)## Sending these.*?Which method sends', '', text)
        bad = unknown_names(Q, text)
        wrong += len(bad)
        if bad:
            print('%s, not in the client: %s' % (os.path.basename(p), ', '.join(bad)))
    for row in wrong_values(Q, read(DOCS, 'built-in-values.md')):
        wrong += 1
        print('built-in-values.md, number not in the named code: ' + row)
    import legacy
    for text in legacy.differences(legacy.from_client(Q), read(DOCS, 'legacy-protocol.md')):
        wrong += 1
        print('legacy-protocol.md, ' + text)
    import effects
    if effects.split(read(DOCS, 'combat-effects.md'))[1] != effects.markdown(effects.from_client(Q)):
        wrong += 1
        print('combat-effects.md: the tables are not of this client; renew them: effects.py --write')
    import windows
    now = windows.from_client(Q)
    if windows.split(read(DOCS, 'windows.md'))[1] != windows.markdown(now):
        wrong += 1
        print('windows.md: the table is not of this client; renew it: windows.py --write')
    print('plugin targets to look at:')
    todo = {q: Q.methods(q) for q in targets()}
    called = {a: 0 for ms in todo.values() for a in (Q.S.method_addr.get(i) for i in ms) if a}
    for base, code in Q.CODE:                                        # one pass over all calls and jumps
        for x in re.finditer(b'[\xe8\xe9](?=(.{4}))', code, re.S):
            to = base + x.start() + 5 + int.from_bytes(x.group(1), 'little', signed=True)
            if to in called:
                called[to] += 1
    for q, ms in sorted(todo.items()):
        at = {Q.S.method_addr[i] for i in ms if Q.S.method_addr.get(i)}
        merged = max((len(Q.AT[a]) for a in at), default=0)
        if not at or merged > 1 or not any(called[a] for a in at):
            print('   %s: %s' % (q, 'missing' if not at else 'merged with %d others' % (merged - 1) if merged > 1 else 'no direct caller'))
    print('the documents need %d corrections' % wrong if wrong else 'the documents fit this client')
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
