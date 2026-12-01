import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('runtime', SOURCE / 'runtime/olympus-runtime.py')
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.settings = patch.multiple(runtime, HOME=self.root / 'home', ROOT=self.root / 'tools',
                                       BASE=self.root / 'baseline', STATE=self.root / 'state')
        self.settings.start()
        runtime.HOME.mkdir()
        runtime.ROOT.mkdir()
        self.old = self.version('1.0.0')
        runtime.promote('codex', self.old)

    def tearDown(self):
        self.settings.stop()
        self.tmp.cleanup()

    def version(self, version, stamp=None):
        directory = runtime.ROOT / 'codex' / version
        (directory / 'bin').mkdir(parents=True)
        binary = directory / 'bin/codex'
        binary.write_text('#!/usr/bin/env python3\nimport time, os\nfrom pathlib import Path\nPath(os.environ["OLYMPUS_STATE"], "running").touch()\ntime.sleep(30)\n')
        binary.chmod(0o755)
        runtime.atomic_json(directory / 'ready.json', {'version': version, 'installed_at': stamp or version})
        return directory

    def test_registry_outage_keeps_current(self):
        with patch.object(runtime, 'latest', side_effect=TimeoutError('registry unavailable')):
            self.assertEqual(runtime.update(['codex']), 1)
        self.assertEqual(runtime.selected('codex'), self.old)

    def test_interrupted_install_keeps_current(self):
        with patch.object(runtime, 'latest', return_value=('1.1.0', {})), patch.object(runtime, 'install', side_effect=TimeoutError('interrupted')):
            self.assertEqual(runtime.update(['codex']), 1)
        self.assertEqual(runtime.selected('codex'), self.old)

    def test_success_selects_only_validated_candidate(self):
        new = self.version('1.1.0')
        with patch.object(runtime, 'latest', return_value=('1.1.0', {})), patch.object(runtime, 'install', return_value=new):
            self.assertEqual(runtime.update(['codex']), 0)
        self.assertEqual(runtime.selected('codex'), new)

    def test_major_migration_waits_for_explicit_adoption(self):
        new = self.version('2.0.0')
        with patch.object(runtime, 'latest', return_value=('2.0.0', {})), patch.object(runtime, 'install', return_value=new):
            runtime.update(['codex'])
        self.assertEqual(runtime.selected('codex'), self.old)
        runtime.adopt('codex')
        self.assertEqual(runtime.selected('codex'), new)

    def test_rollback_uses_previous_release_not_newer_staged_major(self):
        minor = self.version('1.1.0')
        runtime.promote('codex', minor)
        self.version('2.0.0')
        runtime.adopt('codex', rollback=True)
        self.assertEqual(runtime.selected('codex'), self.old)

    def test_stale_lock_file_does_not_block_update(self):
        runtime.STATE.mkdir()
        (runtime.STATE / 'update.lock').write_text('a dead process')
        with runtime.lock('update'):
            pass

    def test_reap_only_tagged_processes_across_process_groups(self):
        instance = 'isolated-lifecycle-test'
        children = [subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                                    env={**os.environ, 'OLYMPUS_SERVICE_INSTANCE': tag}, start_new_session=True)
                    for tag in (instance, instance, 'unrelated-service')]
        try:
            runtime.reap_instance(instance)
            for child in children[:2]:
                self.assertEqual(child.wait(timeout=5), -9)
            self.assertIsNone(children[2].poll())
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)

    def test_concurrent_update_does_not_install(self):
        with runtime.lock('update'), patch.object(runtime, 'latest') as latest:
            runtime.update(['codex'])
            latest.assert_not_called()

    def test_incomplete_or_broken_home_install_falls_back(self):
        fallback = runtime.BASE / 'codex/1.0.0'
        (fallback / 'bin').mkdir(parents=True)
        (fallback / 'bin/codex').write_text('image executable')
        runtime.atomic_json(fallback / 'ready.json', {'version': '1.0.0'})
        (fallback.parent / 'current').symlink_to(fallback)
        (runtime.ROOT / 'codex/current').unlink()
        (runtime.ROOT / 'codex/current').symlink_to(runtime.ROOT / 'missing')
        self.assertEqual(runtime.selected('codex'), fallback)

    def test_release_without_its_executable_is_not_selected(self):
        (self.old / 'bin/codex').unlink()
        with self.assertRaises(RuntimeError):
            runtime.selected('codex')

    def test_failed_release_is_removed_and_not_retried_every_run(self):
        attempts = []

        def broken(args, log, env=None, timeout=600, cwd=None):
            attempts.append(args)
            raise RuntimeError('npm exited 1')
        usage = type('Usage', (), {'free': 50 * 1024 ** 3})()
        with patch.object(runtime, 'latest', return_value=('1.1.0', {'source': 'codex@1.1.0'})), \
                patch.object(runtime, 'run_checked', side_effect=broken), \
                patch.object(runtime.shutil, 'disk_usage', return_value=usage):
            self.assertEqual(runtime.update(['codex']), 1)
            self.assertFalse((runtime.ROOT / 'codex/1.1.0').exists(), 'Rejected release left on disk')
            self.assertEqual(runtime.update(['codex']), 0, 'A held release is not a new failure')
        self.assertEqual(len(attempts), 1, 'The rejected release was installed again')
        status = runtime.read_json(runtime.STATE / 'codex.json')
        self.assertEqual(status['failed']['version'], '1.1.0')
        self.assertIn('failed validation', status['error'])
        self.assertEqual(runtime.selected('codex'), self.old)

    def test_newer_release_is_tried_despite_an_earlier_failure(self):
        runtime.atomic_json(runtime.STATE / 'codex.json',
                            {'failed': {'version': '1.1.0', 'at': runtime.now(), 'count': 3}})
        new = self.version('1.2.0')
        with patch.object(runtime, 'latest', return_value=('1.2.0', {})), patch.object(runtime, 'install', return_value=new):
            self.assertEqual(runtime.update(['codex']), 0)
        self.assertEqual(runtime.selected('codex'), new)
        self.assertNotIn('failed', runtime.read_json(runtime.STATE / 'codex.json'))

    def test_hold_expires(self):
        old = (runtime.dt.datetime.now(runtime.dt.timezone.utc) - runtime.dt.timedelta(hours=2)).isoformat()
        self.assertIsNone(runtime.held_until({'failed': {'version': '1.1.0', 'at': old, 'count': 1}}, '1.1.0'))
        self.assertIsNotNone(runtime.held_until({'failed': {'version': '1.1.0', 'at': old, 'count': 3}}, '1.1.0'))
        self.assertIsNone(runtime.held_until({'failed': {'version': '1.1.0', 'at': old, 'count': 3}}, '1.2.0'))
        self.assertIsNone(runtime.held_until({'failed': {'version': '1.1.0', 'at': 'garbage'}}, '1.1.0'))

    def test_update_removes_half_installed_releases_and_dead_leases(self):
        partial = runtime.ROOT / 'codex/0.9.0/lib'
        partial.mkdir(parents=True)
        runtime.STATE.mkdir(exist_ok=True)
        dead = runtime.STATE / 'lease-codex-0.8.0.lock'
        dead.write_text('')
        live = runtime.STATE / 'lease-codex-1.0.0.lock'
        live.write_text('')
        with patch.object(runtime, 'latest', return_value=('1.0.0', {})):
            self.assertEqual(runtime.update(['codex']), 0)
        self.assertFalse(partial.parent.exists())
        self.assertFalse(dead.exists())
        self.assertTrue(live.exists())
        self.assertEqual(runtime.selected('codex'), self.old)

    def test_low_disk_is_not_recorded_as_a_bad_release(self):
        usage = type('Usage', (), {'free': 1024})()
        with patch.object(runtime, 'latest', return_value=('1.1.0', {'source': 'unused'})), \
                patch.object(runtime.shutil, 'disk_usage', return_value=usage):
            self.assertEqual(runtime.update(['codex']), 1)
        status = runtime.read_json(runtime.STATE / 'codex.json')
        self.assertNotIn('failed', status)
        self.assertIn('under 3 GiB', status['error'])

    def test_pinned_major_ignores_a_newer_major(self):
        packument = {'versions': {v: {'dist': {'integrity': 'sha512-' + v}} for v in
                                  ('1.39.7', '1.39.11', '1.4.0', '2.61.0', '1.40.0-rc.1')}}
        with patch.dict(runtime.TOOLS, {'reasonix': {'package': 'reasonix', 'major': 1, 'bin': 'reasonix', 'config': []}}), \
                patch.object(runtime, 'fetch', return_value=packument):
            version, release = runtime.latest('reasonix')
        self.assertEqual(version, '1.39.11')
        self.assertEqual(release['source'], 'reasonix@1.39.11')

    def test_failed_check_does_not_fail_the_workspace_start(self):
        env = {**os.environ, 'HOME': str(runtime.HOME), 'OLYMPUS_STATE': str(runtime.STATE),
               'OLYMPUS_TOOL_ROOT': str(runtime.ROOT), 'OLYMPUS_BASELINE': str(runtime.BASE),
               'https_proxy': 'http://127.0.0.1:9', 'HTTPS_PROXY': 'http://127.0.0.1:9'}
        script = str(SOURCE / 'runtime/olympus-runtime.py')
        with patch.object(runtime, 'fetch', side_effect=OSError('offline')):
            self.assertEqual(runtime.update(['codex']), 1)
        quiet = subprocess.run([sys.executable, script, 'update', 'codex'], env=env, capture_output=True, timeout=60)
        self.assertEqual(quiet.returncode, 0, quiet.stderr)
        strict = subprocess.run([sys.executable, script, 'update', 'codex', '--strict'], env=env, capture_output=True, timeout=60)
        self.assertEqual(strict.returncode, 1)

    def test_invalid_version_never_becomes_a_path(self):
        with self.assertRaises(ValueError):
            runtime.install('codex', '../../escape', {'source': 'unused'})

    def test_low_disk_space_keeps_current(self):
        usage = type('Usage', (), {'free': 1024})()
        with patch.object(runtime.shutil, 'disk_usage', return_value=usage), self.assertRaises(RuntimeError):
            runtime.install('codex', '1.1.0', {'source': 'unused'})
        self.assertEqual(runtime.selected('codex'), self.old)

    def test_available_baseline_is_reused_without_installing_or_requiring_disk(self):
        prebuilt = runtime.BASE / 'codex/1.1.0'
        (prebuilt / 'bin').mkdir(parents=True)
        (prebuilt / 'bin/codex').write_text('validated image executable')
        runtime.atomic_json(prebuilt / 'ready.json', {'version': '1.1.0'})
        with patch.object(runtime, 'latest', return_value=('1.1.0', {})), \
                patch.object(runtime, 'run_checked', side_effect=AssertionError('No reinstall')), \
                patch.object(runtime.shutil, 'disk_usage', side_effect=AssertionError('No disk needed')):
            self.assertEqual(runtime.update(['codex']), 0)
        self.assertEqual(runtime.selected('codex'), prebuilt)
        self.assertFalse((runtime.ROOT / 'codex/1.1.0').exists())

    def test_checksum_failure(self):
        artifact = self.root / 'bad-binary'
        artifact.write_bytes(b'corrupted download')
        with patch.object(runtime.subprocess, 'run'), self.assertRaises(ValueError):
            runtime.download('https://example.invalid', artifact, '0' * 64)

    def test_session_lease_survives_exec_and_prevents_cleanup(self):
        env = {**os.environ, 'HOME': str(runtime.HOME), 'OLYMPUS_STATE': str(runtime.STATE),
               'OLYMPUS_TOOL_ROOT': str(runtime.ROOT), 'OLYMPUS_BASELINE': str(runtime.BASE)}
        process = subprocess.Popen([sys.executable, str(SOURCE / 'runtime/olympus-runtime.py'), 'run', 'codex'], env=env)
        try:
            deadline = time.monotonic() + 5
            while not (runtime.STATE / 'running').exists() and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue((runtime.STATE / 'running').exists())
            self.assertIn('1.0.0', runtime.running_versions()['codex'])
            runtime.promote('codex', self.version('1.1.0'))
            newest = self.version('1.2.0')
            runtime.promote('codex', newest)
            runtime.cleanup('codex')
            self.assertTrue(self.old.exists(), 'Libraries of the running release were removed')
        finally:
            process.terminate()
            process.wait(timeout=5)
        runtime.cleanup('codex')
        self.assertFalse(self.old.exists())

    def test_configuration_backup_preserves_credentials_without_caches(self):
        config = runtime.HOME / '.codex'
        (config / 'node_modules').mkdir(parents=True)
        (config / 'auth.json').write_text('{"test": true}')
        (config / 'node_modules/cache').write_text('not valuable')
        backup = runtime.snapshot_config('codex')
        with tarfile.open(backup) as archive:
            self.assertIn('.codex/auth.json', archive.getnames())
            self.assertNotIn('.codex/node_modules/cache', archive.getnames())
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

    def test_recovery_names_are_unique_and_retained_count_is_bounded(self):
        backups = [runtime.snapshot_config('codex') for _ in range(7)]
        self.assertEqual(len(set(backups)), 7)
        self.assertEqual(len(list((runtime.STATE / 'recovery').glob('*.tar.gz'))), 5)


if __name__ == '__main__':
    unittest.main()
