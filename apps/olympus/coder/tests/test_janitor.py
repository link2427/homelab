import datetime as dt
import importlib.util
import json
from pathlib import Path
import re
import unittest

SOURCE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('janitor', SOURCE / 'janitor/janitor.py')
janitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(janitor)

NOW = dt.datetime(2026, 12, 23, tzinfo=dt.timezone.utc)
HOME = 'coder-cb51956e-8f85-44a6-b612-02cd422e841f-home'


def volume(claim=HOME, namespace='coder', phase='Released', policy='Retain', since='2026-12-01T00:00:00Z'):
    return {'spec': {'claimRef': {'namespace': namespace, 'name': claim}, 'persistentVolumeReclaimPolicy': policy,
                     'csi': {'driver': 'driver.longhorn.io'}},
            'status': {'phase': phase, 'lastPhaseTransitionTime': since}}


def backup(name='gone', claim=HOME, last='2026-10-01T00:00:00Z'):
    source = json.dumps({'namespace': 'coder', 'pvcName': claim})
    return {'spec': {'volumeName': name}, 'status': {'labels': {'KubernetesStatus': source}, 'lastBackupAt': last}}


class JanitorTests(unittest.TestCase):
    def test_only_old_released_workspace_homes_are_abandoned(self):
        self.assertEqual(len(janitor.abandoned_volumes([volume()], NOW)), 1)
        for kept in (volume(phase='Bound'), volume(policy='Delete'), volume(since='2026-12-20T00:00:00Z'),
                     volume(since=None), volume(namespace='netbox'), volume(claim='data-coder-postgres-0'),
                     volume(claim='coder-reliability-canary-home')):
            self.assertEqual(janitor.abandoned_volumes([kept], NOW), [])

    def test_only_old_backups_of_missing_homes_expire(self):
        self.assertEqual(len(janitor.expired_backups([backup()], {'live'}, NOW)), 1)
        unlabelled = {'spec': {'volumeName': 'gone'}, 'status': {'lastBackupAt': '2026-01-01T00:00:00Z'}}
        for kept in (backup(name='live'), backup(last='2026-12-10T00:00:00Z'),
                     backup(claim='data-coder-postgres-0'), backup(claim='coder-reliability-canary-home'),
                     unlabelled):
            self.assertEqual(janitor.expired_backups([kept], {'live'}, NOW), [])

    def test_every_template_tier_has_a_storage_class_with_delete_policy(self):
        text = (SOURCE.parents[2] / 'infrastructure/olympus/longhorn/storageclasses.yaml').read_text()
        classes = {re.search(r'^  name: (\S+)', part, re.M)[1]: part for part in text.split('\n---\n')}
        for template in ('template', 'container-forge'):
            source = (SOURCE / template / 'main.tf').read_text(encoding='utf-8')
            tiers = dict(re.findall(r'^\s+(\S+)\s+= "(coder-(?:fast|resilient|bulk)\S*)"$', source, re.M))
            self.assertEqual(set(tiers), {'fast', 'fast-single', 'resilient', 'bulk'})
            for tier, name in tiers.items():
                self.assertIn('reclaimPolicy: Delete', classes[name])
                self.assertIn(f'value       = "{tier}"', source)


if __name__ == '__main__':
    unittest.main()
