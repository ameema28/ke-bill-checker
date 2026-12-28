# Privacy note + disclaimer (exact text used in the app and in HOW_IT_WORKS.md)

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
Shown above the correction form, after a bill has been read. Text written 25 Dec 2026; the second line changed with F4 (0.6.0), it said "Rates are not compared with the official tariff yet." before. A test compares every line below with the page (`tests/integration/test_page_f3.py`).

- Your corrections are sent to our server for the checks and are not saved.
- We compare the per-unit rate and the fixed charge with the official tariff. Other charges and taxes are only checked as sums.

## Privacy note, TEST VERSION (F1) — no longer shown
Shown from F1 until M2 slice C, while uploads were only checked for type and size. Kept for the record.

**Your bill stays private.**
- Before uploading, cover your name, address, account number and CNIC (if shown).
- Test version: your file is only checked for type and size. It is not sent to any AI service.
- Your file is not saved. It stays in memory and is dropped after the check.
- Our log keeps only technical details (request id, file size, file type, status, time taken), never your file's name or contents.
- Please don't upload anyone else's bill without their permission.

## Report page (F4, shown from 0.6.0)
Shown under every report (not under a refusal). Draft of 21 Nov 2026, made exact for F4 on 25 Dec 2026: "the main rates" became "the per-unit rate and the fixed charge", and the sentence "Rate rules as of {rules_as_of}; source: {source_title}." became two lines of the report itself (below). A test compares every line below with the page (`tests/integration/test_page_f4.py`).

- This report checks the arithmetic on your bill and compares the per-unit rate and the fixed charge with the official tariff we have loaded.
- It is information only, not financial or legal advice, and it can be wrong (for example if a number was misread).
- For an official answer, contact K-Electric (118) or NEPRA.

When a tariff was used, the report also shows, from the report's `tariff`: "Source: <source_title>" (a link, https only) and "Rules as of <date>" (e.g. 25 Dec 2026).
When a tariff was used but the rupee comparison could not be made: "We could not work out the difference in rupees because a number or a row is missing."
The estimate line always starts with "Estimate:". A negative difference keeps its minus sign; no word such as "undercharged" is added.
Since F4 slice 1 the API adds this sentence to R1's message whenever the tariff was used (Amy's choice, 25 Dec 2026), so the page shows it under R1 without a duplicate: "We use the word Protected as printed on the bill. We do not check whether you qualify."

## The page in 4 steps (F6, shown from 0.7.0)
Text approved 26 Dec 2026 (ADR-022). The F2 privacy note above stays word for word, in the closed block "What happens to your bill". A test compares every line below with the page (`tests/integration/test_page_f6.py`).

- Cover your personal details first. Only the covered picture is sent to the AI service. We never save your bill.
- I covered my personal details, or I agree that what is visible is sent to the AI service.
- You have not covered anything yet.
- A PDF can't be covered here. The whole file is sent to the AI service, with everything printed on it.
- This page needs JavaScript to cover your personal details before anything is sent. Without JavaScript nothing can be sent.
- The numbers add up, and your unit rate and fixed charge match the official rates.
- First compare these numbers with your bill. If they are right, you can ask K-Electric about them.
- Based on the numbers you confirmed.

Where each line stands: the first above the buttons of step 1; the second is the tick box that is needed before "Read my bill"; the third next to it while a photo has no black box; the fourth in step 2 for a PDF; the fifth only when JavaScript is off; the last three with the result (the last one under every report, together with the F4 lines, not under a refusal).

## The message to K-Electric (F5, shown from 0.8.0)
Text approved 27 Dec 2026 (ADR-023). A test compares every line below with the page (`tests/integration/test_page_f5.py`).

Block 1, "Ask K-Electric about it" (only when something is "Worth checking"):
- To write the message, the numbers you confirmed are sent to our server again. They are not saved.
- I compared these numbers with my bill.
- Fill in the words in [brackets]. What you type here stays in your browser and is not sent to us.
- This draft lists only the items our checks flagged. Review it before sending. The app never sends anything for you.
- On this bill you were charged less than the official rates give. If K-Electric corrects it, you may have to pay more.
- Many points at once often mean that a number was misread. Please compare your bill again before you send this.

After a copy button was pressed (both blocks):
- Copied.
- Copied. Don't forget the words in [brackets].
- Please copy the marked text yourself.

Block 2, "My problem is something else" (under every report, not under a refusal):
- Our checks can't see everything, for example a payment that is missing or a reading that is not what your meter shows. You can write your own message here. Our checks did not confirm anything in it.

"Where to send it" (once, below both blocks):
- First contact K-Electric:
- Email: customer.care@ke.com.pk
- Phone: 118 or (021) 99000. WhatsApp: 0348-0000118
- Your Customer Care Centre: see the top of the back page of your bill
- Don't wait: the back of the bill (line 5) names a limit of 14 days for corrections.
- If K-Electric does not solve it, the back of the bill names these offices:
- NEPRA Regional Office: Office 706, 7th floor, Balad Trade Centre, Bahadurabad, Karachi. App: NEPRA Asaan Approach
- Wafaqi Mohtasib (federal ombudsman): www.mohtasib.gov.pk, 021-99202107
- Contact details checked on 27 Dec 2026.

Where each line stands: the first before the tick box; the second is the tick box that is needed before "Write my message"; the third and fourth above the message (the third in block 2 too); the fifth only when the official rates give more than Rs 1 more than the bill; the sixth only with 5 points or more.

Sources of the contact details: K-Electric's Contact Us page (https://ke.com.pk/?p=6503) for the email, 118, (021) 99000 and WhatsApp; the back page of a KE bill issued in Sep-26 for the Customer Care Centre, NEPRA and the Wafaqi Mohtasib. The sentence about 14 days came with 0.9.0 (28 Dec 2026); its source is line 5 on the back page of the bill, read by Amy. The page makes no promise about how these offices work.

The general message of block 2. Subject: "Question about my electricity bill for [bill month]". Text:

```
Dear K-Electric Customer Care,

I am writing about my electricity bill for [bill month]. I have a question about this:

[describe your problem in one or two sentences]

Could you please check this and let me know the result? If something needs to be corrected, please send me a corrected bill.

Thank you,
[your name]
Account number: [your account number]
Phone: [your phone number]
```

If the request for the message fails, the page says: "The message could not be written. Please check your connection and try again." If the server answers with an error, its own sentence is shown.
The server's sentence when nothing is flagged (`app/services/complaint.py`): "Our checks flagged nothing on this bill, so there is nothing to ask about."
The message itself asks and does not accuse. Never in it: "error by K-Electric", "overcharged", "undercharged", "refund", "proof", "guaranteed", "fraud", "illegal". Our tax estimate is never in it: it is not a number from the bill.

## The new look (shown from 0.9.0)
Text approved 28 Dec 2026 (ADR-024). Shown in step 1 under "A JPEG or PNG photo, ...", only on a device with a mouse. A test compares the line below with the page (`tests/integration/test_page_look.py`).

- To take a photo, open this page on your phone. Or take the photo with your phone, send it to this laptop and choose it here.
