# risk-exception-register

A check of a risk exception register for the entries that quietly became permanent.

Every risk acceptance is a decision with an end date. The end date is the first
thing to be forgotten: the exception stays open, the finding stays unfixed, the
register still says approved, and two years later nobody can say who accepted the
risk or why. This tool reads a register export and reports the entries that need a
decision now.

Educational prototype by Dahoba. Initial code is AI-assisted. It reads a JSON
export and has not been run against a real exception register.

## What it reports

| Check | Severity | Meaning |
| --- | --- | --- |
| `expired` | critical for high or critical risk, otherwise high | The exception expired and is still open |
| `no-expiry` | high for high or critical risk, otherwise medium | Open exception with no end date, which is a permanent acceptance |
| `no-compensating-control` | high | High or critical risk accepted with nothing recorded to reduce it |
| `expiring-soon` | medium | Expires inside the warning window |
| `no-owner` | medium | No owner recorded |
| `no-approver` | medium | No approving person recorded |
| `expiry-before-approval` | medium | The expiry date is earlier than the approval date |
| `unreadable-expiry` | high | The expiry value cannot be parsed as a date |

Closed, remediated, withdrawn, expired and rejected entries are skipped. Anything
else, including a blank status, is treated as open.

## Input format

```json
{
  "exceptions": [
    {"id": "EXC-002", "control": "ECC 2-2", "risk": "high", "owner": "identity",
     "approved_by": "ciso", "approved_on": "2026-02-10", "expires_on": "2026-11-30",
     "compensating_control": "session recording on the shared admin account",
     "status": "open"}
  ]
}
```

Dates are read as `YYYY-MM-DD`, `DD/MM/YYYY` or `YYYY/MM/DD`. A bare list of
entries is also accepted.

`sample-exceptions.json` has six entries: one healthy, one high-risk exception
that expired a month ago, one critical exception with no owner, no end date and no
compensating control, one expiring inside the window, one with no approver and an
expired date, and one closed entry that should be skipped.

## Usage

```
python3 risk_exception_register.py sample-exceptions.json --as-of 2026-12-29
```

Output on the sample file:

```
risk-exception-register: 5 open exception(s), 7 finding(s)  critical 1 | high 3 | medium 3, as of 2026-12-29
  CRITICAL EXC-002                expired                  expired 29 day(s) ago on 2026-11-30 and still open
  HIGH     EXC-003                no-compensating-control  high or critical risk accepted with no compensating control recorded
  HIGH     EXC-003                no-expiry                open exception with no end date; an acceptance without a date is permanent
  HIGH     EXC-005                expired                  expired 14 day(s) ago on 2026-12-15 and still open
  MEDIUM   EXC-003                no-owner                 no owner recorded for the exception
  MEDIUM   EXC-004                expiring-soon            expires in 22 day(s) on 2027-01-20
  MEDIUM   EXC-005                no-approver              no approving person recorded; an exception nobody approved is not a decision
```

Options:

```
--as-of YYYY-MM-DD   review date (default: today)
--warn-days N        warn this many days before expiry (default: 30)
--json               findings as JSON
--fail-on LEVEL      exit 1 when a finding at or above this level exists
                     (default: high; use never to always exit 0)
```

Exit codes: `0` clean or below the threshold, `1` findings at or above the
threshold, `2` the register could not be read.

## Where it fits

Run it monthly and put the expired and no-expiry entries in front of whoever
approved them. The check that earns its place is `no-expiry`: a risk acceptance
with no end date is not a decision, it is an omission that everyone has agreed to
stop mentioning.

`[TO FILL: where the exception register lives and who owns the monthly review]`

## Limits

- It checks the register, not reality. An exception can be marked closed while the
  finding is still open in the scanner.
- It does not judge whether a compensating control works, only whether one is
  recorded.
- Severity comes from the `risk` column. If that column is stale, the priorities
  are stale.
- A clean report means the dates and owners are current, not that the accepted
  risks are acceptable.
- Not production tooling: no database, no access control, no history of who
  changed which field.

## Tests

```
python3 -m unittest -v test_risk_exception_register
```

CI runs the tests and the sample check on every push
(`.github/workflows/tests.yml`). `[VERIFY: test count and local run result]`
`[VERIFY: CI run status]`

## Related

- `control-evidence-map` tracks the evidence per control, which is what an
  exception is standing in for.
- `vuln-sla-check` covers remediation deadlines; this tool covers the acceptances
  that replaced them.
- `supplier-register-check` does the same staleness check for third parties.
