# Evaluation report: heldout-v1.json

**Held-out set: read once at tag eval-v1.**

- Read by commit: 8d66ede (clean tree)
- Scored by commit: 8d66ede
- Started: 2026-12-26T13:04:35.010773+00:00; app 0.6.0, prompt extract-v1
- AI services, in order: gemini (gemini-3.8-flash), claude (claude-haiku-5-5)
- Tariff: SRO-279-2026-AnnexC
- Golden set SHA-256: 2054c5c31ac5a70c5df8450500eee2d2a74d5a860f67b69d886eb0e4fcb7030f

## Fields

| Fields | Matching |
| --- | --- |
| All scored fields | 1261 of 1261 |
| Printed fields only | 1169 of 1169 |
| Header | 134 of 134 |
| Meter rows | 70 of 70 |
| Usage history | 338 of 338 |
| Charge and tax rows | 550 of 550 |
| Totals and balances | 169 of 169 |

Lists are compared by position, so one missed row can count as many wrong fields.

### Per bill

| Bill | Status | Read by | Fields | Expected | Got |
| --- | --- | --- | --- | --- | --- |
| ho-01 | read | gemini | 94 of 94 | ok | ok |
| ho-02 | read | gemini | 104 of 104 | ok | ok |
| ho-03 | read | gemini | 89 of 89 | ok | ok |
| ho-04 | read | gemini | 99 of 99 | worth_checking | worth_checking |
| ho-05 | read | gemini | 99 of 99 | worth_checking | worth_checking |
| ho-06 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| ho-07 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| ho-08 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| ho-09 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| ho-10 | read | gemini | 99 of 99 | worth_checking | worth_checking |
| ho-11 | read | gemini | 94 of 94 | worth_checking | worth_checking |
| ho-12 | read | gemini | 104 of 104 | refused (tou) | refused (tou) |
| ho-13 | read | gemini | 2 of 2 | refused (not_a_bill) | refused (not_a_bill) |
| ho-14 | read | gemini | 2 of 2 | refused (not_ke) | refused (not_ke) |
| ho-15 | read | gemini | 99 of 99 | refused (multi_month) | refused (multi_month) |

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
| Median time per call | 9.5 s |
| Maximum time per call | 14.6 s |
| Total known cost | $0.062340 |
| Tries with unknown cost | 0 |
| Known cost per bill | $0.004156 (15 bills) |
| Interrupted attempts (calls and cost unknown) | 0 |

### Attempts without an answer

None.
