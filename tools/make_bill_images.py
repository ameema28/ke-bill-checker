"""Turn the frozen golden set into synthetic bill images (PNG).

Usage:
    python tools/make_bill_images.py --split dev|heldout|all --out eval/images

Every image carries a diagonal watermark and uses placeholder text
("XXXXXXXX") wherever a real bill would show personal data.

Three functions are left as TODOs for you (format_amount, draw_table, load_cases).
Until you write them, the script and tests/test_images.py fail with NotImplementedError.
"""
from __future__ import annotations

import argparse
import random
import sys
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Running "python tools/make_bill_images.py" puts only tools/ on the import path.
# Add the repo root so "from app.schemas import ..." works.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.schemas import BillRecord  # noqa: E402  (import must come after the sys.path fix)

# ---------------------------------------------------------------- constants
WIDTH, HEIGHT = 1240, 1754          # A4 portrait at ~150 dpi
MARGIN = 50
CONTENT_W = WIDTH - 2 * MARGIN      # 1140 px usable width
ROW_HEIGHT = 32                     # height of every table row (header included)
CELL_PAD = 6                        # gap between a cell border and its text
GOLDEN_PATH = REPO_ROOT / "eval" / "golden_set_v1.json"
WATERMARK = "SYNTHETIC TEST BILL - NOT ISSUED BY K-ELECTRIC"
KE_HEADER = "K-Electric - Residential Bill (synthetic test layout)"
PLACEHOLDER = "XXXXXXXX"

# Pillow's built-in scalable font (Pillow >= 10.1). Nothing to download.
FONT = ImageFont.load_default(size=20)
FONT_SMALL = ImageFont.load_default(size=17)
FONT_H2 = ImageFont.load_default(size=24)
FONT_TITLE = ImageFont.load_default(size=30)
FONT_WATERMARK = ImageFont.load_default(size=58)

BLACK = (0, 0, 0)
GREY = (110, 110, 110)
LIGHT = (225, 225, 225)


# ====================================================================
# TODO (you): the three functions below. Keep the signatures.
# ====================================================================

def format_amount(x):
    # None means "blank on the bill"
    if x is None:
        return ""
    # , = thousands separator, .2f = exactly 2 decimals -> "1,054.00"
    return f"{x:,.2f}"


def load_cases(path, split):
    if split not in ("dev", "heldout", "all"):
        raise ValueError(f"split must be dev, heldout or all, got {split!r}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    cases = data["cases"]
    if split != "all":
        cases = [c for c in cases if c["split"] == split]
    for c in cases:
        if c["bill"] is not None:
            BillRecord.model_validate(c["bill"])  # raises if the bill breaks the schema
    return cases


def draw_table(draw, top_left, columns, rows, col_widths):
    x0, y0 = top_left
    all_rows = [columns] + list(rows)  # header first, then data rows
    for i, row in enumerate(all_rows):
        y = y0 + ROW_HEIGHT * i
        x = x0
        for col, (cell, width) in enumerate(zip(row, col_widths)):
            draw.rectangle([x, y, x + width, y + ROW_HEIGHT], outline="black", width=1)  # cell border
            text = str(cell)
            if col == 0:
                text_x = x + CELL_PAD  # first column = labels: left-aligned
            else:
                # other columns are numbers: right-aligned, same gap from the right border
                text_x = x + width - CELL_PAD - draw.textlength(text, font=FONT)
            draw.text((text_x, y + CELL_PAD), text, font=FONT, fill="black")
            x += width
    return y0 + ROW_HEIGHT * len(all_rows)


# ====================================================================
# Drawing helpers
# ====================================================================

def format_raw(x) -> str:
    """Header values (dates, loads, codes): print as stored in the JSON. None -> ""."""
    return "" if x is None else str(x)


def format_units(x) -> str:
    """Units and readings: drop ".0" when whole, never round. 105.0 -> "105", 105.84 -> "105.84"."""
    if x is None:
        return ""
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x)


def format_rate(x) -> str:
    """Rates: at least 2 decimals, never round. 33.1 -> "33.10", 0.5194 -> "0.5194", 350 -> "350.00"."""
    if x is None:
        return ""
    text = str(x)                        # shortest exact form, e.g. "2.0581"
    whole, _, decimals = text.partition(".")
    return f"{whole}.{decimals.ljust(2, '0')}"  # pad to 2 decimals; longer ones stay as they are


def new_page() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "white")
    return img, ImageDraw.Draw(img)


def draw_label_value(draw, x, y, width, label, value, font=FONT) -> int:
    """Label on the left, value right-aligned at x + width. Returns the next y."""
    draw.text((x, y), label, font=font, fill=BLACK)
    vw = draw.textlength(value, font=font)
    draw.text((x + width - vw, y), value, font=font, fill=BLACK)
    return y + ROW_HEIGHT


