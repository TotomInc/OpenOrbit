"""docs/reverse-engineering belongs to one client version: a client update has to update it too, and its links and lists stay usable."""
import glob
import importlib.util
import os
import re
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, 'docs', 'reverse-engineering')
MARKED = 'README.md', 'client-map.md', 'built-in-values.md', 'messages.md', 'windows.md'


def read(*path):
    with open(os.path.join(*path), encoding='utf8') as f:
        return f.read()


def docs_check():
    spec = importlib.util.spec_from_file_location('docs_check', os.path.join(ROOT, 'tools', 'il2cpp', 'docs_check.py'))
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    return check


class ReverseEngineeringDocs(unittest.TestCase):
    def test_checked_against_the_supported_client(self):
        supported = re.search(r"(?m)^SUPPORTED = '([\d.]+)'", read(ROOT, 'server', 'panel', 'client.py')).group(1)
        for name in MARKED:
            self.assertEqual(re.findall(r'Checked against client \*\*([\d.]+)\*\*', read(DOCS, name)), [supported],
                             '%s: run tools/il2cpp/docs_check.py with the new client, correct the documents, then set the version '
                             '("After a client update" in docs/reverse-engineering/README.md)' % name)

    def test_every_built_in_value_names_its_code(self):
        check = docs_check()
        text = read(DOCS, 'built-in-values.md')
        rows = [r for r in re.findall(r'(?m)^\|.*\|$', text) if check.bold_numbers(r)]
        self.assertGreater(len(rows), 60)
        for row in rows:
            self.assertTrue(check.names_in(row), 'no class for the number, so docs_check.py cannot check it: ' + row)

    def test_a_wrong_built_in_value_is_found(self):
        check = docs_check()
        self.assertEqual(check.bold_numbers('| **1,500** and **0.05**, not 7 |'), [1500, 0.05])
        self.assertIn(('Foe', '.ctor'), check.names_in('`Foe..ctor`'))
        client = types.SimpleNamespace(same=lambda a, b: a == b)
        with mock.patch.object(check, 'numbers_of', lambda Q, c, x: {1500, -13100} if (c, x) == ('Clan', 'Join') else set()):
            self.assertEqual(check.wrong_values(client, '| Fee | **1,500** | `Clan.Join` |\n| Height | **13,100** | `Clan.Join` |\n'
                                                        '| Tag | **4** | `Clan.Join` |\n| Name | **1,500** | `Clan.Name` |\n'), ['Tag: 4', 'Name: 1500'])

    def test_links_lead_somewhere(self):
        for path in glob.glob(os.path.join(DOCS, '*.md')):
            for link in re.findall(r'\]\(([^)#]+)\)', read(path)):
                if not link.startswith('http'):
                    self.assertTrue(os.path.exists(os.path.join(DOCS, link)), '%s: %s' % (os.path.basename(path), link))

    def test_skills_lead_to_the_documents(self):
        self.assertIn('docs/reverse-engineering/', read(ROOT, '.claude', 'skills', 'reverse-engineer', 'SKILL.md'))
        self.assertIn('tools/il2cpp/docs_check.py', read(ROOT, '.claude', 'skills', 'update-game-version', 'SKILL.md'))

    def test_the_check_reads_the_message_lists(self):
        check = docs_check()
        text = read(DOCS, 'messages.md')
        empty, none, never = check.listed(text)
        for names, stated in ((empty, r'is empty\*\* \((\d+)'), (none, r'another message\*\* \((\d+)'), (never, r'\((\d+) of \d+ request')):
            self.assertEqual(len(names), int(re.search(stated, text).group(1)))
        self.assertFalse(empty & none)


if __name__ == '__main__':
    unittest.main()
