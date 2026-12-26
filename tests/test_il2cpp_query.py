"""tools/il2cpp/query.py on a tiny made-up client: names of nested classes, merged and missing methods, calls, strings (no client needed)."""
import contextlib
import importlib.util
import io
import os
import struct
import sys
import types
import unittest
from unittest import mock

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'il2cpp')
BASE, CODE, DATA = 0x10000000, 0x1000, 0x2000
CALLER, TARGET, EMPTY = BASE + CODE, BASE + CODE + 0x20, BASE + CODE + 0x40
STRING = BASE + DATA


def code():
    """Caller: push [string]; call Target; ret.  Target: xor eax, eax; ret.  Empty: ret."""
    b = bytearray(b'\xcc' * 0x60)
    b[0:12] = b'\xff\x35' + struct.pack('<I', STRING) + b'\xe8' + struct.pack('<i', TARGET - (CALLER + 11)) + b'\xc3'
    b[0x20:0x23] = b'\x31\xc0\xc3'
    b[0x40] = 0xC3
    return bytes(b)


def fake_client():
    image = bytearray(0x3000)
    image[CODE:CODE + 0x60] = code()
    image[DATA:DATA + 4] = struct.pack('<I', 5 << 29 | 0 << 1 | 1)
    pe = types.SimpleNamespace(base=BASE, b=bytes(image), va2off=lambda va: va - BASE if 0 <= va - BASE < len(image) else None, sections=[
        {'name': 'il2cpp', 'va': CODE, 'roff': CODE, 'rsize': 0x60}, {'name': '.data', 'va': DATA, 'roff': DATA, 'rsize': 0x10}])

    def cls(name, ns='', declaring=-1, byval=0, n=0):
        return {'name': name, 'ns': ns, 'declaring': declaring, 'byval': byval, 'parent': -1, 'image': 'Game.dll', 'nestedStart': 0, 'nested_count': n}

    def meth(name, ti):
        return {'name': name, 'type': ti, 'pstart': 0, 'pcount': 0, 'ret': 0, 'flags': 0x10}
    m = mock.Mock(string_literals=lambda: ['buy_label'], field_defaults={}, params=[], nested=[1],
                  # 'declaring' of the nested class is the type index (70) of Shop, not its class index (0)
                  types=[cls('Shop', 'Game', byval=70, n=1), cls('<>c', declaring=70, byval=71), cls('Mail', 'Game', byval=72)],
                  methods=[meth('Buy', 0), meth('Price', 0), meth('Close', 0), meth('<Buy>b__0', 1), meth('Close', 2), meth('Generic', 2)])
    m.type_methods = lambda ti: [i for i, x in enumerate(m.methods) if x['type'] == ti]
    m.type_fields = lambda ti: []
    addr = {0: CALLER, 1: TARGET, 2: EMPTY, 3: EMPTY, 4: EMPTY, 5: 0}
    client = types.SimpleNamespace(pe=pe, m=m, method_addr=addr, addr2name={CALLER: 'a', TARGET: 'b', EMPTY: 'c'})
    return types.SimpleNamespace(S=client, describe=lambda ti: [], field_offsets=lambda ti: [], il2cpp_type=lambda i: (0, 0, 0), type_name=lambda i: 'void', MR={'methodSpecsCount': 0})


