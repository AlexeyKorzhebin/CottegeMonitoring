"""Offline regression checks; never contacts LM or switches devices."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
import subprocess
import os

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('resident_update', ROOT / 'deploy/lm-resident-update.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
SOURCE = ROOT / 'cm-client/scripts/mqtt_listen.lua'


class UI:
    def __init__(self, source):
        self.source, self.writes, self.active = source, [], True

    def current(self):
        return self.source, self.active

    def save(self, source):
        self.writes.append(source)
        self.source = source

    def restart(self):
        pass


class ResidentTests(unittest.TestCase):
    def test_missing_spaced_topic_is_rejected_by_actual_lua(self):
        source = SOURCE.read_text()
        self.assertIn('zigbee2mqtt/AI-SRV Switcher', m.harness(source))
        with self.assertRaises(m.GuardError):
            m.harness(source.replace('zigbee2mqtt/AI-SRV Switcher', 'zigbee2mqtt/AI-SRV_Switcher'))

    def test_wrong_measurement_ga_is_rejected_by_actual_lua(self):
        with self.assertRaises(m.GuardError):
            m.harness(SOURCE.read_text().replace('35/1/23', '35/1/24'))

    def test_uncontrolled_live_shell_is_denied_without_side_effect(self):
        with tempfile.TemporaryDirectory() as d:
            flag = Path(d) / 'executed'
            with self.assertRaises(m.GuardError):
                m.harness("os.execute('touch " + str(flag) + "')", inventory=True)
            self.assertFalse(flag.exists())

    def test_noop_checks_freshness_without_save_or_restart(self):
        source = SOURCE.read_text()
        ui = UI(source)
        phases = []
        def fresh(phase):
            phases.append(phase)
            return True
        self.assertEqual('noop', m.deploy(ui, source, {m.digest(source)}, fresh, None))
        self.assertEqual(['no-op'], phases)
        self.assertEqual([], ui.writes)

    def test_stale_noop_preserves_current_source(self):
        source = SOURCE.read_text()
        ui = UI(source)
        with self.assertRaises(m.GuardError):
            m.deploy(ui, source, {m.digest(source)}, lambda *_: False, None)
        self.assertEqual([], ui.writes)

    def test_dirty_live_drift_fails_closed(self):
        source = SOURCE.read_text()
        ui = UI(source + '\n-- unknown live edit\n')
        with self.assertRaises(m.GuardError):
            m.deploy(ui, source + '\n-- candidate\n', {m.digest(source)}, lambda *_: True, None)
        self.assertEqual([], ui.writes)

    def test_dropping_existing_subscription_fails_closed(self):
        source = SOURCE.read_text()
        baseline = source.replace('statusmap = {', "statusmap = { ['existing/important'] = '1/2/99',", 1)
        ui = UI(baseline)
        with self.assertRaises(m.GuardError):
            m.deploy(ui, source, {m.digest(baseline)}, lambda *_: True, None)
        self.assertEqual([], ui.writes)

    def test_postcheck_failure_restores_exact_previous_source(self):
        source = SOURCE.read_text()
        ui = UI(source)
        checks = iter([True, False, True])
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(m.GuardError, 'restored'):
                m.deploy(ui, source + '\n-- candidate\n', {m.digest(source)},
                         lambda *_: next(checks), Path(d))
            self.assertEqual(source, ui.source)
            self.assertEqual(2, len(ui.writes))
            backup = list(Path(d).glob('*.lua'))
            self.assertEqual(1, len(backup))
            self.assertEqual(0o600, backup[0].stat().st_mode & 0o777)

    def test_database_unavailable_never_modifies_current_source(self):
        source = SOURCE.read_text()
        ui = UI(source)
        with self.assertRaises(m.GuardError):
            m.deploy(ui, source + '\n-- candidate\n', {m.digest(source)}, lambda *_: False, None)
        self.assertEqual([], ui.writes)

    def test_repair_of_missing_plug_subscription_does_not_require_prefreshness(self):
        source = SOURCE.read_text()
        baseline = source.replace("        [plug_topic] = 'ai_plug_report',", '')
        ui = UI(baseline)
        phases = []
        def fresh(phase):
            phases.append(phase)
            self.assertIn(phase, ['preflight', 'post'])
            return True
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual('updated', m.deploy(ui, source, {m.digest(baseline)}, fresh, Path(d)))
        self.assertEqual(['preflight', 'post'], phases)
        self.assertEqual([source], ui.writes)

    def test_postfailure_does_not_overwrite_concurrent_operator_edit(self):
        source = SOURCE.read_text()
        ui = UI(source)
        concurrent = source + '\n-- operator intervened\n'
        def fresh(phase):
            if phase == 'post':
                ui.source = concurrent
                return False
            return True
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(m.GuardError, 'concurrent'):
                m.deploy(ui, source + '\n-- candidate\n', {m.digest(source)}, fresh, Path(d))
        self.assertEqual(concurrent, ui.source)
        self.assertEqual(1, len(ui.writes))

    def test_known_versions_use_only_current_branch_file_history(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            def git(*args):
                return subprocess.run(['git', '-C', d, *args], check=True, capture_output=True)
            git('init', '-q')
            git('config', 'user.name', 'Offline Test')
            git('config', 'user.email', 'offline@example.test')
            path = root / 'cm-client/scripts/mqtt_listen.lua'
            path.parent.mkdir(parents=True)
            path.write_text('old source')
            git('add', '.')
            git('commit', '-qm', 'old')
            path.write_text('new source')
            git('commit', '-qam', 'new')
            branch = git('symbolic-ref', '--short', 'HEAD').stdout.decode().strip()
            git('checkout', '-qb', 'other-branch')
            path.write_text('other branch version')
            git('commit', '-qam', 'other branch')
            git('checkout', '-q', branch)
            known = m.known_versions(root)
            self.assertIn(m.digest('old source'), known)
            self.assertIn(m.digest('new source'), known)
            self.assertNotIn(m.digest('untracked live edit'), known)
            self.assertNotIn(m.digest('other branch version'), known)

    def test_watchdog_rejects_id4_variants_before_loading_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            flag = Path(d) / 'secrets-loaded'
            secrets = Path(d) / 'lm.env'
            secrets.write_text('touch "' + str(flag) + '"\n')
            for resident in ['4', '04', '0004', '4; false', '-4', '0']:
                result = subprocess.run(['bash', str(ROOT / 'deploy/lm-watchdog-update.sh'), resident],
                    env={**os.environ, 'LM_SECRETS_FILE': str(secrets)}, capture_output=True)
                self.assertEqual(2, result.returncode)
            self.assertFalse(flag.exists())

    @unittest.skipUnless(os.environ.get('LM_RESIDENT_DB_TESTS') == '1', 'opt-in read-only PostgreSQL fixture')
    def test_actual_sql_accepts_null_seq_and_rejects_old_future_invalid_samples(self):
        measurements = m.Measurements('elion', 'house', 'lm-main', 1)
        self.assertTrue(measurements('preflight'))
        marker = measurements.query('SELECT to_json(extract(epoch FROM clock_timestamp())-10)')
        query = measurements.event_query(marker)
        for include_energy in (True, False):
            gas = "'35/1/20','35/1/21','35/1/22'" + (",'35/1/23'" if include_energy else '')
            fixture = """WITH events AS (
              SELECT 'house'::text house_id, 'lm-main'::text device_id, ga,
                'knx.groupwrite'::text type, NULL::bigint seq,
                now()-interval '2 seconds' ts, now()-interval '1 second' server_received_ts,
                '0'::jsonb value FROM unnest(ARRAY[%s]) ga
              UNION ALL
              SELECT 'house','lm-main','35/1/23',kind,NULL,ts,received,value
              FROM (VALUES
                ('knx.groupwrite',now()-interval '1 hour',now(),'10'::jsonb),
                ('knx.groupwrite',now(),now()-interval '1 hour','10'::jsonb),
                ('knx.groupwrite',now()+interval '1 hour',now(),'10'::jsonb),
                ('knx.groupwrite',now(),now()+interval '1 hour','10'::jsonb),
                ('knx.groupwrite',now(),now(),'"invalid"'::jsonb),
                ('knx.groupwrite',now(),now(),'-1'::jsonb),
                ('snapshot',now(),now(),'10'::jsonb)
              ) bad(kind,ts,received,value)
            ) """ % gas
            actual = set(measurements.query(fixture + query))
            expected = {'35/1/20', '35/1/21', '35/1/22'}
            if include_energy:
                expected.add('35/1/23')
            self.assertEqual(expected, actual)


if __name__ == '__main__':
    unittest.main()
