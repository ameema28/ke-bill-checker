# Privacy note + disclaimer (exact text used in the app and README)

## Short banner (every page)
Unofficial — not affiliated with K-Electric. Information only, not financial or legal advice.

## Privacy note, F2 extraction (shown now)
On the page since M2 slice C (25 Dec 2026), in the same change that pointed the form at `/api/v1/bills/extract`. Text written 24 Dec 2026. A test compares every line below with the page (`tests/integration/test_page_f2.py`).

**What happens to your bill**
- To read your bill, we send the whole image or PDF to an AI service: Google Gemini, or Anthropic Claude if Gemini is down. That includes anything printed on it, such as your name and account number. That service's own data policy applies (link in the README).
- So please black out your name, address, account number and CNIC (if shown) before uploading.
- We never extract, store or log personal details. We only read the billing figures (units, charges, taxes, dates).
- We do not save your bill photo or PDF. It stays in memory and is dropped as soon as it has been read.
- We keep a small technical log (time, which AI service, how long it took, cost, success/failure). It never contains numbers or text from your bill.
- Please don't upload anyone else's bill without their permission.

The page also links to the README, which holds the links to both services' data policies.

## Correction form and checks (F3, shown from 0.5.0)
Shown above the correction form, after a bill has been read. Text written 25 Dec 2026. A test compares every line below with the page (`tests/integration/test_page_f3.py`).

- Your corrections are sent to our server for the checks and are not saved.
- Rates are not compared with the official tariff yet.

## Privacy note, TEST VERSION (F1) — no longer shown
Shown from F1 until M2 slice C, while uploads were only checked for type and size. Kept for the record.

**Your bill stays private.**
- Before uploading, cover your name, address, account number and CNIC (if shown).
- Test version: your file is only checked for type and size. It is not sent to any AI service.
- Your file is not saved. It stays in memory and is dropped after the check.
- Our log keeps only technical details (request id, file size, file type, status, time taken), never your file's name or contents.
- Please don't upload anyone else's bill without their permission.

## Report page (F4) — not shown yet
Since F4 slice 1 the API adds this sentence to R1's message whenever the tariff was used (Amy's choice, 25 Dec 2026), so the page shows it under R1 without a duplicate: "We use the word Protected as printed on the bill. We do not check whether you qualify."

This report checks the arithmetic on your bill and compares the main rates with the official tariff we have loaded. It is information only, not financial or legal advice, and it can be wrong (for example if a number was misread). Rate rules as of {rules_as_of}; source: {source_title}. For an official answer, contact K-Electric (118) or NEPRA.

## Complaint draft note (F5)
This draft lists only the items our checks flagged. Review it before sending. The app never sends anything for you.
