import copy
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from health_watch import conditions, observe, read_ledger

REPO = 'baeseokjae/baeseokjae.github.io'
AT = datetime(2026, 10, 12, 11, tzinfo=timezone.utc)


class HealthWatchTest(unittest.TestCase):
    def setUp(self):
        self.state = None
        self.saved = []

    def save(self, value):
        self.state = copy.deepcopy(value)
        self.saved.append(self.state)

    def check(self, alerts, **kwargs):
        return observe(self.state, alerts, AT, REPO, self.save, **kwargs)

    def test_healthy_baseline_and_unchanged_state_are_quiet(self):
        self.assertFalse(self.check([])["changed"])
        self.assertFalse(self.check([])["changed"])
        self.assertEqual(len(self.saved), 1)

    def test_expiry_future_bad_timestamp_and_site_fail_are_distinct(self):
        h = {'version': 1, 'at': (AT-timedelta(minutes=26)).isoformat(), 'alerts': []}
        self.assertEqual(conditions(h, True, AT), ['heartbeat_stale'])
        self.assertEqual(conditions(None, False, AT), ['heartbeat_missing', 'public_site_unavailable'])
        h['at'] = (AT+timedelta(minutes=6)).isoformat()
        self.assertEqual(conditions(h, True, AT), ['heartbeat_invalid'])
        h['at'] = '2026-10-12T11:00:00'
        self.assertEqual(conditions(h, True, AT), ['heartbeat_invalid'])

    def test_incident_changes_and_recovery_keep_identity_without_repetition(self):
        first = self.check(['heartbeat_stale'])
        self.check(['heartbeat_stale'])
        worse = self.check(['heartbeat_stale', 'public_site_unavailable'])
        recovered = self.check([])
        self.check([])
        self.assertEqual(len(self.saved), 3)
        self.assertEqual(first['incident_id'], worse['incident_id'])
        self.assertEqual(first['incident_id'], recovered['incident_id'])
        self.assertTrue(all(item['status'] == 'observed' for item in self.saved))

    def test_legacy_records_are_read_without_repeating_transitions(self):
        self.check(['heartbeat_stale'])
        for status in ('delivery_unknown', 'sent'):
            self.state['status'] = status
            result = self.check(['heartbeat_stale'])
            self.assertFalse(result['changed'])
            self.assertEqual(result['status'], 'observed')
        self.assertEqual(len(self.saved), 1)

    def test_arbitrary_strings_cannot_enter_public_message(self):
        with self.assertRaises(ValueError): self.check(['secret/path'])
        self.assertEqual(conditions({'version': 1, 'at': AT.isoformat(), 'alerts': ['secret/path']}, True, AT), ['heartbeat_invalid'])

    def test_drill_cannot_reuse_live_delivery_ledger(self):
        self.check(['heartbeat_stale'])
        with self.assertRaises(ValueError): self.check([], drill=True)

    def test_wrong_tag_type_identity_and_repository_fail_closed(self):
        ref = {'ref': 'refs/tags/rockb-ops-heartbeat', 'object': {'type': 'commit', 'sha': 'a'*40}}
        api = Mock(return_value=ref)
        with self.assertRaises(ValueError): read_ledger(REPO, 'rockb-ops-heartbeat', api)
        ref['object']['type'] = 'tag'
        tag = {'sha': 'a'*40, 'tag': 'wrong', 'object': {'type': 'commit', 'sha': 'b'*40}, 'message': '{}'}
        api.side_effect = [ref, tag]
        with self.assertRaises(ValueError): read_ledger(REPO, 'rockb-ops-heartbeat', api)


if __name__ == '__main__': unittest.main()
