"""Second pre-measurement fix of eval/golden_set_v1.json (8 Dec 2026): the LPS base.

Why: the golden set assumed Late Payment Surcharge (LPS) = 5% / 10% of
"Electricity Charges for current month" (the total after taxes). A check on
3 real Oct-26 KE bills showed LPS 5% = 5% of "Electricity Charges" (the
subtotal BEFORE taxes), rounded to 2 decimals, on all 3 bills (exact match).
Nothing had been measured on v1, so fixing in place is still allowed.

What it changes, for every case that has a bill:
  lps_5_amount  = round(electricity_charges * 0.05, 2) + injected error (if any)
  lps_10_amount = round(electricity_charges * 0.10, 2) + injected error (if any)
  amount_payable_with_5_lps / _10_lps = amount_payable_within_due_date + LPS
The two A5 test cases keep their deliberate mistake (dev-08: LPS 10% is
Rs 100 too high; ho-08: LPS 5% is Rs 60 too high), so expected answers stay
the same. The script measures each old mistake instead of hard-coding it,
and stops if it finds any mistake it doesn't expect.

Run once from the repo root:  python tools/fix_golden_v1_lps.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

GOLDEN = Path("eval/golden_set_v1.json")
FROZEN = Path("eval/FROZEN.sha256")
OLD_SHA = "8c34d757ad6ba24bf03ddb9625719bf29e6ac168c8ea15ed1f959738f511d863"
TODAY = "2026-12-08"
EXPECTED_INJECTED_ERRORS = {("dev-08", "lps_10_amount"): 100.0,
                            ("ho-08", "lps_5_amount"): 60.0}
RATES = {"lps_5_amount": 0.05, "lps_10_amount": 0.10}
PAYABLE_FIELD = {"lps_5_amount": "amount_payable_with_5_lps",
                 "lps_10_amount": "amount_payable_with_10_lps"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def r2(x: float) -> float:
    # "+ 0.0" turns -0.0 into 0.0 so the JSON never shows "-0.0".
    return round(x + 0.0, 2)


def fix_case(case: dict) -> None:
    bill = case["bill"]
    for field, rate in RATES.items():
        # How far the old value was from the OLD (wrong) rule = the injected error.
        old_correct = r2(bill["current_month_total"] * rate)
        injected = r2(bill[field] - old_correct)
        expected = EXPECTED_INJECTED_ERRORS.get((case["id"], field), 0.0)
        assert injected == expected, f"{case['id']} {field}: unexpected offset {injected}"

        new_lps = r2(r2(bill["electricity_charges"] * rate) + injected)
        bill[field] = new_lps
        bill[PAYABLE_FIELD[field]] = r2(bill["amount_payable_within_due_date"] + new_lps)


def main() -> None:
    current = sha256(GOLDEN)
    if current != OLD_SHA:
        raise SystemExit(f"Not the expected file (sha {current}). Nothing changed.")

    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for case in data["cases"]:
        if case["bill"] is not None:
            fix_case(case)

    data["assumptions"] = [
        a for a in data["assumptions"] if not a.startswith("LPS 5%/10% are computed")
    ] + [
        "LPS 5%/10% = 5%/10% of 'Electricity Charges' (subtotal before taxes), rounded "
        "to 2 decimals. Confirmed on 3 real Oct-26 KE bills on 2026-12-08 (exact match "
        "on all 3). Amount payable with LPS = amount payable within due date + LPS."
    ]
    data["changelog"].append({
        "date": TODAY,
        "change": "Pre-measurement fix 2 (no results existed): LPS base corrected from "
                  "'Electricity Charges for current month' to 'Electricity Charges' "
                  "after checking 3 real bills; LPS and 'payable with LPS' recomputed in "
                  "all bill cases; dev-08/ho-08 keep their injected errors. Expected "
                  f"answers unchanged. Previous sha256 {OLD_SHA}.",
    })

    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    GOLDEN.write_bytes(text.encode("utf-8"))  # LF line endings on every OS
    new_sha = sha256(GOLDEN)
    FROZEN.write_text(new_sha + "\n", encoding="utf-8", newline="\n")
    print(f"New SHA-256: {new_sha}")


if __name__ == "__main__":
    main()
