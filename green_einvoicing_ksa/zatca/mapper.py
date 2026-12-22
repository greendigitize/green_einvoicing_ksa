"""Turn a Sales Invoice (plain values) into the data the XML builder needs.

Kept free of database calls so it can be tested alone; zatca/submission.py gathers the inputs.
Anything ZATCA would reject because data is missing is reported as a clear message, before submit.
"""
import json
import re
from decimal import Decimal

UNIT_CODES = {
	"Nos": "PCE", "Unit": "PCE", "Unit(s)": "PCE", "Pcs": "PCE", "Piece": "PCE", "Pair": "PR", "Set": "SET",
	"Box": "BX", "Carton": "CT", "Pack": "PK", "Dozen": "DZN", "Kg": "KGM", "Gram": "GRM", "Ton": "TNE",
	"Meter": "MTR", "Cm": "CMT", "Mm": "MMT", "Litre": "LTR", "Liter": "LTR", "Ml": "MLT",
	"Hour": "HUR", "Day": "DAY", "Month": "MON", "Year": "ANN", "Sq. Meter": "MTK", "Sq Meter": "MTK",
}

DEFAULT_REASONS = {"O": ("VATEX-SA-OOS", "Not subject to VAT")}


class DataError(Exception):
	def __init__(self, problems):
		self.problems = list(problems)
		super().__init__("; ".join(self.problems))


def hms(value):
	if hasattr(value, "total_seconds"):
		secs = int(value.total_seconds())
		return f"{secs // 3600:02d}:{secs % 3600 // 60:02d}:{secs % 60:02d}"
	parts = (str(value or "00:00:00").split(".")[0].split(":") + ["00", "00"])[:3]
	return ":".join(p.zfill(2) for p in parts)


def decide_kind(buyer_vat, invoice_types):
	standard_ok = invoice_types[:1] == "1"
	simplified_ok = invoice_types[1:2] == "1"
	if buyer_vat and standard_ok:
		return "standard"
	if simplified_ok:
		return "simplified"
	return "standard"


def _vat_by_item(taxes, accounts):
	"""item key -> (rate, account) using the VAT rows (account type Tax) of the invoice."""
	result = {}
	for tax in taxes:
		account = accounts.get(tax["account_head"])
		if not account or not (account.get("account_type") == "Tax" or account.get("green_zatca_tax_category")):
			continue
		try:
			detail = json.loads(tax.get("item_wise_tax_detail") or "{}")
		except ValueError:
			detail = {}
		for key, value in detail.items():
			if not isinstance(value, (list, tuple)) or len(value) < 2:
				continue
			rate = Decimal(str(value[0] or 0))
			if key not in result or rate > result[key][0]:
				result[key] = (rate, tax["account_head"])
	return result


