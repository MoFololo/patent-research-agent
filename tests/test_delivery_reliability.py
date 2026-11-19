"""Offline failure injection and independent-process delivery acceptance."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from patent_agent import cli
from patent_agent.bm25 import bm25_top_k
from patent_agent.embedding_client import EmbeddingClientError
from patent_agent.errors import OutputError
from patent_agent.output import write_reports


class DeliveryReliabilityTest(unittest.TestCase):
    def setUp(self):
        (ROOT / 'artifacts').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / 'artifacts')
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.data = ROOT / 'data/public_patents_v2/pilot'
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch('socket.socket.connect', side_effect=AssertionError('No network')))
        self.stack.enter_context(patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('No HTTP')))

    def research_args(self, prefix='report'):
        return ['research', '--query', cli.CASES[0][1], '--data-dir', str(self.data),
                '--json-output', str(self.folder / (prefix + '.json')),
                '--markdown-output', str(self.folder / (prefix + '.md')),
                '--cache', str(self.folder / 'cache.json')]

    def invoke(self, args):
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            try:
                code = cli.main(args)
            except SystemExit as exc:
                code = exc.code
        self.assertNotIn(str(ROOT), stderr.getvalue())
        self.assertNotIn('PRIVATE_PAYLOAD', stderr.getvalue())
        return code, stderr.getvalue()

    def inject_publish_failure(self, at, callback=None):
        original = os.link
        count = 0
        def link(source, target):
            nonlocal count
            count += 1
            if count == at:
                if callback:
                    callback(Path(target))
                else:
                    raise PermissionError('PRIVATE_PAYLOAD')
            return original(source, target)
        return patch('patent_agent.output.os.link', side_effect=link)

    def test_json_published_then_markdown_failure_rolls_back_and_retry(self):
        sentinel = self.folder / 'existing.txt'
        sentinel.write_text('keep')
        with self.inject_publish_failure(2):
            code, message = self.invoke(self.research_args())
        self.assertEqual(code, 4)
        self.assertTrue(message.startswith('output:'))
        self.assertIn('permissions', message)
        self.assertEqual(list(self.folder.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_text(), 'keep')
        self.assertEqual(self.invoke(self.research_args('retry'))[0], 0)
        self.assertEqual(len(list(self.folder.glob('retry.*'))), 2)

    def test_publish_and_cleanup_failure_reports_residue_without_touching_old_files(self):
        self.assertFalse(OutputError('legacy construction').cleanup_incomplete)
        old = self.folder / 'existing.txt'
        cache = self.folder / 'cache.json'
        old.write_bytes(b'original')
        cache.write_bytes(b'reusable cache fixture')
        unlink = Path.unlink

        def deny_report_cleanup(path, *args, **kwargs):
            if path.name in ('direct.json', 'report.json'):
                raise PermissionError('PRIVATE_PAYLOAD: cannot remove private output')
            return unlink(path, *args, **kwargs)

        with patch.object(Path, 'unlink', deny_report_cleanup):
            with self.inject_publish_failure(2):
                with self.assertRaises(OutputError) as error:
                    write_reports([(self.folder / 'direct.json', '{}'),
                                   (self.folder / 'direct.md', 'complete markdown')],
                                  root=self.folder)
            self.assertTrue(error.exception.cleanup_incomplete)
            with self.inject_publish_failure(2):
                code, message = self.invoke(self.research_args())
        self.assertEqual(code, 4)
        self.assertTrue(message.startswith('output:'))
        self.assertIn('output may be incomplete', message)
        self.assertIn('inspect the output directory before retrying', message)
        self.assertEqual((self.folder / 'direct.json').read_text(), '{}')
        self.assertEqual(json.loads((self.folder / 'report.json').read_text())['verification_mode'], 'off')
        self.assertEqual(old.read_bytes(), b'original')
        self.assertEqual(cache.read_bytes(), b'reusable cache fixture')
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {'existing.txt', 'cache.json', 'direct.json', 'report.json'})
        # Injection is gone; remove only this test's residual reports. The
        # TemporaryDirectory cleanup registered in setUp also runs on assertion failure.
        (self.folder / 'direct.json').unlink()
        (self.folder / 'report.json').unlink()
        self.assertEqual(self.invoke(self.research_args('retry'))[0], 0)

    def test_demo_mid_batch_failure_rolls_back_all_cases_and_retry(self):
        args = ['demo', '--data-dir', str(self.data), '--output-prefix', str(self.folder / 'demo')]
        with self.inject_publish_failure(4):
            self.assertEqual(self.invoke(args)[0], 4)
        self.assertEqual(list(self.folder.iterdir()), [])
        args[-1] = str(self.folder / 'retry')
        self.assertEqual(self.invoke(args)[0], 0)
        self.assertEqual(len(list(self.folder.glob('retry_*'))), 6)

    def test_preexisting_output_is_untouched(self):
        old = self.folder / 'report.md'
        old.write_bytes(b'original')
        self.assertEqual(self.invoke(self.research_args())[0], 4)
        self.assertEqual(old.read_bytes(), b'original')
        self.assertEqual(list(self.folder.iterdir()), [old])

    def test_race_after_precheck_preserves_competing_file(self):
        def competitor(target):
            target.write_text('competitor')
        with self.inject_publish_failure(2, competitor):
            self.assertEqual(self.invoke(self.research_args())[0], 4)
        self.assertEqual((self.folder / 'report.md').read_text(), 'competitor')
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_rollback_does_not_delete_replacement_of_our_file(self):
        first = self.folder / 'report.json'
        def replace_then_fail(target):
            first.unlink()
            first.write_text('competitor replacement')
            raise PermissionError('PRIVATE_PAYLOAD')
        with self.inject_publish_failure(2, replace_then_fail):
            self.assertEqual(self.invoke(self.research_args())[0], 4)
        self.assertEqual(first.read_text(), 'competitor replacement')
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_temporary_write_failure_never_exposes_partial_final_file(self):
        with patch('patent_agent.output.os.fsync', side_effect=OSError('PRIVATE_PAYLOAD')):
            self.assertEqual(self.invoke(self.research_args())[0], 4)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_render_failure_precedes_any_batch_writes(self):
        original = cli.render_markdown
        calls = 0
        def fail_third(report):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise RuntimeError('PRIVATE_PAYLOAD')
            return original(report)
        with patch('patent_agent.cli.render_markdown', side_effect=fail_third):
            code, message = self.invoke(['demo', '--data-dir', str(self.data),
                                         '--output-prefix', str(self.folder / 'demo')])
        self.assertEqual(code, 1)
        self.assertTrue(message.startswith('internal:'))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_embedding_cache_survives_report_rollback_and_is_reused(self):
        client = Mock(model='fake', expected_dimension=2, base_url='http://127.0.0.1:8002/v1')
        client.embed_many.side_effect = lambda texts: [[1.0, 1.0] for _ in texts]
        with patch('patent_agent.cli.EmbeddingClient', return_value=client):
            with self.inject_publish_failure(2):
                self.assertEqual(self.invoke(self.research_args() + ['--retriever', 'embedding'])[0], 4)
            cache = self.folder / 'cache.json'
            content = cache.read_bytes()
            self.assertEqual(list(self.folder.iterdir()), [cache])
            client.reset_mock()
            self.assertEqual(self.invoke(self.research_args('retry') + ['--retriever', 'embedding'])[0], 0)
            client.embed_many.assert_not_called()
            self.assertEqual(cache.read_bytes(), content)

    def test_error_categories_advice_and_exit_status(self):
        broken = self.folder / 'data'
        broken.mkdir()
        for contents in (None, '{broken', '[]', '{"contains_confidential_data": true}'):
            if contents is not None:
                (broken / 'metadata.json').write_text(contents)
            args = self.research_args()
            args[args.index('--data-dir') + 1] = str(broken)
            code, message = self.invoke(args)
            self.assertEqual(code, 3)
            self.assertTrue(message.startswith('dataset:'))
            self.assertIn('--data-dir', message)
        (broken / 'metadata.json').write_text('{"contains_confidential_data": false}')
        (broken / 'patents.jsonl').write_text('{bad jsonl')
        self.assertEqual(self.invoke(args)[0], 3)
        args = self.research_args() + ['--retriever', 'embedding']
        cache = self.folder / 'cache.json'
        for content in ('{broken', '[]', '{"configuration": {}}'):
            cache.write_text(content)
            code, message = self.invoke(args)
            self.assertEqual(code, 5)
            self.assertTrue(message.startswith('cache:'))
            self.assertIn('new --cache', message)
            self.assertEqual(cache.read_text(), content)
        cache.unlink()  # Test-owned fixture only.
        with patch('patent_agent.embedding_client.EmbeddingClient.embed_many',
                   side_effect=EmbeddingClientError('PRIVATE_PAYLOAD')):
            code, message = self.invoke(args)
        self.assertEqual(code, 6)
        self.assertTrue(message.startswith('embedding:'))
        self.assertIn('SSH tunnel', message)
        # A malformed generated batch is a service error, not cache corruption.
        with patch('patent_agent.embedding_client.EmbeddingClient.embed_many', return_value=None):
            self.assertEqual(self.invoke(args)[0], 6)
        self.assertEqual(self.invoke(self.research_args())[0], 0)

    def test_output_aliases_outside_root_and_safe_parser_errors(self):
        args = self.research_args()
        args[args.index('--cache') + 1] = str(self.folder / 'report.md')
        self.assertEqual(self.invoke(args)[0], 4)
        args = self.research_args()
        args[args.index('--json-output') + 1] = '/PRIVATE_PAYLOAD/out.json'
        self.assertEqual(self.invoke(args)[0], 4)
        code, message = self.invoke(['research', '--query', 'public', '--retriever', 'PRIVATE_PAYLOAD'])
        self.assertEqual(code, 2)
        self.assertTrue(message.startswith('configuration:'))

    def test_complete_content_visible_at_first_publication(self):
        original = os.link
        def checked_link(source, target):
            # All serialization and temporary writes finished before any final name exists.
            raw = Path(source).read_text()
            if str(target).endswith('.json'):
                self.assertEqual(json.loads(raw)['verification_mode'], 'off')
            else:
                self.assertTrue(raw.endswith('```\n'))
            original(source, target)
            self.assertEqual(Path(target).read_text(), raw)
        with patch('patent_agent.output.os.link', side_effect=checked_link):
            self.assertEqual(self.invoke(self.research_args())[0], 0)

    def test_hash_seed_independent_reports_and_legacy_entrypoints(self):
        # A separate startup hook guards each actual Python subprocess, not just the parent.
        guard = self.folder / 'guard'
        guard.mkdir()
        (guard / 'sitecustomize.py').write_text(
            'import sys\n'
            'def guard(event, args):\n'
            '    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.bind"):\n'
            '        raise RuntimeError("Network forbidden")\n'
            'sys.addaudithook(guard)\n')
        reports = []
        for seed in ('1', '98765'):
            prefix = self.folder / ('seed' + seed)
            env = {**os.environ, 'PYTHONHASHSEED': seed, 'PYTHONPATH': str(guard) + os.pathsep + str(ROOT / 'src')}
            command = ([sys.executable, str(ROOT / 'scripts/run_demo_cases.py')] if seed == '1' else
                       [sys.executable, '-m', 'patent_agent.cli', 'demo'])
            result = subprocess.run(command + ['--data-dir', str(self.data), '--output-prefix', str(prefix)],
                                    cwd=ROOT, env=env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            reports.append([Path(str(prefix) + f'_{slug}.{ext}').read_bytes()
                            for slug, _ in cli.CASES for ext in ('json', 'md')])
        self.assertEqual(reports[0], reports[1])
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/run_public_research.py'),
                                 *self.research_args('legacy')[1:]], cwd=ROOT, env=env, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        from patent_agent.research import render_markdown as legacy
        from patent_agent.reporting import render_markdown
        self.assertIs(legacy, render_markdown)
        self.assertEqual([r.patent_id for r in bm25_top_k('same same', ['same', 'same'], ['B', 'A'])], ['B', 'A'])


if __name__ == '__main__':
    unittest.main()
