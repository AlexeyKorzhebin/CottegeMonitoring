#!/usr/bin/env python3
"""Guarded official scripting-UI deployment of mqtt_listen (fixed resident id 4)."""
import argparse
import base64
import datetime
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'cm-client/scripts/mqtt_listen.lua'
GAS = {'35/1/20', '35/1/21', '35/1/22', '35/1/23'}


class GuardError(Exception):
    pass


def harness(source, inventory=False, lua='lua'):
    """Run the real Lua source with capabilities restricted in resident-harness.lua."""
    with tempfile.TemporaryDirectory(prefix='lm-resident-check-') as directory:
        path = Path(directory) / 'candidate.lua'
        path.write_text(source)
        path.chmod(0o600)
        try:
            run = subprocess.run([lua, str(ROOT / 'deploy/resident-harness.lua'), str(path),
                                  'inventory' if inventory else 'check'],
                                 capture_output=True, timeout=8)
            if run.returncode:
                raise GuardError('Lua harness rejected source (diagnostics suppressed to protect credentials)')
            return {bytes.fromhex(line).decode() for line in run.stdout.decode().splitlines()}
        except (OSError, subprocess.TimeoutExpired, ValueError, UnicodeError):
            raise GuardError('Lua harness unavailable, timed out or returned invalid inventory') from None


def digest(source):
    return hashlib.sha256(source.encode()).hexdigest()


def known_versions(root=ROOT, revision=None, expected_file=None):
    if expected_file:
        return {digest(expected_file.read_text())}
    path = 'cm-client/scripts/mqtt_listen.lua'
    if revision:
        revisions = [revision]
    else:
        result = subprocess.run(['git', '-C', str(root), 'log', '--format=%H', 'HEAD', '--', path], capture_output=True)
        if result.returncode:
            raise GuardError('Cannot inspect current branch file history')
        revisions = result.stdout.decode().splitlines()
    known = set()
    for commit in revisions:
        result = subprocess.run(['git', '-C', str(root), 'show', commit + ':' + path], capture_output=True)
        if result.returncode == 0:
            known.add(digest(result.stdout.decode()))
    if not known:
        raise GuardError('Cannot load known source versions from current branch')
    return known


