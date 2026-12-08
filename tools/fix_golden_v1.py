"""One-time, pre-measurement fix of eval/golden_set_v1.json (8 Dec 2026).

Why a script instead of hand edits: every change is visible in code review,
the old file is verified by its hash first, and the new hash is printed and
saved, so nobody has to trust a copy-paste.

What it changes (nothing has been measured on v1, so fixing in place is allowed):
  1. Adds top-level sources, rules_as_of, changelog; sets frozen_on to today.
  2. dev-12 and ho-12 (ToU refusals): replaces the single "Variable Upto ... Units"
     row with realistic Off Peak + Peak rows, then recomputes every total the same
     way the generator did (ED 1.5%, sales tax 18%, MUCT 100, LPS 5%/10%).
     Expected answers stay the same (refused / tou).

Run once from the repo root:
    python tools/fix_golden_v1.py
It refuses to run on any file except the original (hash check), so running it
twice does nothing harmful.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

GOLDEN = Path("eval/golden_set_v1.json")
FROZEN = Path("eval/FROZEN.sha256")
OLD_SHA = "ce1ff3f021f3da518e417ee20f653ff02cb9dde4f54b8ae6d3055006367f414b"
TODAY = "2026-12-08"

# ToU rates are the HINTS seen on real Sep-26 bills (BILL_LAYOUT.md), not
# official facts. They are never rate-checked: ToU bills are refused.
OFF_PEAK_RATE = 34.53
PEAK_RATE = 46.85


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def r2(x: float) -> float:
    return round(x + 0.0, 2)


def recompute_totals(bill: dict) -> None:
    """Same rules the original generator used. Asserted on the old values first."""
    ec = r2(sum(row["amount"] for row in bill["charge_rows"]))
    bill["electricity_charges"] = ec
    for row in bill["tax_rows"]:
        if row["kind"] == "electricity_duty":
            row["amount"] = r2(ec * 0.015)
        elif row["kind"] == "sales_tax":
            row["amount"] = r2(ec * 0.18)
        # MUCT stays a flat 100
    taxes = r2(sum(row["amount"] for row in bill["tax_rows"]))
    bill["taxes_and_duties"] = taxes
    total = r2(ec + taxes)
    bill["current_month_total"] = total
    bill["current_bill_amount"] = total
    bill["amount_payable_within_due_date"] = total
    bill["lps_5_amount"] = r2(total * 0.05)
    bill["lps_10_amount"] = r2(total * 0.10)
    bill["amount_payable_with_5_lps"] = r2(total + bill["lps_5_amount"])
    bill["amount_payable_with_10_lps"] = r2(total + bill["lps_10_amount"])


def check_rules_match_original(bill: dict) -> None:
    """Prove recompute_totals() reproduces the original numbers before we use it."""
    before = json.dumps(bill, sort_keys=True)
    copy = json.loads(before)
    recompute_totals(copy)
    assert json.dumps(copy, sort_keys=True) == before, (
        "Recompute rules don't reproduce the original totals; stop and ask in chat."
    )


def make_tou(bill: dict) -> None:
    meters = {m["register_name"]: m["units_kwh"] for m in bill["meter_rows"]}
    off, peak = meters["Energy - Off Peak"], meters["Energy - Peak"]
    new_rows = []
    for row in bill["charge_rows"]:
        if row["kind"] == "variable":
            new_rows.append({"kind": "variable", "label": "Variable Off Peak",
                             "units": off, "rate": OFF_PEAK_RATE,
                             "amount": r2(off * OFF_PEAK_RATE)})
            new_rows.append({"kind": "variable", "label": "Variable Peak",
                             "units": peak, "rate": PEAK_RATE,
                             "amount": r2(peak * PEAK_RATE)})
        else:
            new_rows.append(row)
    bill["charge_rows"] = new_rows
    recompute_totals(bill)


def main() -> None:
    current = sha256(GOLDEN)
    if current != OLD_SHA:
        raise SystemExit(f"Not the original v1 file (sha {current}). Nothing changed.")

    data = json.loads(GOLDEN.read_text(encoding="utf-8"))

    for case in data["cases"]:
        if case["id"] in ("dev-12", "ho-12"):
            check_rules_match_original(case["bill"])
            make_tou(case["bill"])

    # Rebuild the header in a fixed, readable order.
    header = {
        "name": data["name"],
        "version": "v1",
        "status": "FROZEN",
        "frozen_on": TODAY,
        "rule": "Never edit after freeze. Fixes go into a new version file (v2) "
                "with a changelog; v1 results stay reported.",
        "tariff_source": data["tariff_source"],
        "rules_as_of": "2026-11-21",
        "rules_as_of_note": "Date we last confirmed no newer KE residential base-rate "
                            "SRO than S.R.O. 279(I)/2026. Expected R1/R2 answers are "
                            "only valid for these rules.",
        "sources": [
            {"title": "S.R.O. 279(I)/2026 dated 12-02-2026, Annex-C (GoP Applicable "
                      "Schedule of Tariff for K-Electric Consumers)",
             "publisher": "Ministry of Energy (Power Division) / NEPRA",
             "url": "TODO: exact nepra.org.pk PDF link (tariffs/SOURCES.md)"},
            {"title": "NEPRA decision, rationalization of tariff of XWDISCOs and "
                      "K-Electric (TRF-100), 11-02-2026",
             "publisher": "NEPRA",
             "url": "https://www.nepra.org.pk/tariff/Tariff/Ex-WAPDA%20DISCOS/2026/"
                    "TRF-100%20XWDISCOS%20AND%20KE%20RATIONALIZATION%20OF%20TARIFF"
                    "%2011-02-2026%202935-57.pdf"},
        ],
        "assumptions": data["assumptions"] + [
            "ToU cases (dev-12, ho-12) use Off Peak 34.53 / Peak 46.85 Rs/kWh, seen on "
            "real Sep-26 bills; illustrative only, never rate-checked (ToU is refused). "
            "Row labels 'Variable Off Peak' / 'Variable Peak' are a guess until a real "
            "ToU bill is seen.",
        ],
        "changelog": [
            {"date": "2026-11-21", "change": "v1 written; expected results verified by an "
             "independent script (0 mismatches). Not committed, not measured."},
            {"date": TODAY, "change": "Pre-measurement fix (no results existed): added "
             "sources, rules_as_of, changelog; dev-12 and ho-12 now have Off Peak + Peak "
             "charge rows and recomputed totals. Expected answers unchanged. "
             f"Old sha256 {OLD_SHA}."},
        ],
        "check_values": data["check_values"],
        "cases": data["cases"],
    }

    text = json.dumps(header, indent=1, ensure_ascii=False) + "\n"
    GOLDEN.write_bytes(text.encode("utf-8"))  # LF line endings on every OS
    new_sha = sha256(GOLDEN)
    FROZEN.write_text(new_sha + "\n", encoding="utf-8", newline="\n")
    print(f"New SHA-256: {new_sha}")
    print("Now: run pytest, then commit golden_set_v1.json + FROZEN.sha256 together.")


if __name__ == "__main__":
    main()
