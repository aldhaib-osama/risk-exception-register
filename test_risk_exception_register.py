import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import risk_exception_register as reg


def entry(**overrides):
    base = {
        "id": "EXC-100",
        "control": "ECC 2-10",
        "risk": "medium",
        "owner": "platform",
        "approved_by": "security-lead",
        "approved_on": "2026-01-01",
        "expires_on": "2027-06-01",
        "compensating_control": "manual review",
        "status": "open",
    }
    base.update(overrides)
    return base


def write_register(tmp, entries):
    path = os.path.join(tmp, "register.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"exceptions": entries}, handle)
    return path


class DateParsingTests(unittest.TestCase):
    def test_parses_iso_date(self):
        self.assertEqual(reg.parse_date("2026-12-29"), date(2026, 12, 29))

    def test_parses_day_first_format(self):
        self.assertEqual(reg.parse_date("29/12/2026"), date(2026, 12, 29))

    def test_blank_is_none(self):
        self.assertIsNone(reg.parse_date(""))
        self.assertIsNone(reg.parse_date(None))

    def test_unreadable_date_raises(self):
        with self.assertRaises(ValueError):
            reg.parse_date("end of quarter")


class LoadTests(unittest.TestCase):
    def test_accepts_bare_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump([entry()], handle)
            self.assertEqual(len(reg.load_register(path)), 1)

    def test_rejects_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_register(tmp, [entry(), entry()])
            with self.assertRaises(ValueError) as ctx:
                reg.load_register(path)
            self.assertIn("duplicate", str(ctx.exception))

    def test_rejects_entry_without_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_register(tmp, [entry(id="")])
            with self.assertRaises(ValueError):
                reg.load_register(path)


class EvaluateTests(unittest.TestCase):
    def checks(self, entries, as_of=date(2026, 12, 29), warn_days=30):
        return {(f[0], f[2]) for f in reg.evaluate(entries, as_of, warn_days)}

    def test_clean_entry_has_no_findings(self):
        self.assertEqual(self.checks([entry()]), set())

    def test_expired_exception_is_flagged(self):
        found = self.checks([entry(expires_on="2026-11-30")])
        self.assertIn(("EXC-100", "expired"), found)

    def test_expired_high_risk_is_critical(self):
        findings = reg.evaluate([entry(risk="high", expires_on="2026-11-30")], date(2026, 12, 29))
        expired = [f for f in findings if f[2] == "expired"][0]
        self.assertEqual(expired[1], "critical")

    def test_expiring_soon_inside_warning_window(self):
        found = self.checks([entry(expires_on="2027-01-20")], warn_days=30)
        self.assertIn(("EXC-100", "expiring-soon"), found)

    def test_outside_warning_window_not_flagged(self):
        found = self.checks([entry(expires_on="2027-03-01")], warn_days=30)
        self.assertNotIn(("EXC-100", "expiring-soon"), found)

    def test_missing_expiry_flagged(self):
        found = self.checks([entry(expires_on="")])
        self.assertIn(("EXC-100", "no-expiry"), found)

    def test_missing_owner_flagged(self):
        found = self.checks([entry(owner="")])
        self.assertIn(("EXC-100", "no-owner"), found)

    def test_missing_approver_flagged(self):
        found = self.checks([entry(approved_by="")])
        self.assertIn(("EXC-100", "no-approver"), found)

    def test_high_risk_without_compensating_control_flagged(self):
        found = self.checks([entry(risk="critical", compensating_control="")])
        self.assertIn(("EXC-100", "no-compensating-control"), found)

    def test_medium_risk_without_compensating_control_not_flagged(self):
        found = self.checks([entry(risk="medium", compensating_control="")])
        self.assertNotIn(("EXC-100", "no-compensating-control"), found)

    def test_expiry_before_approval_flagged(self):
        found = self.checks([entry(approved_on="2026-12-01", expires_on="2026-11-01")])
        self.assertIn(("EXC-100", "expiry-before-approval"), found)

    def test_unreadable_expiry_flagged(self):
        found = self.checks([entry(expires_on="TBD")])
        self.assertIn(("EXC-100", "unreadable-expiry"), found)

    def test_closed_entries_are_skipped(self):
        self.assertEqual(self.checks([entry(status="closed", expires_on="2025-01-01")]), set())

    def test_findings_sorted_by_severity(self):
        findings = reg.evaluate([
            entry(id="A", risk="low", owner=""),
            entry(id="B", risk="high", expires_on="2025-01-01"),
        ], date(2026, 12, 29))
        self.assertEqual(findings[0][1], "critical")
        self.assertEqual(findings[-1][1], "medium")


class CliTests(unittest.TestCase):
    def run_cli(self, entries, extra=()):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_register(tmp, entries)
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = reg.main([path, "--as-of", "2026-12-29", *extra])
            return code, buffer.getvalue()

    def test_exit_zero_when_clean(self):
        code, out = self.run_cli([entry()])
        self.assertEqual(code, 0)
        self.assertIn("0 finding", out)

    def test_exit_one_when_above_threshold(self):
        code, _ = self.run_cli([entry(risk="high", expires_on="2026-11-30")])
        self.assertEqual(code, 1)

    def test_fail_on_never_always_exits_zero(self):
        code, _ = self.run_cli([entry(risk="high", expires_on="2026-11-30")], ("--fail-on", "never"))
        self.assertEqual(code, 0)

    def test_json_output_shape(self):
        code, out = self.run_cli([entry(expires_on="")], ("--json", "--fail-on", "never"))
        payload = json.loads(out)
        self.assertEqual(payload["open_exceptions"], 1)
        self.assertEqual(payload["findings"][0]["check"], "no-expiry")

    def test_missing_file_exits_two(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = reg.main(["/nonexistent/register.json", "--as-of", "2026-12-29"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
