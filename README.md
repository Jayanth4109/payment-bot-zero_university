# Payment Bot MCP Server

A Python MCP server that exposes exactly three payment decision tools:
`schedule_payment`, `place_hold`, and `send_to_approval_queue`.

`schedule_payment` performs the required safety check before scheduling: the invoice
vendor ID must identify an approved vendor, and every bank detail supplied in the
invoice must match that vendor's master record. Missing vendors, missing bank data,
or mismatches result in `place_hold`; no schedule decision is recorded.

## Setup

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e .
export INVOICES_CSV=/path/to/current_month_invoices.csv
export VENDOR_MASTER_CSV=/path/to/vendor_master.csv
export PAYMENT_DECISIONS_FILE=./payment-decisions.jsonl
payment-bot-mcp
```

The server uses stdio transport. Configure your MCP client to launch
`payment-bot-mcp` with those environment variables.

## CSV columns

Invoice rows need `invoice_id` and `vendor_id`. Vendor master rows need
`vendor_id`. Bank columns are detected by normalized names containing `bank`,
`account`, `routing`, `iban`, `swift`, or `bic`; a bank column is checked only
when present in both records. Column names are case-insensitive and spaces or
punctuation are ignored. If there are no comparable bank columns, scheduling
is held for safety.

Optional conventional invoice fields (`amount`, `currency`, `due_date`) are
included in the scheduled decision record. Decisions append as JSON Lines; this
server records a decision and does not connect to a bank or initiate a transfer.
