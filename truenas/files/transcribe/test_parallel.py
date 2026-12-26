"""Run the queue once with local markers and no speech or cloud dependencies."""
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch


class BudgetExceeded(Exception):
    retry_at = 2_500_000_000


class QueueTests(unittest.TestCase):
    def test_disappearing_markers_do_not_block_later_jobs(self):
        modules = {name: MagicMock() for name in ('httpx2', 'browser_audio', 'compare', 'whisper_gpu', 'worker')}
        modules['browser_audio'].BudgetExceeded = BudgetExceeded
        with patch.dict(sys.modules, modules), tempfile.TemporaryDirectory() as tmp:
            queue = runpy.run_path(str(Path(__file__).with_name('parallel.py')))['cloud_queue']
            jobs = Path(tmp)
            queue.__globals__['JOBS'] = jobs
            markers = [jobs / f'job-{n}' / 'cloud-ready' for n in range(4)]
            for marker in markers:
                marker.parent.mkdir()
                marker.touch()
            markers[0].unlink()

            def compare(job, *args, **kwargs):
                if job == markers[1].parent:
                    markers[1].unlink()
                if job != markers[-1].parent:
                    raise BudgetExceeded()

            modules['compare'].compare.side_effect = compare
            with patch.object(Path, 'glob', return_value=markers), patch.object(Path, 'read_text', return_value='fixture'), \
                    patch('time.sleep', side_effect=StopIteration), patch('os.umask'), self.assertRaises(StopIteration):
                queue()
            self.assertEqual(markers[2].stat().st_mtime, BudgetExceeded.retry_at)
            self.assertFalse(markers[3].exists())
