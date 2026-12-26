# Evaluation report: dev-run1.json

**Dev set: used for tuning, not blind.**

- Read by commit: 2602c56 (clean tree)
- Scored by commit: 2602c56
- Started: 2026-12-26T11:50:51.758267+00:00; app 0.6.0, prompt extract-v1
- AI services, in order: gemini (gemini-3.8-flash), claude (claude-haiku-5-5)
- Tariff: SRO-279-2026-AnnexC
- Golden set SHA-256: 2054c5c31ac5a70c5df8450500eee2d2a74d5a860f67b69d886eb0e4fcb7030f

## Fields

| Fields | Matching |
| --- | --- |
| All scored fields | 1251 of 1251 |
| Printed fields only | 1159 of 1159 |
| Header | 134 of 134 |
| Meter rows | 70 of 70 |
| Usage history | 338 of 338 |
| Charge and tax rows | 540 of 540 |
| Totals and balances | 169 of 169 |

Lists are compared by position, so one missed row can count as many wrong fields.

### Per bill

| Bill | Status | Read by | Fields | Expected | Got |
| --- | --- | --- | --- | --- | --- |
| dev-01 | read | gemini | 99 of 99 | ok | ok |
| dev-02 | read | gemini | 94 of 94 | ok | ok |
| dev-03 | read | gemini | 94 of 94 | ok | ok |
| dev-04 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| dev-05 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| dev-06 | read | gemini | 99 of 99 | worth_checking | worth_checking |
| dev-07 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| dev-08 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| dev-09 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| dev-10 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| dev-11 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| dev-12 | read | gemini | 104 of 104 | refused (tou) | refused (tou) |
| dev-13 | read | gemini | 2 of 2 | refused (not_a_bill) | refused (not_a_bill) |
| dev-14 | read | gemini | 2 of 2 | refused (not_ke) | refused (not_ke) |
| dev-15 | read | gemini | 99 of 99 | refused (multi_month) | refused (multi_month) |

## Checks

The readings go into the checks without any correction by a person.

| Count | Result |
| --- | --- |
| Errors caught | 8 of 8 |
| Missed errors: the app said OK | 0 of 8 |
| Missed errors: the app said Can't check | 0 of 8 |
| Missed errors: no result | 0 of 8 |
| False alarms | 0 of 91 |
| Not checked: the app said Can't check | 0 of 91 |
| Not checked: no result | 0 of 91 |
| Right row named | 3 of 3 |
| Overall result right | 11 of 11 |
| Refusals right (status and reason) | 4 of 4 |

## False alarms and missed errors

None.

## All field differences

None.

## Invented values

Values in fields that are not printed on the images.

None.

## Calls, time and cost

| Measure | Value |
| --- | --- |
| Calls | 15 |
| Call outcomes | ok 15 |
| Retries | 0 |
| Bills read by | gemini 15 |
| Median time per call | 8.3 s |
| Maximum time per call | 15.6 s |
| Total known cost | $0.061813 |
| Tries with unknown cost | 0 |
| Known cost per bill | $0.004121 (15 bills) |
| Interrupted attempts (calls and cost unknown) | 0 |

### Attempts without an answer

None.