def backup_source(directory, source):
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    filename = directory / ('mqtt_listen-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.lua')
    fd = os.open(filename, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(source)
    return filename


def deploy(ui, candidate, known, fresh, backup_dir, dry_run=False, lua='lua'):
    topics = harness(candidate, lua=lua)
    live, active = ui.current()
    if not active:
        raise GuardError('Resident 4 is inactive; preserving current version')
    if live == candidate:
        if not dry_run:
            if not fresh('no-op'):
                raise GuardError('NO-OP: source preserved; new real four-GA events NOT verified')
            if ui.current() != (live, True):
                raise GuardError('NO-OP: resident changed during measurement check')
            print('NO-OP: exact source matches, active + new real four-GA events verified; no save/restart.')
        else:
            print('DRY-RUN NO-OP: exact source matches, active; no writes/restart or telemetry wait.')
        return 'noop'
    if digest(live) not in known:
        raise GuardError('Unknown live source / dirty drift; preserving current version. Supply reviewed --expected-rev or --expected-live')
    old_topics = harness(live, inventory=True, lua=lua)
    if not old_topics <= topics:
        raise GuardError('Candidate drops existing live subscriptions; preserving current version')
    print('Harness OK; subscription inventory preserved (%d → %d); candidate sha256=%s' %
          (len(old_topics), len(topics), digest(candidate)))
    if dry_run:
        print('DRY-RUN: no save, restart or backup; live source/active state unchanged.')
        return 'dry-run'
    # Read-only connectivity preflight; broken telemetry must remain repairable.
    if not fresh('preflight'):
        raise GuardError('Live event database unavailable; preserving current version')
    if ui.current() != (live, True):
        raise GuardError('Resident changed during precheck; preserving current version')
    if backup_dir is None:
        raise GuardError('Backup directory required')
    backup = backup_source(backup_dir, live)
    print('Backup (0600): %s' % backup)
    try:
        # Save errors/timeouts may still have applied remotely: always restore.
        ui.save(candidate)
        if ui.current() != (candidate, True):
            raise GuardError('Candidate readback/active mismatch')
        ui.restart()
        if ui.current() != (candidate, True) or not fresh('post'):
            raise GuardError('Postcheck failed: readback/active/new real measurements')
        if ui.current() != (candidate, True):
            raise GuardError('Resident changed while postcheck was waiting')
    except BaseException:
        try:
            latest, _ = ui.current()
        except Exception:
            raise GuardError('DEPLOY FAILED; cannot inspect live source safely for rollback. Backup: %s' % backup) from None
        if latest not in (candidate, live):
            raise GuardError('DEPLOY FAILED; concurrent operator source detected, rollback refused. Backup: %s' % backup) from None
        try:
            ui.save(live)
            ui.restart()
            if ui.current() != (live, True):
                raise GuardError('Rollback readback/active mismatch')
        except BaseException:
            raise GuardError('DEPLOY FAILED; rollback could not be verified. Exact backup: %s' % backup) from None
        try:
            restored_fresh = fresh('rollback') and ui.current() == (live, True)
        except Exception:
            restored_fresh = False
        state = 'restored, active and new real four-GA events verified' if restored_fresh else 'restored and active; fresh telemetry NOT verified'
        raise GuardError('DEPLOY FAILED; previous source %s. Backup: %s' % (state, backup)) from None
    print('UPDATED: exact readback, active resident, and NEW real events on all four GAs after restart.')
    return 'updated'


class ScriptingUI:
    def __init__(self, secrets):
        # Source the existing local configuration without printing credentials or
        # passing them in argv. The file is already operator-owned executable env.
        run = subprocess.run(['bash', '-c',
            'set -a; source "$1"; printf "%s\\0" "$LM_HOST" "$LM_ADMIN_USER" "$LM_ADMIN_PASSWORD"',
            'lm-config', str(secrets)], capture_output=True, timeout=10)
        if run.returncode:
            raise GuardError('Could not load LM configuration')
        parts = run.stdout.split(b'\0')[:3]
        if len(parts) != 3 or not all(parts):
            raise GuardError('LM_HOST, LM_ADMIN_USER and LM_ADMIN_PASSWORD required')
        self.host, user, password = [item.decode() for item in parts]
        if not re.fullmatch(r'[a-zA-Z0-9.:-]+', self.host):
            raise GuardError('Invalid LM_HOST')
        self.auth = 'Basic ' + base64.b64encode((user + ':' + password).encode()).decode()

    def request(self, path, form=None):
        payload = urllib.parse.urlencode(form).encode() if form is not None else None
        request = urllib.request.Request('http://' + self.host + path, data=payload, headers={
            'Authorization': self.auth, 'Referer': 'http://' + self.host + '/scada-main/',
            'X-Requested-With': 'XMLHttpRequest'})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = response.read()
            return gzip.decompress(data) if data.startswith(b'\x1f\x8b') else data
        except Exception:
            raise GuardError('Authenticated scripting UI request failed (details suppressed)') from None

    def current(self):
        try:
            source = self.request('/scada-main/main/editor?id=4').decode()
            match = re.search(r'\$S\s*=\s*', source)
            data = json.JSONDecoder().raw_decode(source[match.end():])[0]['data']
            if str(data['id']) != '4' or data['name'] != 'mqtt_listen' or data['type'] != 'resident':
                raise ValueError()
            return data['script'], str(data['active']).lower() in ('1', 'true')
        except Exception:
            raise GuardError('Resident 4 identity/editor readback could not be verified') from None

    def save(self, source):
        result = json.loads(self.request('/scada-main/scripting/save', {
            'data': json.dumps({'id': '4', 'scriptonly': 'true', 'script': None}), 'script': source}))
        if not result.get('success'):
            raise GuardError('Official scripting save rejected')

    def restart(self):
        # Official status endpoint is a toggle. Read its actual state before
        # each transition, including after an ambiguous timeout.
        try:
            if self.current()[1]:
                self.request('/scada-main/scripting/status', {'data': json.dumps({'id': 4})})
            if self.current()[1]:
                raise GuardError('Resident did not become inactive')
            time.sleep(3)
        finally:
            if not self.current()[1]:
                self.request('/scada-main/scripting/status', {'data': json.dumps({'id': 4})})
        if not self.current()[1]:
            raise GuardError('Resident did not become active')


class Measurements:
    def __init__(self, ssh_host, house, device, wait):
        self.ssh_host, self.house, self.device, self.wait = ssh_host, house, device, wait
        for value in (house, device):
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value):
                raise GuardError('Invalid house/device id')
        if not re.fullmatch(r'[A-Za-z0-9_.@-]+', ssh_host) or ssh_host.startswith('-'):
            raise GuardError('Invalid SSH host')

    def query(self, query):
        result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
            self.ssh_host, 'sudo -nu postgres psql -XqAt -v ON_ERROR_STOP=1 -d cottage_monitoring'],
            input="BEGIN READ ONLY; SET LOCAL statement_timeout='10s'; " + query + '; COMMIT;',
            text=True, capture_output=True, timeout=25)
        if result.returncode:
            raise GuardError('Read-only live events query failed (no controller changes)')
        return json.loads(result.stdout)

    def __call__(self, phase):
        if phase == 'preflight':
            return self.query('SELECT to_json(true)') is True
        marker = self.query('SELECT to_json(extract(epoch FROM clock_timestamp()))')
        deadline = time.monotonic() + self.wait
        print('%s-check: waiting up to %ss for NEW real KNX events on all four GAs...' % (phase, self.wait), flush=True)
        while True:
            rows = self.query(self.event_query(marker))
            if set(rows) == GAS:
                return True
            if time.monotonic() >= deadline:
                print('Missing new real GA events: ' + ', '.join(sorted(GAS - set(rows))), flush=True)
                return False
            time.sleep(min(5, max(0, deadline - time.monotonic())))

    def event_query(self, marker):
        where = ("house_id='%s' AND device_id='%s' AND ga IN ('35/1/20','35/1/21','35/1/22','35/1/23') "
                 "AND type IN ('knx.groupwrite','knx.groupresponse')" % (self.house, self.device))
        # Delivery history uses seq=NULL even for real live reports. Both dates
        # exclude old replays, and upper bounds reject future-dated samples.
        return ("SELECT coalesce(json_agg(DISTINCT ga),'[]'::json) FROM events WHERE " + where +
            " AND ts>to_timestamp(%s) AND server_received_ts>to_timestamp(%s)"
            " AND ts<=now() AND server_received_ts<=now()"
            " AND CASE WHEN jsonb_typeof(value)='number' THEN (value #>> '{}')::numeric>=0 ELSE false END"
            % (float(marker), float(marker)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    expected = parser.add_mutually_exclusive_group()
    expected.add_argument('--expected-rev', help='Restrict expected live source to this reviewed git revision (default current branch file history)')
    expected.add_argument('--expected-live', type=Path, help='Reviewed exact current live source, kept private')
    parser.add_argument('--dry-run', action='store_true', help='Harness + read-only live comparison; no writes/toggles')
    parser.add_argument('--check-only', action='store_true', help='Offline harness only; no network or secrets read')
    parser.add_argument('--secrets', type=Path, default=Path(os.environ.get('LM_SECRETS_FILE', ROOT / 'secrets/lm.env')))
    parser.add_argument('--backup-dir', type=Path, default=Path.home() / '.local/state/cottage-monitoring/backups')
    parser.add_argument('--lua', default='lua')
    parser.add_argument('--events-ssh', default='elion')
    parser.add_argument('--house', default='house')
    parser.add_argument('--device', default='lm-main')
    parser.add_argument('--wait-seconds', type=int, default=180)
    args = parser.parse_args()
    if not 1 <= args.wait_seconds <= 3600:
        parser.error('--wait-seconds must be between 1 and 3600')
    candidate = args.source.read_text()
    if args.check_only:
        harness(candidate, lua=args.lua)
        print('Offline Lua harness OK; all four GAs, spaced topic, invalid reports and feedback tested.')
        return
    known = known_versions(ROOT, args.expected_rev, args.expected_live)
    # Serialize this entrypoint without creating controller state or touching code.
    lock_dir = Path.home() / '.local/state/cottage-monitoring'
    lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(lock_dir / 'resident-4.lock', os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise GuardError('Another resident-4 deployment is running') from None
        ui = ScriptingUI(args.secrets)
        measurements = Measurements(args.events_ssh, args.house, args.device, args.wait_seconds)
        deploy(ui, candidate, known, measurements, args.backup_dir, args.dry_run, args.lua)


if __name__ == '__main__':
    try:
        main()
    except (GuardError, OSError, ValueError, subprocess.SubprocessError) as error:
        # Never serialize response bodies, candidate/live source or credentials.
        print('STOP: ' + (str(error) if isinstance(error, GuardError) else type(error).__name__), file=sys.stderr)
        sys.exit(1)