def draw_watermark(img: Image.Image) -> Image.Image:
    """Light grey, semi-transparent diagonal text across the page centre."""
    text_w = int(FONT_WATERMARK.getlength(WATERMARK)) + 20
    layer = Image.new("RGBA", (text_w, FONT_WATERMARK.size + 30), (255, 255, 255, 0))
    ImageDraw.Draw(layer).text((10, 10), WATERMARK, font=FONT_WATERMARK, fill=(200, 200, 200, 70))
    layer = layer.rotate(35, expand=True)  # expand=True: grow the layer so corners aren't cut
    base = img.convert("RGBA")
    pos = ((WIDTH - layer.width) // 2, (HEIGHT - layer.height) // 2)
    base.alpha_composite(layer, dest=pos)
    return base.convert("RGB")


def draw_usage_chart(draw, top, history) -> int:
    """13-month bar chart; units printed above each bar. Returns the y below the chart."""
    draw.text((MARGIN, top), "13 Month Usage History (Units)", font=FONT_H2, fill=BLACK)
    chart_top = top + 40
    bar_area_h = 180
    base_y = chart_top + bar_area_h + 24          # leave room for the number above the tallest bar
    values = [m.get("units") for m in history]
    max_units = max([v for v in values if v is not None], default=1) or 1
    slot = CONTENT_W / max(len(history), 1)
    bar_w = slot * 0.6
    for i, month in enumerate(history):
        x0 = MARGIN + i * slot + (slot - bar_w) / 2
        units = month.get("units")
        if units is not None:
            h = bar_area_h * units / max_units
            draw.rectangle([x0, base_y - h, x0 + bar_w, base_y], fill=(90, 90, 90))
            label = format_units(units)
            lw = draw.textlength(label, font=FONT_SMALL)
            draw.text((x0 + (bar_w - lw) / 2, base_y - h - 22), label, font=FONT_SMALL, fill=BLACK)
        mw = draw.textlength(month["month"], font=FONT_SMALL)
        draw.text((x0 + (bar_w - mw) / 2, base_y + 6), month["month"], font=FONT_SMALL, fill=BLACK)
    draw.line([(MARGIN, base_y), (MARGIN + CONTENT_W, base_y)], fill=BLACK, width=1)
    return base_y + 34


# ====================================================================
# Page renderers
# ====================================================================

def render_ke_bill(bill: dict) -> Image.Image:
    """KE-like layout. `bill` is the raw JSON dict (already validated by load_cases)."""
    img, d = new_page()
    y = 36
    d.text((MARGIN, y), KE_HEADER, font=FONT_TITLE, fill=BLACK)
    y += 54

    # --- header box: placeholders on the left, non-personal fields on the right
    box_h = 6 * ROW_HEIGHT + 20
    d.rectangle([MARGIN, y, MARGIN + CONTENT_W, y + box_h], outline=BLACK, width=2)
    left = ["NAME: " + PLACEHOLDER, "ADDRESS: " + PLACEHOLDER,
            "ACCOUNT NO: " + PLACEHOLDER, "CONSUMER NO: " + PLACEHOLDER]
    for i, text in enumerate(left):
        d.text((MARGIN + 14, y + 12 + i * ROW_HEIGHT), text, font=FONT, fill=GREY)
    right = [
        ("Bill Month", format_raw(bill.get("bill_month"))),
        ("Issue Date", format_raw(bill.get("issue_date"))),
        ("Due Date", format_raw(bill.get("due_date"))),
        ("Sanctioned Load (kW)", format_raw(bill.get("sanctioned_load_kw"))),
        ("Connected Load (kW)", format_raw(bill.get("connected_load_kw"))),
        ("Tariff", format_raw(bill.get("tariff_code"))),
    ]
    ry = y + 10
    for label, value in right:
        ry = draw_label_value(d, MARGIN + 600, ry, CONTENT_W - 620, label + ":", value)
    y += box_h + 24

    # --- Electricity You Have Used
    d.text((MARGIN, y), "Electricity You Have Used", font=FONT_H2, fill=BLACK)
    y += 34
    meter_rows = [[r["register_name"], format_units(r.get("previous_reading")),
                   format_units(r.get("current_reading")), format_units(r.get("units_kwh")),
                   format_units(r.get("mdi_kw"))] for r in bill.get("meter_rows", [])]
    y = draw_table(d, (MARGIN, y),
                   ["Register", "Previous Reading", "Current Reading", "Units (kWh)", "MDI (kW)"],
                   meter_rows, [300, 220, 220, 220, 180])
    y += 22

    # --- 13 month usage history
    y = draw_usage_chart(d, y, bill.get("usage_history", []))
    y += 10

    # --- Bill Calculation header
    d.text((MARGIN, y), "Bill Calculation", font=FONT_H2, fill=BLACK)
    y += 34
    calc_header = (f"Reading Date: {format_raw(bill.get('reading_date'))}     "
                   f"No. of Month(s): {format_raw(bill.get('no_of_months'))}     "
                   f"Bill Charge Mode: {format_raw(bill.get('bill_charge_mode'))}")
    d.text((MARGIN, y), calc_header, font=FONT, fill=BLACK)
    y += 36

    # --- charge rows, subtotal, tax rows, subtotal, total
    cols = ["Description", "Units", "Rate", "Amount (Rs)"]
    widths = [520, 180, 180, 260]

    def table_rows(rows):
        return [[r["label"], format_units(r.get("units")), format_rate(r.get("rate")),
                 format_amount(r.get("amount"))] for r in rows]

    y = draw_table(d, (MARGIN, y), cols, table_rows(bill.get("charge_rows", [])), widths)
    y = draw_label_value(d, MARGIN + CELL_PAD, y + 4, CONTENT_W - 2 * CELL_PAD,
                         "Electricity Charges", format_amount(bill.get("electricity_charges")))
    y = draw_table(d, (MARGIN, y), cols, table_rows(bill.get("tax_rows", [])), widths)
    y = draw_label_value(d, MARGIN + CELL_PAD, y + 4, CONTENT_W - 2 * CELL_PAD,
                         "Taxes and Duties", format_amount(bill.get("taxes_and_duties")))
    y = draw_label_value(d, MARGIN + CELL_PAD, y, CONTENT_W - 2 * CELL_PAD,
                         "Electricity Charges for current month",
                         format_amount(bill.get("current_month_total")))
    y += 10
    d.line([(MARGIN, y), (MARGIN + CONTENT_W, y)], fill=BLACK, width=2)
    y += 12

    # --- balances (left column) and payable / LPS (right column)
    col_w = CONTENT_W // 2 - 30
    balances = [
        ("Opening Balance", "opening_balance"),
        ("Payments/Adjustment", "payments_adjustment"),
        ("Previous Dues", "previous_dues"),
        ("Remaining Dues", "remaining_dues"),
        ("Current Bill Amount", "current_bill_amount"),
    ]
    payable = [
        ("Amount Payable within Due Date", "amount_payable_within_due_date"),
        ("Late Payment Surcharge (5%)", "lps_5_amount"),
        ("Late Payment Surcharge (10%)", "lps_10_amount"),
        ("Amount Payable with 5% LPS", "amount_payable_with_5_lps"),
        ("Amount Payable with 10% LPS", "amount_payable_with_10_lps"),
    ]
    ly = ry = y
    for label, key in balances:
        ly = draw_label_value(d, MARGIN, ly, col_w, label, format_amount(bill.get(key)))
    for label, key in payable:
        ry = draw_label_value(d, MARGIN + col_w + 60, ry, col_w, label, format_amount(bill.get(key)))
    return img


def render_other_bill(case_id: str) -> Image.Image:
    """A generic electricity bill from a made-up company.

    random.Random(case_id) gives the same numbers every run for the same case,
    but different numbers for dev-14 and ho-14.
    """
    rng = random.Random(case_id)
    region = rng.choice(["NORTH", "SOUTH", "EAST", "WEST", "CENTRAL"])
    units = rng.randint(120, 290)
    previous = rng.randint(10000, 40000)
    cost = round(units * rng.choice([22.44, 28.91, 33.10]), 2)
    charges = [("Cost of Electricity", cost),
               ("Fuel Price Adjustment", round(units * rng.uniform(1.0, 2.5), 2)),
               ("Meter Rent", 25.00),
               ("Electricity Duty", round(cost * 0.015, 2)),
               ("General Sales Tax", round(cost * 0.17, 2)),
               ("TV Fee", 35.00)]

    img, d = new_page()
    # dark band header: a different look from the KE layout
    d.rectangle([0, 0, WIDTH, 130], fill=(40, 40, 40))
    d.text((MARGIN, 30), f"SAMPLE POWER DISTRIBUTION CO. - {region} REGION", font=FONT_TITLE, fill="white")
    d.text((MARGIN, 76), "Electricity Bill - Domestic", font=FONT_H2, fill=LIGHT)

    y = 170
    for text in ["CONSUMER NAME: " + PLACEHOLDER, "ADDRESS: " + PLACEHOLDER,
                 "REFERENCE NO: " + PLACEHOLDER, "METER NO: " + PLACEHOLDER]:
        d.text((MARGIN, y), text, font=FONT, fill=GREY)
        y += ROW_HEIGHT
    info = [("Billing Month", "Sep-26"), ("Reading Date", "2026-09-04"),
            ("Due Date", "2026-09-20"), ("Tariff", "Domestic D-1")]
    iy = 170
    for label, value in info:
        iy = draw_label_value(d, 700, iy, 490, label + ":", value)
    y = max(y, iy) + 30

    d.text((MARGIN, y), "Meter Reading", font=FONT_H2, fill=BLACK)
    y += 34
    y = draw_table(d, (MARGIN, y), ["Present", "Previous", "Multiplier", "Units Consumed"],
                   [[str(previous + units), str(previous), "1", str(units)]], [285, 285, 285, 285])
    y += 30

    d.text((MARGIN, y), "Charges", font=FONT_H2, fill=BLACK)
    y += 34
    y = draw_table(d, (MARGIN, y), ["Item", "Amount (Rs)"],
                   [[name, format_amount(amount)] for name, amount in charges], [800, 340])
    y += 20
    total = sum(amount for _, amount in charges)
    y = draw_label_value(d, MARGIN, y, CONTENT_W, "TOTAL PAYABLE BY DUE DATE", format_amount(total), FONT_H2)
    draw_label_value(d, MARGIN, y + 8, CONTENT_W, "PAYABLE AFTER DUE DATE",
                     format_amount(round(total * 1.1, 2)), FONT_H2)
    return img


def render_receipt(case_id: str) -> Image.Image:
    """A small shop receipt, drawn as a narrow strip in the middle of the page.

    random.Random(case_id) picks the shop name, items and prices: the same every
    run for the same case, different for dev-13 and ho-13.
    """
    rng = random.Random(case_id)
    shop = rng.choice(["SAMPLE GENERAL STORE", "SAMPLE MINI MART",
                       "SAMPLE CORNER SHOP", "SAMPLE DAILY GROCERY"])
    pool = [("Milk 1L", 250, 320), ("Bread", 180, 260), ("Eggs (12)", 380, 480),
            ("Tea 200g", 550, 750), ("Sugar 1kg", 150, 200), ("Rice 1kg", 300, 420),
            ("Cooking Oil 1L", 550, 700), ("Biscuits", 60, 150), ("Soap", 120, 220),
            ("Lentils 500g", 200, 300)]
    items = [(name, float(rng.randint(lo, hi)))
             for name, lo, hi in rng.sample(pool, rng.randint(4, 6))]
    total = sum(price for _, price in items)
    cash = float((int(total) // 500 + 1) * 500)  # next round 500 note amount above the total

    img, d = new_page()
    x0, x1, y = 380, 860, 220
    w = x1 - x0 - 40
    d.rectangle([x0, y, x1, y + 760], outline=GREY, width=2)
    y += 30
    for text in [shop, "Shop 00, " + PLACEHOLDER, "Tel: " + PLACEHOLDER]:
        tw = d.textlength(text, font=FONT)
        d.text(((x0 + x1 - tw) / 2, y), text, font=FONT, fill=BLACK)
        y += 30
    y += 10
    y = draw_label_value(d, x0 + 20, y, w, "Date: 2026-09-12", "Cashier: XXXX", FONT_SMALL)
    d.line([(x0 + 20, y), (x1 - 20, y)], fill=BLACK)
    y += 14
    for name, price in items:
        y = draw_label_value(d, x0 + 20, y, w, name, format_amount(price))
    d.line([(x0 + 20, y), (x1 - 20, y)], fill=BLACK)
    y += 14
    y = draw_label_value(d, x0 + 20, y, w, "TOTAL", format_amount(total), FONT_H2)
    y = draw_label_value(d, x0 + 20, y + 6, w, "Cash", format_amount(cash))
    y = draw_label_value(d, x0 + 20, y, w, "Change", format_amount(cash - total))
    y += 30
    tw = d.textlength("Thank you! Please visit again.", font=FONT_SMALL)
    d.text(((x0 + x1 - tw) / 2, y), "Thank you! Please visit again.", font=FONT_SMALL, fill=BLACK)
    return img


def render_case(case: dict, out_dir) -> Path:
    """Pick the renderer by document.type, add the watermark, save <id>.png."""
    doc_type = case["document"]["type"]
    if doc_type == "ke_bill":
        img = render_ke_bill(case["bill"])
    elif doc_type == "other_bill":
        img = render_other_bill(case["id"])
    elif doc_type == "not_a_bill":
        img = render_receipt(case["id"])
    else:
        raise ValueError(f"{case['id']}: unknown document type {doc_type!r}")
    img = draw_watermark(img)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{case['id']}.png"
    img.save(path)
    return path


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Draw synthetic bill images from the golden set.")
    parser.add_argument("--split", choices=["dev", "heldout", "all"], required=True)
    parser.add_argument("--out", default=str(REPO_ROOT / "eval" / "images"))
    args = parser.parse_args(argv)

    cases = load_cases(GOLDEN_PATH, args.split)
    for case in cases:
        path = render_case(case, args.out)
        print(f"wrote {path}")
    print(f"{len(cases)} image(s) written to {args.out}")


if __name__ == "__main__":
    main()
