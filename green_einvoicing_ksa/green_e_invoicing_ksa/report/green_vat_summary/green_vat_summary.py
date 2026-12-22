"""VAT summary built only from native Sales/Purchase Invoice taxes (no new tables).

Taxable amount and VAT are taken per item from `item_wise_tax_detail`, so invoices
with mixed rates (15% and 0%) are split correctly. Returns reduce the totals.
Only tax rows whose account is of type Tax (or has a ZATCA tax category) are used.
"""
import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate

from green_einvoicing_ksa.utils.item_tax import item_rate

DOCS = (
	("Sales", "Sales Invoice", "Sales Taxes and Charges", "Sales Invoice Item"),
	("Purchases", "Purchase Invoice", "Purchase Taxes and Charges", "Purchase Invoice Item"),
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.company:
		frappe.throw(_("Please select a Company"))
	if not (filters.from_date and filters.to_date):
		frappe.throw(_("Please select From Date and To Date"))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date"))

	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	rows = get_rows(filters, currency)
	return get_columns(), rows, None, get_chart(rows, currency), get_summary(rows, currency)


def get_columns():
	return [
		{"label": _("Period"), "fieldname": "period", "fieldtype": "Data", "width": 110},
		{"label": _("Type"), "fieldname": "doc_type", "fieldtype": "Data", "width": 90},
		{"label": _("Tax Account"), "fieldname": "account", "fieldtype": "Link", "options": "Account", "width": 220},
		{"label": _("ZATCA Category"), "fieldname": "category", "fieldtype": "Data", "width": 110},
		{"label": _("Rate %"), "fieldname": "rate", "fieldtype": "Percent", "width": 80},
		{"label": _("Taxable Amount"), "fieldname": "taxable", "fieldtype": "Currency", "options": "currency", "width": 150},
		{"label": _("VAT Amount"), "fieldname": "vat", "fieldtype": "Currency", "options": "currency", "width": 150},
		{"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "hidden": 1, "width": 60},
	]


def period_key(date, group_by):
	d = getdate(date)
	if group_by == "Day":
		return d.isoformat()
	if group_by == "Month":
		return d.strftime("%Y-%m")
	if group_by == "Quarter":
		return f"{d.year}-Q{(d.month - 1) // 3 + 1}"
	if group_by == "Year":
		return str(d.year)
	return _("Total")


def get_rows(filters, currency):
	group_by = filters.get("group_by") or "Month"
	totals = defaultdict(lambda: [0.0, 0.0])  # key -> [taxable, vat]

	for label, parent_dt, tax_dt, item_dt in DOCS:
		invoices = frappe.get_all(
			parent_dt,
			filters={
				"docstatus": 1,
				"company": filters.company,
				"posting_date": ("between", [filters.from_date, filters.to_date]),
			},
			fields=["name", "posting_date", "conversion_rate", "base_net_total"],
			limit_page_length=0,
		)
		if not invoices:
			continue
		by_name = {i.name: i for i in invoices}
		names = list(by_name)

		tax_fields = ["parent", "account_head", "rate", "base_tax_amount", "charge_type"]
		has_detail = frappe.get_meta(tax_dt).has_field("item_wise_tax_detail")
		if has_detail:
			tax_fields.append("item_wise_tax_detail")
		if parent_dt == "Purchase Invoice":
			tax_fields += ["category", "add_deduct_tax"]
		tax_rows = frappe.get_all(
			tax_dt,
			filters={"parent": ("in", names), "parenttype": parent_dt},
			fields=tax_fields,
			limit_page_length=0,
		)

		accounts = {
			a.name: a
			for a in frappe.get_all(
				"Account",
				filters={"name": ("in", list({t.account_head for t in tax_rows}) or [""])},
				fields=["name", "account_type", "green_zatca_tax_category"],
			)
		}

		items = defaultdict(lambda: defaultdict(float))
		item_rows = defaultdict(list)
		for it in frappe.get_all(
			item_dt,
			filters={"parent": ("in", names), "parenttype": parent_dt},
			fields=["parent", "item_code", "item_name", "base_net_amount", "item_tax_rate"],
			limit_page_length=0,
		):
			items[it.parent][it.item_code or it.item_name] += flt(it.base_net_amount)
			item_rows[it.parent].append(it)

		for tr in tax_rows:
			acc = accounts.get(tr.account_head)
			if not acc or not (acc.account_type == "Tax" or acc.green_zatca_tax_category):
				continue
			if parent_dt == "Purchase Invoice" and (tr.category == "Valuation" or tr.add_deduct_tax == "Deduct"):
				continue

			inv = by_name[tr.parent]
			period = period_key(inv.posting_date, group_by)
			conv = flt(inv.conversion_rate) or 1.0

			detail = {}
			if has_detail and tr.item_wise_tax_detail:
				try:
					detail = json.loads(tr.item_wise_tax_detail)
				except ValueError:
					detail = {}
			elif not has_detail:
				# newer ERPNext: no JSON on the tax row, so use net amount x the item's own rate
				for it in item_rows[tr.parent]:
					key = it.item_code or it.item_name
					rate = item_rate(it, tr)
					entry = detail.setdefault(key, [rate, 0])
					entry[0] = max(entry[0], rate)
					entry[1] += flt(it.base_net_amount) / conv * rate / 100

			if detail:
				for key, value in detail.items():
					if not isinstance(value, (list, tuple)) or len(value) < 2:
						continue
					rate, amount = flt(value[0]), flt(value[1]) * conv
					bucket = totals[(period, label, tr.account_head, rate)]
					bucket[0] += items[tr.parent].get(key, 0.0)
					bucket[1] += amount
			else:
				bucket = totals[(period, label, tr.account_head, flt(tr.rate))]
				bucket[0] += flt(inv.base_net_total)
				bucket[1] += flt(tr.base_tax_amount)

	rows = []
	for (period, label, account, rate), (taxable, vat) in sorted(totals.items(), key=lambda kv: (kv[0][0], kv[0][1] != "Sales", kv[0][2], kv[0][3])):
		acc_category = frappe.get_cached_value("Account", account, "green_zatca_tax_category")
		rows.append(
			{
				"period": period,
				"doc_type": _(label),
				"account": account,
				"category": acc_category or "",
				"rate": rate,
				"taxable": flt(taxable, 2),
				"vat": flt(vat, 2),
				"currency": currency,
				"_label": label,
			}
		)
	return rows


def get_summary(rows, currency):
	out_vat = sum(r["vat"] for r in rows if r["_label"] == "Sales")
	in_vat = sum(r["vat"] for r in rows if r["_label"] == "Purchases")
	sales = sum(r["taxable"] for r in rows if r["_label"] == "Sales")
	purchases = sum(r["taxable"] for r in rows if r["_label"] == "Purchases")
	cur = {"datatype": "Currency", "currency": currency}
	return [
		{"value": sales, "label": _("Taxable Sales"), "indicator": "Blue", **cur},
		{"value": out_vat, "label": _("Output VAT (Sales)"), "indicator": "Green", **cur},
		{"value": purchases, "label": _("Taxable Purchases"), "indicator": "Blue", **cur},
		{"value": in_vat, "label": _("Input VAT (Purchases)"), "indicator": "Orange", **cur},
		{
			"value": out_vat - in_vat,
			"label": _("Net VAT Payable"),
			"indicator": "Red" if out_vat - in_vat > 0 else "Green",
			**cur,
		},
	]


def get_chart(rows, currency):
	if not rows:
		return None
	periods = sorted({r["period"] for r in rows})
	out = defaultdict(float)
	inp = defaultdict(float)
	for r in rows:
		(out if r["_label"] == "Sales" else inp)[r["period"]] += r["vat"]
	return {
		"data": {
			"labels": periods,
			"datasets": [
				{"name": _("Output VAT"), "values": [flt(out[p], 2) for p in periods]},
				{"name": _("Input VAT"), "values": [flt(inp[p], 2) for p in periods]},
			],
		},
		"type": "bar",
		"colors": ["#29cd42", "#ffa00a"],
	}
