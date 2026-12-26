"""The keys of the old text protocol ("0|A|HL|...") in the client: how many parts each line needs, and which keys do nothing.

Usage (the client folder in OO_CLIENT, as for query.py; not with -I; a few seconds):
  python tools/il2cpp/legacy.py             every key
  python tools/il2cpp/legacy.py 'n|SMB'     one key, with the method (or address) that reads it
The number is that of the last part that the client reads without asking whether it is there, counted from 0: "0|n|SMB|<unit>" has the parts
0, n, SMB and <unit>, so its number is 3. With fewer parts the client throws an exception and the rest of the line is lost.
The meaning of each part is in docs/reverse-engineering/legacy-protocol.md; docs_check.py compares its tables with this list.
"""
import os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HELPERS = re.compile(r'DarkOrbit\.\w+AssemblyHelper\.(Assemble\w*|InitDelegateDict)$')
# reading parts, and what the client does after every 0|A| line: draw the own name again and tell the windows
HARMLESS = re.compile(r'DarkOrbit\.(SafeParser|UnitHelper\.Get|LogHelper|Game\.|Entity\.|UnitDataComponentSystem\.Redraw|TimeHelper|'
                      r'MapInfoComponentSystem\.GetEntity|LocalizationManager)')


def parts_in(code):
    """The highest index of an array access without a way out: "cmp [reg + 0xc], n; jbe <throw>". With "jle" first the part is optional."""
    out = 0
    for i, x in enumerate(code):
        g = re.match(r'dword ptr \[e\w\w \+ 0xc\], (0x[0-9a-f]+|\d+)$', x.op_str) if x.mnemonic == 'cmp' else None
        jump = next((y.mnemonic for y in code[i + 1:i + 6] if y.mnemonic[0] == 'j'), '') if g else ''
        if jump == 'jbe':
            out = max(out, int(g.group(1), 0))
    return out


def branch(code, start):
    """The instructions of one "case": from the key's string to the return, along the jump that is taken when the key fits."""
    at, i, out, compared, seen = {x.address: k for k, x in enumerate(code)}, start, [], None, set()
    while i < len(code) and i not in seen:
        x = code[i]
        seen.add(i)
        i += 1
        if x.mnemonic == 'call' and compared is None:                # String.Equals(key, ...)
            compared = True
        elif compared and x.mnemonic in ('je', 'jne'):               # jne: to the block of this key; je: over it
            compared = False
            i = at.get(int(x.op_str, 16), len(code)) if x.mnemonic == 'jne' else i
        elif x.mnemonic == 'jmp':
            i = at.get(int(x.op_str, 16), len(code)) if x.op_str.startswith('0x') else len(code)
        elif x.mnemonic == 'ret':
            break
        out.append(x)
    return out


def effect(Q, code, field, seen=(), also=r'$^'):
    """(number of the last part, True if something happens) of a piece of code and the Assemble... methods that it calls."""
    number, does = parts_in(code), False
    for x in code:
        kind, text = Q.note(x) or ('', '')
        name = text.split(' (')[0]
        if kind in ('call', 'jmp') and HELPERS.match(name):
            va = int(x.op_str, 16)
            if va not in seen:
                n, d = effect(Q, list(Q.insns(va)), Q.fields(va, Q.AT[va][0]), (*seen, va))
                number, does = max(number, n), does or d
        elif kind in ('call', 'jmp') and text.startswith(('DarkOrbit.', 'System.Collections.Generic.Dictionary')) \
                and not HARMLESS.match(text) and not re.search(also, name):
            does = True
        elif x.address in field and x.mnemonic == 'mov' and x.op_str.startswith('dword ptr'):
            does = True                                              # a field is written
    return number, does


def switch(Q, name, wanted, always):
    """{key: (number of the last part, True if something happens, address)} of a method that compares the key with strings.
    always: a call that every key makes, so it does not count."""
    out = {}
    for mi in Q.methods(name):
        code, field = list(Q.insns(Q.S.method_addr[mi])), Q.fields(Q.S.method_addr[mi], mi)
        for i, x in enumerate(code):
            kind, text = Q.note(x) or ('', '')
            key = text.strip("'") if kind == 'string' else ''
            if wanted(key) and key not in out:
                out[key] = *effect(Q, branch(code, i), field, also=always), '%x' % x.address
    return out


def from_client(Q):
    """{'n|SMB': (number of the last part, something happens, where)}"""
    out, handler = {}, None
    for _, (kind, text) in Q.outline(Q.S.method_addr[Q.methods('MapEventsAssemblyHelper.InitDelegateDict')[0]]):
        if kind == 'method' and '.Assemble' in text:
            handler = text
        elif kind == 'string' and handler:
            k = Q.methods(handler)[0]
            va = Q.S.method_addr[k]
            out['n|' + text.strip("'")] = *effect(Q, list(Q.insns(va)), Q.fields(va, k)), handler.split('.', 1)[1]
    no_key = {'ST', 'LD', 'RD', 'QB', 'BB'}                          # values, not keys
    for prefix, name, always in (('A|', 'SetAttributeAssemblyHelper.AssembleCommand', r'EventSystem\.Publish$'),
                                 ('LM|ST|', 'BoxCollectResponseAssemblyHelper.AssembleCommand', r'$^')):
        for key, row in switch(Q, name, lambda k: re.match(r'([A-Z]{1,7}|[cv])$', k) and k not in no_key, always).items():
            out[prefix + key] = row
    return {k: (max(number, k.count('|') + 1), does, where) for k, (number, does, where) in out.items()}


def documented(text):
    """The same from legacy-protocol.md: {'n|SMB': (number of the last part that has to be there, something happens)}"""
    out = {}
    for line in text.replace('\\|', '|').splitlines():
        for quoted in re.findall(r'`(0\|(?:A|n|LM)\|[^`]+)`', line):
            quoted = quoted.replace('<recycled or forged>', 'ST')    # QFC: a value where the others have the tab
            key = re.match(r'0\|(LM\|ST\|\w+|[An]\|\w+)', quoted)
            if not key:                                              # the pattern of a table, such as 0|A|<key>
                continue
            needed, depth = 0, 0
            for part in quoted.split('|'):
                needed += not depth and part[:1] != '['
                depth += part.count('[') - part.count(']')
            if line.startswith('| `'):
                out[key.group(1)] = max(needed - 1, out.get(key.group(1), (0,))[0] or 0), True
            else:
                out.setdefault(key.group(1), (None, False))
    return out


def differences(client, text):
    """What legacy-protocol.md says otherwise than the client."""
    doc, out = documented(text), []
    for key in sorted(client.keys() | doc.keys()):
        number, does = client.get(key, (None, None))[:2]
        if key not in client:
            out.append('0|%s: not in the client' % key)
        elif key not in doc:
            out.append('0|%s: missing' % key)
        elif does != doc[key][1]:
            out.append('0|%s: %s in the client' % (key, 'has an effect' if does else 'does nothing'))
        elif does and number != doc[key][0]:
            out.append('0|%s: the last part that has to be there is %d, not %d' % (key, number, doc[key][0]))
    return out


def main(args):
    import query as Q
    for key, (number, does, where) in sorted(from_client(Q).items()):
        if not args or key in args:
            print('0|%-34s %s%s' % (key, number if does else 'does nothing', '   ' + where if args else ''))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])