def build_data(doc, seller, buyer, accounts, invoice_types, country_codes, icv, pih, uuid_):
	"""doc: dict of the invoice. Returns the dict for invoice_xml.build_invoice. Raises DataError."""
	problems = []

	if (doc.get("currency") or "SAR") != "SAR":
		problems.append("Only SAR invoices can be sent to ZATCA in this release")
	if doc.get("discount_amount") and doc.get("apply_discount_on") == "Grand Total":
		problems.append("Additional discount on Grand Total is not supported (use Net Total)")

	for key, label in (("vat", "Company VAT number"), ("street", "Company street"), ("city", "Company city"),
	                   ("postal", "Company postal code"), ("building", "Company building number"),
	                   ("district", "Company district"), ("id_number", "Company CRN")):
		if not seller.get(key):
			problems.append(label)

	# ERPNext Customer Type decides: Company / Partnership = Standard (B2B), Individual = Simplified (B2C)
	ctype = buyer.get("customer_type") or "Company"
	standard_ok, simplified_ok = invoice_types[:1] == "1", invoice_types[1:2] == "1"
	kind = "standard" if ctype in ("Company", "Partnership") else "simplified"
	if kind == "standard" and not standard_ok:
		problems.append("This company is not registered for Standard (B2B) invoices")
	if kind == "simplified" and not simplified_ok:
		problems.append("This company is not registered for Simplified (B2C) invoices")

	if kind == "standard":
		missing = []
		if not (buyer.get("vat") or buyer.get("id_number")):
			missing.append("VAT number or ID")
		if buyer.get("id_number") and not buyer.get("vat") and not buyer.get("id_scheme"):
			missing.append("Other ID Type")
		for key, label in (("street", "Street"), ("city", "City"), ("postal", "Postal Code")):
			if not buyer.get(key):
				missing.append(label)
		if missing:
			problems.append(
				f"Customer {buyer.get('name') or ''} is a {ctype}, so a Standard (B2B) invoice is issued. "
				f"Fill in Customer > Green ZATCA Compliance: {', '.join(missing)}"
			)
		if buyer.get("vat") and not re.match(r"^3\d{13}3$", buyer["vat"]):
			problems.append(f"Customer {buyer.get('name') or ''}: VAT number must be 15 digits, starting and ending with 3")

	is_return = bool(doc.get("is_return"))
	type_code = "381" if is_return else ("383" if doc.get("is_debit_note") else "388")
	if is_return and not doc.get("return_against"):
		problems.append("Credit note must reference the original invoice")

	vat_map = _vat_by_item(doc.get("taxes") or [], accounts)
	if not vat_map:
		problems.append("No VAT row found on the invoice. Select a KSA VAT tax template")

	lines = []
	for item in doc.get("items") or []:
		key = item.get("item_code") or item.get("item_name")
		entry = vat_map.get(key)
		if not entry:
			problems.append(f"Item {key}: no VAT information")
			continue
		rate, account_name = entry
		account = accounts.get(account_name) or {}
		category = account.get("green_zatca_tax_category") or ("S" if rate > 0 else "")
		code = reason = None
		if not category:
			problems.append(f"Account {account_name}: set the ZATCA Tax Category")
			continue
		if category != "S":
			code = account.get("green_zatca_exemption_code")
			reason = account.get("green_zatca_exemption_reason")
			if not code and category in DEFAULT_REASONS:
				code, reason = DEFAULT_REASONS[category][0], reason or DEFAULT_REASONS[category][1]
			if not code or not reason:
				problems.append(f"Account {account_name}: set the ZATCA exemption reason code and reason")
				continue
		lines.append(
			{
				"name": item.get("item_name") or key,
				"qty": abs(Decimal(str(item.get("qty") or 0))),
				"price": abs(Decimal(str(item.get("net_rate") if item.get("net_rate") is not None else item.get("rate") or 0))),
				"unit": UNIT_CODES.get(item.get("uom"), "PCE"),
				"vat_rate": rate if category == "S" else Decimal("0"),
				"category": category,
				"exemption_code": code,
				"exemption_reason": reason,
			}
		)
	if not lines and not problems:
		problems.append("The invoice has no items")

	if problems:
		raise DataError(dict.fromkeys(problems))  # unique, keeps order

	country = (buyer.get("country") or "")
	buyer_data = {"name": buyer.get("name")} if kind == "simplified" else {
		"name": buyer.get("name"),
		"vat": buyer.get("vat"),
		"street": buyer.get("street"),
		"building": buyer.get("building"),
		"district": buyer.get("district"),
		"city": buyer.get("city"),
		"postal": buyer.get("postal"),
		"country_code": country_codes.get(country, "SA") if country else "SA",
		"id_number": buyer.get("id_number"),
		"id_scheme": buyer.get("id_scheme"),
	}

	paid_in_full = Decimal(str(doc.get("outstanding_amount") or 0)) == 0
	remarks = (doc.get("remarks") or "").strip()
	return {
		"id": doc["name"],
		"uuid": uuid_,
		"issue_date": str(doc["posting_date"]),
		"issue_time": hms(doc.get("posting_time")),
		"kind": kind,
		"type_code": type_code,
		"currency": "SAR",
		"icv": icv,
		"pih": pih,
		"billing_ref": doc.get("return_against"),
		"reason": "Return of goods" if remarks.lower() in ("", "no remarks") else remarks[:200],
		"seller": seller,
		"buyer": buyer_data,
		"delivery_date": str(doc["posting_date"]),
		"payment_code": "10" if paid_in_full else "30",
		"lines": lines,
	}
