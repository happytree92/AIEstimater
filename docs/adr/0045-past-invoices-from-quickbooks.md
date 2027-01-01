# ADR-0045: Load past invoices from one file into a table of their own

- Status: Proposed
- Date: 2026-12-24T08:32Z
- Decided by: Agent-proposed
- PR: roadmap change, the QuickBooks import, part 2
- Changes: ADR-0043, where a past job's vehicle is entered by the owner. It may now also come from the file's own columns or be proposed by the app, and be confirmed by the owner

## Context

Past jobs come in as pairs of PDFs, one by one, with corrections by hand. The Owner has them as a CSV file and wants the import first (D-102). A pair needs two PDFs and an estimate. Version 0.11.0 reads that estimate from every approved pair, so an invoice without one would break it. The file also holds customer details, and it will be loaded again as it grows.

## Options considered

1. Store the invoices as pairs without PDFs. One place for all past jobs, but the columns would have to change, and the version before couldn't read them.
2. A table of their own, only for invoices from a file. Older versions don't know it and work as before. What uses past jobs has to read from two places.
3. Keep the file and read it when needed. No table, but then customer details are stored.

## Decision

Option 2: the table `past_invoices` (migration 0013).

- **Customer columns are never read.** The file isn't stored. Phone numbers with an area code, e-mail addresses and VINs in descriptions are replaced first. Logs and errors show no cell. Checking and saving answer only invoice numbers, and the list shows items and descriptions to administrators only.
- **A check, then a confirmation.** Only the file that was checked can be confirmed. A confirmation saves everything or nothing.
- **Again is safe.** An invoice is known by its number. A saved one is never overwritten: if the file says something else, it is listed. If another version of the reader saved it, only its day and sums are compared.
- **A pair of PDFs wins.** Its invoice is skipped and listed, also if the pair was rejected.
- **Doubts are kept, not solved.** Possible duplicates are saved and listed. Invoices that share an estimate are flagged, in either file.
- **The owner decides what counts.** An invoice can be left out and taken back. A file doesn't change that.
- **Quotes read both sources in one place,** `history.past_jobs`, the newest day first. A pair has the
  day of the same saved invoice, or else of our own PDF. Without either it comes last. Hours and prices follow ADR-0042.
- **One job counts once.** An approved or waiting pair wins over the same invoice number, and over a possible
  copy of it. A rejected pair doesn't. Of possible copies among the invoices only the first counts.
- **What is doubtful lends nothing:** a flagged row, a kind that isn't clear, and the hours of an invoice that
  shares its estimate. The kinds are guessed again for each quote. An invoice number names no work.
- **No cache of the invoices.** Each message asks the database only for the rows that it may need. A cache would
  have to know about every change, and the first message after a start would still read everything. Only what a
  short text names is kept in memory (`similar.py`, `past_invoices.py`), for 4,096 texts each, because that never changes.
- **One confirmation at a time.** It locks the table against other changes while it compares and saves. Reading goes on.

## Consequences

- Easier: hundreds of past jobs in one step, and again next month.
- Harder: whatever learns from past jobs reads two sources and must count an invoice once if both hold it.
  The search, Job history and templates still read only pairs.
- A name in a description is kept, because nothing recognizes it. The instructions ask to check for names.
- **Text from the file can reach the AI and another customer's quote.** The description and the part number of a
  row that gives a price become the name of a line. The AI in the chat sees them, and hours that are suggested, and
  the PDF can show them. Customer and price columns, notes and invoice numbers don't go to the AI.
- An invoice that was corrected in QuickBooks can be replaced since 0.15.0, if the owner says so. What was left out
  stays left out, and a vehicle that the saved one has stays too.
- Since 0.15.0 the ordinary Sales by Product/Service Detail export loads too. It has no tax. It names a product only above
  its rows, where another report names the customer. So that name counts only if the title says products, the customer
  stands in every row, and no such name is a customer's. For this alone that column is compared, and nothing of it is kept.
- **A downgrade below 0013 deletes the imported invoices,** and what the owner left out. Loading the file again brings back only the invoices. Going back to the version before needs no downgrade.
- How we would know this was wrong: the owner has to load the same invoices as PDFs too, or many invoices are listed as changed that nobody corrected.
