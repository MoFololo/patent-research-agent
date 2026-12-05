"""Search channels run at the same time but are recorded in plan order."""
from pathlib import Path
import tempfile
import threading
import time
import unittest

from patent_agent.online import run_online
from patent_agent.online_options import OnlineOptions
from patent_agent.online_sources import PublicDocument
from patent_agent.task_control import parallel


class SlowSource:
    kind = 'paper'

    def __init__(self, name, delay):
        self.name, self.delay, self.active, self.peak = name, delay, 0, 0

    def search(self, query, limit=5, **_):
        time.sleep(self.delay)
        doc = PublicDocument('paper', self.name, f'{self.name}-{query}', f'https://example.org/{self.name}/{query}',
                             f'{query} from {self.name}', '', '', '2026-01-01T00:00:00+00:00',
                             f'Text about {query} with enough words to rank.', 'abstract', [])
        return [doc], {'source': self.name, 'kind': self.kind, 'status': 'ok', 'returned': 1, 'error': None, 'next_cursor': None}

    def fetch(self, document):
        return document


class ParallelChannelTests(unittest.TestCase):
    def setUp(self):
        (Path.cwd() / 'artifacts').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / 'artifacts')
        self.addCleanup(self.tmp.cleanup)

    def test_channels_overlap_and_keep_plan_order(self):
        slow, fast = SlowSource('A', 0.3), SlowSource('B', 0.3)
        options = OnlineOptions(queries=['alpha', 'beta'], sources=['europe_pmc', 'europe_pat'], fetch_originals=False)
        started = time.monotonic()
        report = run_online(query='alpha; beta', public_query=True, root=Path(self.tmp.name), sources=[slow, fast],
                            options=options, generator=None)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 1.0)  # sequential searching alone would take 1.2 s
        order = [(s['query_id'], s['source']) for s in report['searches']]
        self.assertEqual(order, [(order[0][0], 'A'), (order[0][0], 'B'), (order[2][0], 'A'), (order[2][0], 'B')])
        self.assertNotEqual(order[0][0], order[2][0])

    def test_parallel_helper_keeps_order_and_raises(self):
        self.assertEqual(parallel(lambda x: x * 2, [3, 1, 2], workers=3), [6, 2, 4])
        def boom(x):
            if x == 2:
                raise ValueError('x')
            return x
        with self.assertRaises(ValueError):
            parallel(boom, [1, 2, 3], workers=2)

    def test_parallel_helper_runs_concurrently(self):
        barrier = threading.Barrier(3, timeout=2)
        self.assertEqual(parallel(lambda x: (barrier.wait(), x)[1], [1, 2, 3], workers=3), [1, 2, 3])


if __name__ == '__main__':
    unittest.main()
