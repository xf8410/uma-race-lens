import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import ask
import catalog
from test_lens import ROOT


class Selection(unittest.TestCase):
    def test_confirm(self):
        skills = {str(i): dict(skillName='A', rarity=i, groupId=i, gradeValue=1,
                               groupRate=1, iconId=1) for i in (1, 2)}
        data = dict(courses={'1': {}}, course_data={}, skills=skills)

        def q(**kw):
            return ask.query(data, {}, '1', 9, **kw)

        self.assertEqual(q(text='Ａ')['status'], 'confirm_id')
        self.assertEqual(q(text='B')['status'], 'not_found')
        with self.assertRaises(ValueError):
            q(text='A', confirm='3')
        with patch('ask.from_crop', return_value=['A']):
            row = q(crop='dummy', font='dummy')
            self.assertEqual([x['id'] for x in row['options']], ['1', '2'])
            self.assertNotIn('analysis', row)
            del data['skills']['2']
            self.assertEqual(q(crop='dummy', font='dummy')['status'], 'confirm_id')


@unittest.skipUnless((ROOT / 'utools_courses_20260911.json').exists(), 'requires snapshots')
class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = ask.lens.load(ROOT)
        cls.third = ask.check.courses(ROOT)

    def q(self, course='10602', **kw):
        return ask.query(self.data, self.third, course, 9, **kw)

    def test_text(self):
        self.assertEqual(self.q(text='余裕綽々', style=2), self.q(text='200561', style=2))
        self.assertEqual(self.q(text='200561', style=3)['status'], 'not_applicable')
        self.assertEqual(self.q(text='200561')['status'], 'undetermined')
        row = self.q(text='シューティングスター')
        self.assertEqual({x['id'] for x in row['options']}, {'100011', '900011'})
        self.assertEqual(row['status'], 'confirm_id')

    def test_courses(self):
        row = self.q(text='200681', course='11619')
        self.assertEqual(row['status'], 'undetermined')
        self.assertEqual(set(row['analysis']['blocked']), {'missing_primary', 'phase'})
        self.assertEqual(self.q(text='200681', course='10613')['analysis']['blocked'], ['corners'])
        with self.assertRaises(ValueError):
            self.q(text='200681', course='0')

    def test_exclusions(self):
        for sid in ('200013', '200433', '1100011', '300041'):
            with patch('check.compare', side_effect=AssertionError):
                self.assertEqual(self.q(text=sid)['status'], 'excluded')
                self.assertIn('blocked', ask.check.inspect(self.data, self.third, sid, '10602'))
                self.assertIn('blocked', ask.lens.report(self.data, sid, '10602', 9))
        self.assertNotIn('200013', str(self.q(text='200011')))
        self.assertNotIn('200013', str(ask.lens.search(self.data, 'rotation==1')))
        self.assertNotEqual(self.q(text='100201')['status'], 'excluded')

    @unittest.skipUnless(all((ROOT / (k + '.json')).exists() for k in catalog.FILES), 'requires catalog')
    def test_catalog(self):
        items = catalog.load(ROOT, self.data)
        stats = catalog.summary(items)
        self.assertEqual((stats['named'], stats['excluded'], stats['classified']), (2248, 64, 2184))
        self.assertEqual(stats['circles'], {'单圈': 69, '双圈': 65})
        def get(sid):
            return catalog.profile(items[sid])
        def first(sid):
            return get(sid)['branches'][0]
        self.assertEqual([get(k)['kind'] for k in ('100011', '900011')], ['固有', '继承固有'])
        self.assertEqual([first(k)['duration'] for k in ('100011', '900011')], [6, 3.6])
        self.assertEqual([first(k)['effects'][0]['base'] for k in ('200011', '200012')], [60, 40])
        self.assertEqual([e['type'] for e in first('100011')['effects']], ['speedWithDecel', 'acceleration'])
        self.assertEqual(first('200561')['effects'][0]['base'], 5.5)
        self.assertEqual(first('200851')['effects'][0]['base'], -0.15)
        self.assertIn('泥地', str(first('100431')['conditions']))
        self.assertIn('先行', str(first('200561')['conditions']))
        self.assertIn('catalog_effect_or_time', get('910301')['effect_check']['differences'])
        self.assertNotIn('base', first('210282')['effects'][0])
        self.assertEqual(self.q(items=items, text='はらぺこ大将')['status'], 'catalog_only')
        self.assertEqual(self.q(items=items, text='ゲート難')['status'], 'excluded')
        self.assertEqual(self.q(items=items, text='200681')['status'], 'candidate')

    def test_image(self):
        try:
            import names
        except ImportError:
            self.skipTest('requires Pillow')
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.q(crop=Path(__file__), font='dummy')
        fonts = [Path(f'/system/fonts/Noto{x}CJK-Regular.ttc') for x in ('Sans', 'Serif')]
        if not all(f.exists() for f in fonts):
            self.skipTest('requires Android CJK fonts')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sample.png'
            names.render('マイルの支配者', names.ImageFont.truetype(str(fonts[1]), 25)).save(path)
            args = dict(crop=path, font=fonts[0], hint='マイル')
            row = self.q(**args)
            self.assertEqual(row['status'], 'confirm_id')
            self.assertNotIn(str(path), str(row))
            self.assertEqual(row['options'][0]['id'], '200681')
            result = self.q(**args, confirm='200681')
            self.assertEqual(result['analysis'], self.q(text='200681')['analysis'])
            self.assertEqual(result['analysis']['candidate_m'], [[133.333, 266.667]])
            self.assertIsNone(result['activation_observed'])
            names.Image.new('L', (20, 10), 0).save(path)
            with self.assertRaises(ValueError):
                self.q(**args)
