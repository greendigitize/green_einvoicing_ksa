"""Seller / buyer details of an invoice as they were when it was issued.

A submitted (and ZATCA-sent) invoice keeps printing the details it was issued with, even if the
customer's or company's address, VAT number or CR number is changed later. The user can choose
to print with the current details instead (see api.party_changes / api.set_print_details).
"""
import json

import frappe

# key in the print context -> label shown to the user
FIELDS = {
	"seller_name": "Company name",
	"seller_name_ar": "Company name (Arabic)",
	"seller_vat": "Company VAT number",
	"seller_crn": "Company CR number",
	"seller_phone": "Company phone",
	"seller_email": "Company email",
	"seller_addr": "Company address",
	"buyer_name": "Customer name",
	"buyer_vat": "Customer VAT number",
	"buyer_other_id": "Customer ID / CR",
	"buyer_addr": "Customer address",
	"contact_no": "Customer mobile",
}
# derived values that follow the details above
DERIVED = ("seller_address", "buyer_address", "buyer_mobile", "place_of_supply")
ADDRESS_KEYS = ("street", "district", "city", "country", "postal", "building", "additional")


def _plain(value):
	if isinstance(value, dict):
		return {k: ("" if v is None else str(v)) for k, v in value.items()}
	return "" if value is None else str(value)


def snapshot_values(ctx):
	"""Only the plain values that identify seller and buyer."""
	return {key: _plain(ctx.get(key)) for key in list(FIELDS) + list(DERIVED)}


def _show(value):
	if isinstance(value, dict):
		parts = [value.get("text") or ""]
		if value.get("postal"):
			parts.append(f"Zip {value['postal']}")
		if value.get("building"):
			parts.append(f"Bldg {value['building']}")
		return ", ".join(p for p in parts if p)
	return value or ""


def _same(a, b):
	if isinstance(a, dict) or isinstance(b, dict):
		a, b = a or {}, b or {}
		return all((a.get(k) or "").strip() == (b.get(k) or "").strip() for k in ADDRESS_KEYS)
	return (a or "").strip() == (b or "").strip()


def compare(old, new):
	"""[{label, old, new}] for every detail that differs between two value dicts."""
	changes = []
	for key, label in FIELDS.items():
		if key in old and not _same(old.get(key), new.get(key)):
			changes.append({"label": label, "old": _show(old.get(key)), "new": _show(new.get(key))})
	return changes


def take(doc):
	"""Store the details when the invoice is submitted. Never blocks the submit."""
	try:
		from green_einvoicing_ksa.utils.print_ctx import green_print_context

		ctx = green_print_context(doc, use_snapshot=False)
		doc.db_set("green_party_snapshot", json.dumps(snapshot_values(ctx)), update_modified=False)
	except Exception:
		frappe.log_error(title="Green E-Invoicing KSA: could not store party details")


def _stored(doc):
	raw = doc.get("green_party_snapshot")
	if not raw:
		return None
	try:
		return json.loads(raw)
	except ValueError:
		return None


def apply_snapshot(doc, ctx):
	"""Print the issued details, unless the user chose the current ones."""
	if doc.get("docstatus") != 1 or doc.get("green_print_details") == "Current":
		return
	stored = _stored(doc)
	if not stored:
		return
	for key, value in stored.items():
		if key not in ctx:
			continue
		ctx[key] = frappe._dict(value) if isinstance(value, dict) else value


def changes_since_issue(doc):
	stored = _stored(doc)
	if not stored or doc.get("docstatus") != 1:
		return []
	from green_einvoicing_ksa.utils.print_ctx import green_print_context

	return compare(stored, snapshot_values(green_print_context(doc, use_snapshot=False)))
