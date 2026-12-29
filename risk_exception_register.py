#!/usr/bin/env python3
"""Check a risk exception register for the entries that quietly became permanent.

A risk acceptance is a decision with an end date. In practice the end date is the
first thing to be forgotten: the exception stays open, the finding stays
unfixed, and the register still says "approved" long after the approval expired.

Educational prototype. Reads a JSON export and reports what needs attention.
"""

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

OPEN_STATUSES = {"open", "active", "approved", "accepted"}
CLOSED_STATUSES = {"closed", "remediated", "withdrawn", "expired", "rejected"}
HIGH_RISK = {"critical", "high", "tier1", "tier-1", "tier 1"}
SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"]


def parse_date(value):
    if not value:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError("unreadable date: %r" % value)


def load_register(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = data.get("exceptions", [])
    else:
        raise ValueError("register must be a JSON object with an 'exceptions' list")
    if not isinstance(entries, list):
        raise ValueError("'exceptions' must be a list")
    cleaned = []
    seen = set()
    for position, raw in enumerate(entries, start=1):
        if not isinstance(raw, dict):
            raise ValueError("entry %d is not an object" % position)
        entry = {k: (v.strip() if isinstance(v, str) else v) for k, v in raw.items()}
        if not entry.get("id"):
            raise ValueError("entry %d has no id" % position)
        if entry["id"] in seen:
            raise ValueError("duplicate exception id %r" % entry["id"])
        seen.add(entry["id"])
        cleaned.append(entry)
    return cleaned


def risk_band(entry):
    value = str(entry.get("risk") or "").strip().lower()
    return value if value in SEVERITY_ORDER else "unknown"


def is_open(entry):
    status = str(entry.get("status") or "open").strip().lower()
    if status in CLOSED_STATUSES:
        return False
    if status in OPEN_STATUSES or not status:
        return True
    return True


def evaluate(entries, as_of, warn_days=30):
    findings = []
    for entry in entries:
        if not is_open(entry):
            continue
        band = risk_band(entry)
        critical_band = band in ("critical", "high") or str(entry.get("risk") or "").lower() in HIGH_RISK
        expires = None
        try:
            expires = parse_date(entry.get("expires_on"))
        except ValueError:
            findings.append((entry["id"], "high", "unreadable-expiry",
                             "expires_on %r cannot be read" % entry.get("expires_on")))
        if expires is None:
            findings.append((entry["id"], "high" if critical_band else "medium", "no-expiry",
                             "open exception with no end date; an acceptance without a date is permanent"))
        else:
            days = (expires - as_of).days
            if days < 0:
                findings.append((entry["id"], "critical" if critical_band else "high", "expired",
                                 "expired %d day(s) ago on %s and still open" % (-days, expires.isoformat())))
            elif days <= warn_days:
                findings.append((entry["id"], "medium", "expiring-soon",
                                 "expires in %d day(s) on %s" % (days, expires.isoformat())))
        if not entry.get("owner"):
            findings.append((entry["id"], "medium", "no-owner", "no owner recorded for the exception"))
        if not entry.get("approved_by"):
            findings.append((entry["id"], "medium", "no-approver",
                             "no approving person recorded; an exception nobody approved is not a decision"))
        if critical_band and not entry.get("compensating_control"):
            findings.append((entry["id"], "high", "no-compensating-control",
                             "high or critical risk accepted with no compensating control recorded"))
        if entry.get("approved_on") and expires:
            try:
                approved = parse_date(entry.get("approved_on"))
            except ValueError:
                approved = None
            if approved and expires < approved:
                findings.append((entry["id"], "medium", "expiry-before-approval",
                                 "expiry %s is before the approval date %s" % (expires.isoformat(), approved.isoformat())))
    findings.sort(key=lambda f: (SEVERITY_ORDER.index(f[1]), f[0], f[2]))
    return findings


def summarise(findings, total):
    counts = {s: sum(1 for f in findings if f[1] == s) for s in SEVERITY_ORDER}
    parts = " | ".join("%s %d" % (s, counts[s]) for s in SEVERITY_ORDER if counts[s])
    return "%d open exception(s), %d finding(s)%s" % (total, len(findings), ("  " + parts) if parts else "")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check a risk exception register.")
    parser.add_argument("register", help="JSON file with an 'exceptions' list")
    parser.add_argument("--as-of", dest="as_of", help="review date (YYYY-MM-DD), default today")
    parser.add_argument("--warn-days", type=int, default=30, help="warn this many days before expiry")
    parser.add_argument("--json", action="store_true", help="findings as JSON")
    parser.add_argument("--fail-on", default="high", choices=SEVERITY_ORDER + ["never"],
                        help="exit 1 when a finding at or above this severity exists")
    args = parser.parse_args(argv)

    try:
        as_of = parse_date(args.as_of) if args.as_of else date.today()
        entries = load_register(args.register)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    findings = evaluate(entries, as_of, args.warn_days)
    open_count = sum(1 for e in entries if is_open(e))

    if args.json:
        print(json.dumps({
            "as_of": as_of.isoformat(),
            "open_exceptions": open_count,
            "findings": [
                {"id": f[0], "severity": f[1], "check": f[2], "detail": f[3]} for f in findings
            ],
        }, indent=2))
    else:
        print("risk-exception-register: " + summarise(findings, open_count) + ", as of " + as_of.isoformat())
        for ident, severity, check, detail in findings:
            print("  %-8s %-22s %-24s %s" % (severity.upper(), ident, check, detail))

    if args.fail_on != "never":
        threshold = SEVERITY_ORDER.index(args.fail_on)
        if any(SEVERITY_ORDER.index(f[1]) <= threshold for f in findings):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
