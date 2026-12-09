"""MCP tools for making constrained invoice payment decisions."""

from __future__ import annotations

import csv
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("payment-bot")
BANK_TOKENS = ("bank", "account", "routing", "iban", "swift", "bic")


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _rows(env_var: str) -> list[dict[str, str]]:
    defaults = {
        "INVOICES_CSV": "data/November Supplier Invoice Batch (120-invoice sample).csv",
        "VENDOR_MASTER_CSV": "data/Payables Vendor Master.csv",
    }
    filename = os.environ.get(env_var, defaults.get(env_var))
    if not filename:
        raise ValueError(f"{env_var} must point to a CSV file")
    with Path(filename).open(newline="", encoding="utf-8-sig") as handle:
        return [
            {_key(k): (v or "").strip() for k, v in row.items() if k}
            for row in csv.DictReader(handle)
        ]


def _record(decision: str, invoice_id: str, reason: str, **details: Any) -> dict[str, Any]:
    entry = {
        "decision": decision,
        "invoice_id": invoice_id,
        "reason": reason,
        "created_at": datetime.now(timezone.utc).isoformat(),
        **details,
    }
    filename = os.environ.get("PAYMENT_DECISIONS_FILE", "payment-decisions.jsonl")
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def _find_invoice(invoice_id: str) -> dict[str, str]:
    id_key = _key("invoice_id")
    matches = [r for r in _rows("INVOICES_CSV") if r.get(id_key) == invoice_id.strip()]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one invoice with invoice_id {invoice_id!r}; found {len(matches)}")
    return matches[0]


def _bank_check(invoice: dict[str, str], vendor: dict[str, str]) -> tuple[bool, str]:
    # These aliases cover the supplied payables files; generic matching supports
    # other CSVs that use identical normalized column names.
    pairs = [
        ("remitbankaccount", "bankaccountonfile", "bank account"),
        ("remitroutingnumber", "routingnumberonfile", "routing number"),
    ]
    comparisons = [(label, invoice.get(ik, ""), vendor.get(vk, "")) for ik, vk, label in pairs]
    comparisons.extend(
        (key, invoice[key], vendor[key])
        for key in invoice.keys() & vendor.keys()
        if any(token in key for token in BANK_TOKENS)
        and key not in {"remitbankaccount", "remitroutingnumber", "bankaccountonfile", "routingnumberonfile"}
    )
    if not comparisons or any(not left or not right for _, left, right in comparisons):
        return False, "Invoice or vendor master is missing bank account or routing details"
    mismatches = sorted(label for label, left, right in comparisons if left.casefold() != right.casefold())
    if mismatches:
        return False, "Bank detail mismatch: " + ", ".join(mismatches)
    return True, "Bank details match the approved vendor master"


@mcp.tool()
def schedule_payment(invoice_id: str) -> dict[str, Any]:
    """Schedule an invoice only after vendor identity and bank checks pass.

    If the vendor is not approved or any comparable bank detail differs, this
    records a hold instead. This records a schedule decision; it does not transfer funds.
    """
    invoice = _find_invoice(invoice_id)
    vendor_id_key = _key("vendor_id")
    vendor_id = invoice.get(vendor_id_key, "")
    if not vendor_id:
        return _record("hold", invoice_id, "Invoice is missing vendor_id")
    vendors = [r for r in _rows("VENDOR_MASTER_CSV") if r.get(vendor_id_key) == vendor_id]
    if len(vendors) != 1:
        return _record("hold", invoice_id, f"Expected one approved vendor {vendor_id!r}; found {len(vendors)}", vendor_id=vendor_id)
    if vendors[0].get(_key("vendor_status"), "").casefold() != "active":
        return _record("hold", invoice_id, "Vendor is not active in the approved vendor master", vendor_id=vendor_id)
    matches, reason = _bank_check(invoice, vendors[0])
    if not matches:
        return _record("hold", invoice_id, reason, vendor_id=vendor_id)
    if invoice.get(_key("po_status"), "").casefold() != "open":
        return _record("hold", invoice_id, "Purchase order is not open", vendor_id=vendor_id)
    try:
        invoice_amount = float(invoice.get(_key("invoice_amount"), ""))
        po_amount = float(invoice.get(_key("po_amount"), ""))
    except ValueError:
        return _record("hold", invoice_id, "Invoice or purchase order amount is missing or invalid", vendor_id=vendor_id)
    if invoice_amount > po_amount:
        return _record("hold", invoice_id, "Invoice amount exceeds purchase order amount", vendor_id=vendor_id)
    return _record(
        "schedule", invoice_id, reason, vendor_id=vendor_id,
        **{k: invoice[k] for k in ("invoice_amount", "currency", "due_date") if invoice.get(k)},
    )


@mcp.tool()
def place_hold(invoice_id: str, reason: str) -> dict[str, Any]:
    """Place an invoice on hold with a reason."""
    _find_invoice(invoice_id)
    if not reason.strip():
        raise ValueError("reason must not be empty")
    return _record("hold", invoice_id, reason.strip())


@mcp.tool()
def send_to_approval_queue(invoice_id: str, reason: str) -> dict[str, Any]:
    """Send an invoice to the human approval queue with a reason."""
    _find_invoice(invoice_id)
    if not reason.strip():
        raise ValueError("reason must not be empty")
    return _record("approval", invoice_id, reason.strip())


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
