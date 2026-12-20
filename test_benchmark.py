import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    import benchmark
    from PIL import Image
except ModuleNotFoundError as exc:
    if exc.name != 'PIL':
        raise
    benchmark = None


@unittest.skipUnless(benchmark, 'requires Pillow')
class Benchmark(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.labels = self.root / 'labels.jsonl'
        self.im = Image.new('L', (8, 8), 0)
        self.im.save(self.root / 'a.png')

    def samples(self, *files):
        self.labels.write_text(''.join(json.dumps(dict(crop=f, name='private')) + '\n'
                                      for f in files), encoding='utf-8')
        return list(benchmark.private_samples(self.labels, self.repo))

    def test_denominator_and_privacy(self):
        samples = self.samples('a.png')
        samples.extend([('unknown', self.im), ('private', Image.new('L', (8, 8), 255))])
        result = benchmark.score({'private': benchmark.names.features(self.im)}, samples)
        self.assertEqual(result, dict(total=3, top1=1, top3=1, blank=1, outside_vocabulary=1))
        self.assertEqual(benchmark.score({'private': benchmark.names.features(self.im)},
                                         reversed(samples)), result)

    def test_invalid_inputs(self):
        self.im.save(self.repo / 'b.png')
        self.im.save(self.root / 'copy.png')
        for paths in [('repo/b.png',), ('a.png', 'copy.png')]:
            with self.assertRaises(ValueError):
                self.samples(*paths)
        with self.assertRaises(ValueError):
            benchmark.score({}, [])
