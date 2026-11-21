# KE Bill Checker

KE Bill Checker is a QA-focused capstone project. It reads a photo of a K-Electric residential electricity bill, pulls out only the non-personal numbers (units, rates, charges, taxes, totals), and checks them: does the arithmetic add up, and do the rates match the official tariff (SRO)? Quality is measured against a frozen golden set of 30 synthetic test cases (`eval/golden_set_v1.json`). Synthetic bill images are generated from that set, so each image and its expected answer always agree.

**Status: scaffold**

## Setup (Windows, PowerShell)

1. Create and activate a virtual environment (once):
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
2. Install the pinned packages:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and put your own key in `.env`. Never commit `.env`.
4. Run the tests:
   ```powershell
   python -m pytest -v
   ```
5. Generate the synthetic bill images (they go into `eval/images/`, which git ignores):
   ```powershell
   python tools/make_bill_images.py --split all --out eval/images
   ```

Fonts: the generator uses only Pillow's built-in default font, so there's nothing to download.
