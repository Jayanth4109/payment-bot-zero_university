# Payables Payment Decision MCP Server

A small Python MCP server for reviewing invoices against an approved vendor
master. It exposes exactly three tools: `schedule_payment`, `place_hold`, and
`send_to_approval_queue`.

The server records a payment decision. It does **not** connect to a bank or move
money. `schedule_payment` checks the invoice and vendor data before recording a
schedule decision; a failed or incomplete check records a hold instead.

## Data included

The repository includes the training sample files in `data/`:

- `November Supplier Invoice Batch (120-invoice sample).csv`
- `November Supplier Invoice Batch (120-invoice sample).json`
- `Payables Vendor Master.csv`

The server uses these files by default. Set `INVOICES_CSV` and
`VENDOR_MASTER_CSV` to use different CSV files.

The invoice batch includes invoice and vendor IDs, remit bank account and
routing details, invoice and PO amounts, PO status, receipt quantities, and
other review context. The vendor master includes vendor status and the approved
bank account and routing details.

## Install and run

With [uv](https://docs.astral.sh/uv/):

```sh
uv sync
uv run payment-bot-mcp
```

Or install into an activated Python virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
payment-bot-mcp
```

The server communicates over MCP stdio. Configure your MCP client to launch
`uv run payment-bot-mcp` from this repository, or launch `payment-bot-mcp`
from the environment where the package is installed.

## Invoice matching agent

The first stage of the workflow is the matching agent. It reviews each invoice
against the vendor master and emits a report where every invoice is marked
either `mismatch` (with field-level findings) or `no_mismatch` (empty findings).
It combines deterministic checks with an OpenRouter model review. Bank account
and routing values are compared locally and are not sent to the model; the
model receives only the resulting redacted bank findings.

Add an OpenRouter key to a local `.env` file (this file is ignored by Git):

```sh
OPENROUTER_API_KEY=your_key_here
```

The agent uses OpenRouter's `openrouter/free` router, which selects from the
free models currently available. OpenRouter notes that free-model availability
and rate limits can vary. [Free Models Router](https://openrouter.ai/docs/guides/routing/routers/free-router)

Start with the required 10-invoice sample:

```sh
uv run payment-bot-match
```

This writes `data/november_invoice_mismatch_report.sample.json`. Inspect the
sample report before running the complete batch. Only after approving the
sample, explicitly run:

```sh
uv run payment-bot-match --full
```

The full run reviews all 120 invoices and writes
`data/november_invoice_mismatch_report.json`. You can set `--input`,
`--vendor-master`, `--limit`, or `--output` to override the default paths and
sample size.

## November batch result

The 10-invoice sample was reviewed first: 1 mismatch and 9 clean invoices. After
reviewing the sample, the full 120-invoice batch was run. It produced 12
mismatches and 108 invoices with no mismatch found. The complete per-invoice
results are in `data/november_invoice_mismatch_report.json`. A clean result
means no mismatch was found by these checks; it is not by itself authorization
to pay. `data/mismatches.csv` is a flat export with one row per individual
mismatch, so invoices with several mismatches appear on multiple rows.

The matching stage flags vendor ID/name or active-status problems, missing or
changed bank account/routing data, a requested bank change, invoice arithmetic
differences, invalid amounts, invoices above PO value, closed or cancelled
POs, and invoiced quantities above received quantities. The LLM can add
evidence-based findings from the supplied fields; it cannot override the local
bank comparison. The resulting report is an input for the later decision stage,
not an automatic payment instruction.

Optional environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `INVOICES_CSV` | `data/November Supplier Invoice Batch (120-invoice sample).csv` | Invoice batch CSV path |
| `VENDOR_MASTER_CSV` | `data/Payables Vendor Master.csv` | Approved vendor master CSV path |
| `PAYMENT_DECISIONS_FILE` | `payment-decisions.jsonl` | Append-only decision log path |

## Decision rules

When `schedule_payment(invoice_id)` is called, the server locates exactly one
invoice and checks that:

1. Its `vendor_id` matches exactly one vendor in the master, and that vendor's
   status is `active`.
2. The invoice's `remit_bank_account` and `remit_routing_number` match the
   vendor's `bank_account_on_file` and `routing_number_on_file`.
3. The purchase order status is `open`.
4. The invoice amount and PO amount are present and valid, and the invoice
   amount does not exceed the PO amount.

If any check fails or required information is missing, the tool records a
`hold` with the reason. If all checks pass, it records a `schedule` decision.
The scheduled record includes the invoice amount, currency, and due date when
provided.

The other tools let an MCP client explicitly record a hold or send an invoice
to the human approval queue. Both require an `invoice_id` and a non-empty
`reason`.

## Decision log

Each tool call appends one JSON object per line to the configured decision log.
Each entry contains the decision, invoice ID, reason, timestamp, and relevant
details. The tool names are `schedule_payment`, `place_hold`, and
`send_to_approval_queue`; the recorded decision values are `schedule`, `hold`,
and `approval`.
