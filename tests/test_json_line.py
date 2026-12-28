from codecs import BOM_UTF8
from copy import deepcopy
import json
import unittest

from pi_retcon.json_line import rewrite_object


class RewriteObjectTest(unittest.TestCase):
    def test_compacts_object_without_converting_numbers(self):
        original = b' { "n": -0, "big": 9007199254740993, "nested": { "n": [1E+003, 1.2300e-04, -0.0, 1e9999] } } '
        expected = b'{"n":-0,"big":9007199254740993,"nested":{"n":[1E+003,1.2300e-04,-0.0,1e9999]}}'
        self.assertEqual(rewrite_object(original), expected)
        huge = b'{"n":' + b'9' * 5000 + b'}'
        self.assertEqual(rewrite_object(huge), huge)

    def test_updates_and_drops_only_named_top_level_members(self):
        original = b'{"id":"old", "nested": { "id": -0, "remove": [true,null] }, "remove": 3, "keep": 1.0}'
        updates = {'id': 'new', 'added': {'list': [False, '填']}}
        drop = ('remove', 'absent')
        before = deepcopy(updates)
        expected = br'{"id":"new","nested":{"id":-0,"remove":[true,null]},"keep":1.0,"added":{"list":[false,"\u586b"]}}'
        self.assertEqual(rewrite_object(original, updates=updates, drop=drop), expected)
        self.assertEqual(updates, before)
        self.assertEqual(drop, ('remove', 'absent'))
        self.assertEqual(rewrite_object(original), b'{"id":"old","nested":{"id":-0,"remove":[true,null]},"remove":3,"keep":1.0}')

    def test_preserves_duplicates_updates_last_effective_key_and_drops_all_matches(self):
        original = br'{"id":-0,"nested":{"id":1E-03},"i\u0064":9007199254740993,"x":0,"\u0078":2}'
        self.assertEqual(rewrite_object(original), original)
        rewritten = rewrite_object(original, updates={'id': 5}, drop=('x',))
        self.assertEqual(rewritten, br'{"id":-0,"nested":{"id":1E-03},"i\u0064":5}')
        self.assertEqual(json.loads(rewritten)['id'], 5)
        self.assertEqual(rewrite_object(b'{"x":1,"x":2}', drop=('x',)), b'{}')

    def test_preserves_framing_and_existing_string_escapes(self):
        original = r' { "文" : "空 白\"\\\r\n\u0041\/😀", "data" : [ "\u0000", "\t" ] } '.encode('utf-8')
        expected = br'{"\u6587":"\u7a7a \u767d\"\\\r\n\u0041\/\ud83d\ude00","data":["\u0000","\t"]}'
        for bom in (b'', BOM_UTF8):
            for newline in (b'', b'\n', b'\r\n'):
                with self.subTest(bom=bom, newline=newline):
                    rewritten = rewrite_object(bom + original + newline)
                    self.assertEqual(rewritten, bom + expected + newline)
                    self.assertEqual(json.loads(rewritten), json.loads(original))

    def test_valid_draft_replaces_invalid_payload_and_uses_original_framing(self):
        original = BOM_UTF8 + b'{invalid \xff\r\n'
        draft = ' \n{\r\n "n": -0, "note": [2.00e+4], "state": 1\n}\n'
        self.assertEqual(rewrite_object(original, draft, updates={'state': None}, drop=('n',)),
                         BOM_UTF8 + b'{"note":[2.00e+4],"state":null}\r\n')
        self.assertEqual(rewrite_object(b'{"original":1}', ' {\n} \r\n'), b'{}')

    def test_adds_fields_to_empty_object_in_update_order(self):
        self.assertEqual(rewrite_object(b' { }\n', updates={'z': True, 'a"': 'x'}),
                         br'{"z":true,"a\"":"x"}' + b'\n')

    def test_rejects_invalid_original_json_even_if_the_bad_field_would_be_dropped(self):
        originals = (b'', b'[]', b'null', b'{,}', b'{"a" 1}', b'{"a":1,}', b'{"a":1 "b":2}',
                     b'{"a":[1,]}', b'{"a":01}', b'{"a":NaN}', b'{"a":[Infinity, -Infinity]}',
                     b'{"a":"line\nbreak"}', b'{"a":"\\q"}', b'{"a":"\xff"}', b'{}\n{}\n', b'{}\x0b')
        for original in originals:
            with self.subTest(original=original), self.assertRaises(ValueError):
                rewrite_object(original, drop=('a',))

    def test_rejects_invalid_draft_instead_of_falling_back_to_valid_original(self):
        for draft in ('', '42', '[{}]', '{"a":1}junk', '{"a":', '{"a":"\ud800"}'):
            with self.subTest(draft=draft), self.assertRaises(ValueError):
                rewrite_object(b'{}', draft)

    def test_rejects_malformed_rewrite_arguments(self):
        for args in ({'original_line': '{}'}, {'original_line': b'{}', 'draft_text': b'{}'},
                     {'updates': [('a', 3)]}, {'updates': {1: 3}}, {'updates': {'a': object()}},
                     {'drop': 'a'}, {'drop': ['a']}, {'drop': (1,)}):
            with self.subTest(args=args), self.assertRaises(TypeError):
                rewrite_object(**{'original_line': b'{}', **args})
        with self.assertRaises(ValueError):
            rewrite_object(b'{}', updates={'a': 1}, drop=('a',))
        for value in (float('nan'), {'nested': [float('inf')]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                rewrite_object(b'{}', updates={'a': value})


if __name__ == '__main__':
    unittest.main()
