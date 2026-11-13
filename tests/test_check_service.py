"""Checker of the "local service" contract (version 2, and version 1 during the transition)."""
import unittest

from statusdots import health_contract
from statusdots.check_service import verify_countdown, verify_format

GOOD = {"state": "ready", "contract": 2, "service": "s", "busy": False, "activity": "",
        "idle": {"timeout_s": 3600, "remaining_s": 1800.0}}
# TRANSITION(english-v1): remove in wave 3 (contract version 1)
GOOD_V1 = {"etat": "pret", "contrat": 1, "service": "s", "occupe": False, "activite": "",
           "inactivite": {"delai_s": 3600, "restant_s": 1800.0}}


def failures(d):
    return [m for ok, m in verify_format(d) if not ok]


class Format(unittest.TestCase):
    def test_response_compliant(self):
        self.assertEqual(failures(GOOD), [])

    def test_busy_no_countdown(self):
        self.assertEqual(failures({**GOOD, "busy": True, "idle": {"timeout_s": 3600, "remaining_s": None}}), [])

    def test_no_automatic_stop(self):
        self.assertEqual(failures({**GOOD, "idle": {"timeout_s": 0, "remaining_s": None}}), [])

    def test_remaining_work_optional(self):
        self.assertEqual(failures({**GOOD, "remaining_work_s": 720}), [])
        self.assertEqual(failures({**GOOD, "remaining_work_s": None}), [])
        self.assertEqual(len(failures({**GOOD, "remaining_work_s": "bientôt"})), 1)

    def test_old_format_refused(self):
        self.assertGreaterEqual(len(failures({"ok": True})), 4)

    def test_busy_with_countdown_refused(self):
        self.assertEqual(len(failures({**GOOD, "busy": True})), 1)

    def test_busy_must_be_boolean(self):
        self.assertIn("« busy » est un booléen", failures({**GOOD, "busy": "non"}))

    def test_contract_version_checked(self):
        self.assertEqual(len(failures({**GOOD, "contract": 3})), 1)


class ContractV1(unittest.TestCase):
    """TRANSITION(english-v1): remove in wave 3 — version 1 responses are still accepted."""

    def test_v1_response_compliant(self):
        self.assertEqual(failures(GOOD_V1), [])

    def test_v1_busy_with_countdown_refused(self):
        self.assertEqual(len(failures({**GOOD_V1, "occupe": True})), 1)

    def test_v1_normalized(self):
        self.assertEqual(health_contract.normalize({**GOOD_V1, "etat": "chargement", "reste_travail_s": 60}),
                         {**GOOD, "contract": 1, "state": "loading", "remaining_work_s": 60})

    def test_v2_unchanged(self):
        self.assertIs(health_contract.normalize(GOOD), GOOD)

    def test_v1_countdown(self):
        before = {"inactivite": {"restant_s": 100}, "etat": "pret"}
        self.assertTrue(verify_countdown(before, {"inactivite": {"restant_s": 97}, "etat": "pret"}, 3)[0])


class Countdown(unittest.TestCase):
    def read(self, remaining):
        return {"state": "ready", "idle": {"remaining_s": remaining}}

    def test_time_remaining_decreases(self):
        self.assertTrue(verify_countdown(self.read(100), self.read(97), 3)[0])

    def test_health_that_restarts_delay_detected(self):
        self.assertFalse(verify_countdown(self.read(100), self.read(100), 3)[0])