class Query(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('il2cpp_query_under_test', os.path.join(TOOLS, 'query.py'))
        cls.q = importlib.util.module_from_spec(spec)
        path = sys.path[:]
        try:
            with mock.patch.dict(sys.modules, {'il2types': fake_client()}):
                spec.loader.exec_module(cls.q)
        finally:
            sys.path[:] = path

    def ask(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.q.main(list(args))
        return out.getvalue()

    def test_nested_classes_carry_the_name_of_the_outer_class(self):
        self.assertIn('Game.Shop.<>c.<Buy>b__0', self.ask('find', 'Buy'))

    def test_methods_with_the_same_code_are_reported_as_merged(self):
        self.assertIn('merged: 3', self.ask('type', 'Shop'))
        self.assertEqual(self.q.label(EMPTY), 'an empty method (merged: 3)')

    def test_callers_names_the_calling_method(self):
        self.assertIn('called by: Game.Shop.Buy', self.ask('callers', 'Shop.Price'))
        self.assertIn('nobody directly', self.ask('callers', 'Mail.Close'))

    def test_string_finds_its_user(self):
        self.assertIn("'buy_label': Game.Shop.Buy", self.ask('string', 'BUY'))

    def test_a_method_without_code_is_no_error(self):
        for command in ('callers', 'outline', 'code', 'asm'):
            self.assertIn('00000000', self.ask(command, 'Mail.Generic'))

    def test_an_address_is_given_as_va_or_rva_and_may_be_before_the_first_method(self):
        self.assertIn('Game.Shop.Price + 0x1', self.ask('at', '%x' % (TARGET + 1)))
        self.assertIn('Game.Shop.Price + 0x1', self.ask('at', 'GA+%x' % (CODE + 0x21)))
        self.assertIn('before the first method', self.ask('at', 'GA+10'))

    def test_several_questions_and_unknown_names(self):
        out = self.ask('type', 'Nothing', '+', 'uses', 'Nothing', '+', 'callers', 'Shop.Nothing')
        self.assertEqual(out.count('no such class'), 2)
        self.assertIn('no such method', out)
        with self.assertRaises(SystemExit):
            self.ask('explain', 'Shop')

    @unittest.skipUnless(importlib.util.find_spec('capstone'), 'needs capstone (pip package of tools/il2cpp)')
    def test_outline_names_the_value_of_a_boxed_enum(self):
        # mov dword ptr [ebp - 4], 2; lea eax, [ebp - 4]; push eax; push [class]; call box
        body = b'\xc7\x45\xfc\x02\0\0\0' + b'\x8d\x45\xfc' + b'\x50' + b'\xff\x35' + struct.pack('<I', STRING + 4) + b'\xe8\0\0\0\0' + b'\xc3'
        image = bytearray(self.q.pe.b)
        image[CODE + 0x20:CODE + 0x20 + len(body)] = body
        image[DATA + 4:DATA + 8] = struct.pack('<I', 1 << 29 | 70 << 1 | 1)
        with mock.patch.object(self.q.pe, 'b', bytes(image)), mock.patch.object(self.q, 'ENUMS', {70: 0}), \
                mock.patch.object(self.q, 'enum_value', lambda ti, v: 'Event.%d' % v), mock.patch.object(self.q, 'type_name', lambda i: 'Event'):
            self.assertIn(('enum', 'Event.2'), [n for _, n in self.q.notes(TARGET)])

    def patched(self, body, data=b'', name='.data'):
        """The client with another body of Shop.Price, and data 0x100 after the string."""
        image = bytearray(self.q.pe.b)
        image[CODE + 0x20:CODE + 0x20 + len(body)] = body
        image[DATA + 0x100:DATA + 0x100 + len(data)] = data
        sections = self.q.pe.sections + [{'name': name, 'va': DATA + 0x100, 'roff': DATA + 0x100, 'rsize': len(data)}]
        return mock.patch.multiple(self.q.pe, b=bytes(image), sections=sections)

    @unittest.skipUnless(importlib.util.find_spec('capstone'), 'needs capstone (pip package of tools/il2cpp)')
    def test_number_finds_whole_numbers_and_floats(self):
        # cmp eax, 482; push 350.0f; mulsd xmm0, [0.12]; ret
        body = b'\x3d' + struct.pack('<I', 482) + b'\x68' + struct.pack('<f', 350) + b'\xf2\x0f\x59\x05' + struct.pack('<I', STRING + 0x100) + b'\xc3'
        with self.patched(body, struct.pack('<d', 0.12), '.rdata'):
            code = [(CALLER, self.q.pe.b[CODE:CODE + 0x60])]
            shop = [dict(t, image='Assembly-CSharp.dll', ns='DarkOrbit' if t['ns'] else '') for t in self.q.m.types]
            with mock.patch.object(self.q, 'CODE', code), mock.patch.object(self.q.m, 'types', shop), mock.patch.dict(self.q._cls, clear=True):
                for value in '482', '350', '0.12':
                    self.assertIn('DarkOrbit.Shop.Price: ', self.ask('number', value))
                self.assertNotIn('Price', self.ask('number', '483'))
                self.assertIn('Price', self.ask('number', '482', '--in=shop'))
                self.assertNotIn('Price', self.ask('number', '482', '--in=mail'))
                with self.assertRaises(SystemExit):                    # too common without a class
                    self.ask('number', '5')

    @unittest.skipUnless(importlib.util.find_spec('capstone'), 'needs capstone (pip package of tools/il2cpp)')
    def test_code_leaves_out_what_every_method_has(self):
        # push ebp; mov ebp, esp; test eax, eax; je helper; cmp eax, 482; push ebp; pop ebp; ret; helper: call; int3
        body = b'\x55\x8b\xec' + b'\x85\xc0\x74\x08' + b'\x3d' + struct.pack('<I', 482) + b'\x55\x5d\xc3' + b'\xe8\0\0\0\0'
        with self.patched(body):
            short, full = self.ask('code', 'Shop.Price'), self.ask('asm', 'Shop.Price')
        for hidden in 'mov     ebp, esp', 'test    eax, eax', 'pop     ebp':
            self.assertIn(hidden, full)
            self.assertNotIn(hidden, short)
        self.assertIn('0x1e2', short)
        self.assertEqual((full.count('push    ebp'), short.count('push    ebp')), (2, 1))     # the second push is an argument

    @unittest.skipUnless(importlib.util.find_spec('capstone'), 'needs capstone (pip package of tools/il2cpp)')
    def test_fields_are_named_through_the_registers(self):
        # Shop.Price(self): mov eax, [ebp + 8]; mov ecx, [eax + 0x10]; mov edx, [ecx + 0x14]; ret
        client, q = self.q.m, self.q
        shop, mail = dict(client.types[0]), dict(client.types[2])
        method = dict(client.methods[1], flags=0)
        fields = [{'name': '<Inbox>k__BackingField', 'typeIndex': 90}, {'name': 'count', 'typeIndex': 91}]
        with self.patched(b'\x8b\x45\x08\x8b\x48\x10\x8b\x51\x14\xc3'), \
                mock.patch.multiple(client, types=[shop, client.types[1], mail], methods=[client.methods[0], method] + client.methods[2:], fields=fields,
                                    type_fields=lambda ti: {0: [0], 2: [1]}.get(ti, [])), \
                mock.patch.object(q, 'field_offsets', lambda ti: {0: [0x10], 2: [0x14]}.get(ti)), \
                mock.patch.object(q, 'il2cpp_type', lambda i: {90: (2, 0x12, 0), 91: (0, 8, 0)}.get(i, (0, 0, 0))):
            self.assertEqual(sorted(q.fields(TARGET, 1).values()), ['Mail.count', 'Shop.Inbox'])

    @unittest.skipUnless(importlib.util.find_spec('capstone'), 'needs capstone (pip package of tools/il2cpp)')
    def test_outline_lists_strings_and_calls_in_order(self):
        out = self.ask('outline', 'Shop.Buy')
        self.assertLess(out.index("string 'buy_label'"), out.index('call   Game.Shop.Price'))


class Windows(unittest.TestCase):
    """tools/il2cpp/windows.py: from the notes of query.py to the messages and requests of a window."""
    def setUp(self):
        spec = importlib.util.spec_from_file_location('il2cpp_windows_under_test', os.path.join(TOOLS, 'windows.py'))
        self.w = importlib.util.module_from_spec(spec)
        path = sys.path[:]
        try:
            spec.loader.exec_module(self.w)
        finally:
            sys.path[:] = path

    def test_messages_and_requests_of_a_window(self):
        event, publish, listen = ('enum', 'EnumShop.Refresh'), ('call', 'DarkOrbit.EventSystem.Publish'), ('call', 'DarkOrbit.EventSystem.AddListener')
        uses = {
            'DarkOrbit.ListCommandHandler.Handle': [event, publish],
            'DarkOrbit.BuyCommandHandler.Handle': [('call', 'DarkOrbit.Hero.Update')],                     # a hub: not followed
            'DarkOrbit.Hero.Update': [('call', 'DarkOrbit.UIShopSystem.Draw')],
            'DarkOrbit.AsyncCommandHandler.Handle': [],
            'DarkOrbit.AsyncCommandHandler.<Handle>d__0.MoveNext': [('call', 'DarkOrbit.UIShopSystem.Draw')],
            'DarkOrbit.ShopRefresh.AddListener': [event, ('method', 'DarkOrbit.ShopRefresh.Run'), listen],
            'DarkOrbit.ShopRefresh.Run': [('call', 'DarkOrbit.UIShopSystem.Draw')],
            'DarkOrbit.UIShopSystem.Draw': [('call', 'DarkOrbit.UIMailSystem.Draw')],                      # ends at the first window
            'DarkOrbit.UIMailSystem.Draw': [('type', 'net.bigpoint.x.MailRequest')],
            'DarkOrbit.UIShopSystem.Click': [('call', 'DarkOrbit.ShopComponentSystem.Send')],
            'DarkOrbit.ShopComponentSystem.Send': [('type', 'net.bigpoint.x.BuyRequest')],
        }
        handlers = {k + 'Command': 'DarkOrbit.%sCommandHandler' % k for k in ('List', 'Buy', 'Async')}
        t = self.w.table(uses, handlers, {'UIShop', 'UIMail', 'UIEmpty'})
        self.assertEqual({w: (sorted(i), sorted(o)) for w, (i, o) in t.items()},
                         {'UIShop': (['AsyncCommand', 'ListCommand'], ['BuyRequest']), 'UIMail': ([], ['MailRequest'])})
        self.assertIn('-[EnumShop.Refresh]-> ShopRefresh.Run', t['UIShop'][0]['ListCommand'])
        self.assertIn('| `UIShop` | Async, List | Buy |\n', self.w.markdown(t))

    def test_the_document_has_a_place_for_the_table(self):
        with open(self.w.DOC, encoding='utf8') as f:
            before, table, after = self.w.split(f.read())
        self.assertGreater(table.count('\n'), 50)


if __name__ == '__main__':
    unittest.main()
