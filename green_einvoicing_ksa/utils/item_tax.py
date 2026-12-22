"""Item-wise VAT of an invoice, the same on ERPNext v15 and v16.

v15 keeps it as JSON on every tax row (`item_wise_tax_detail`). Newer versions keep it in a separate
table, so that field may be missing. Order used: the JSON when present, then the item-wise table when
it can be read, and finally the plain calculation net amount x rate (the item's own tax rate from its
Item Tax Template when it has one). Result: {item_code or item_name: [rate, vat_amount]}.
"""
import json

from frappe.utils import flt


def _get(row, key):
	if row is None:
		return None
	getter = getattr(row, "get", None)
	return getter(key) if getter else getattr(row, key, None)


def item_key(item):
	return _get(item, "item_code") or _get(item, "item_name")


def item_wise(doc, tax):
	"""doc: invoice (Document or dict), tax: one row of its taxes table."""
	raw = _get(tax, "item_wise_tax_detail")
	if raw:
		try:
			data = json.loads(raw)
		except ValueError:
			data = {}
		out = {k: [flt(v[0]), flt(v[1])] for k, v in data.items() if isinstance(v, (list, tuple)) and len(v) >= 2}
		if out:
			return out

	items = _get(doc, "items") or []
	rows = [r for r in (_get(doc, "item_wise_tax_details") or []) if _get(r, "tax_row") and _get(r, "tax_row") == _get(tax, "name")]
	if rows:
		names = {_get(i, "name"): item_key(i) for i in items}
		out = {}
		for r in rows:
			key = names.get(_get(r, "item_row"))
			if not key:
				out = {}
				break
			entry = out.setdefault(key, [0, 0])
			entry[0] = max(entry[0], flt(_get(r, "rate")))
			entry[1] += flt(_get(r, "amount"))
		if out:
			return out

	return computed(items, tax)


def item_rate(item, tax):
	"""VAT rate of one item row for this tax row."""
	rate = flt(_get(tax, "rate"))
	try:
		special = json.loads(_get(item, "item_tax_rate") or "{}")
	except ValueError:
		special = {}
	account = _get(tax, "account_head")
	if account in special:
		rate = flt(special[account])
	return rate


def computed(items, tax):
	out = {}
	for item in items:
		key = item_key(item)
		if not key:
			continue
		rate = item_rate(item, tax)
		entry = out.setdefault(key, [rate, 0])
		entry[0] = max(entry[0], rate)
		entry[1] += flt(_get(item, "net_amount")) * rate / 100
	return out
