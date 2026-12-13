from collections import Counter, defaultdict

import frappe
from frappe import _

STATUSES = ["Phase 1", "Not Submitted", "Submitted", "Error"]
COLORS = ["#5e64ff", "#ffa00a", "#29cd42", "#ff5858"]
INDICATORS = {"Phase 1": "Blue", "Not Submitted": "Orange", "Submitted": "Green", "Error": "Red"}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters), None, get_chart(filters), get_summary(filters)


def get_columns():
	return [
		{"label": _("Invoice"), "fieldname": "name", "fieldtype": "Dynamic Link", "options": "doc_type", "width": 150},
		{"label": _("Type"), "fieldname": "doc_type", "fieldtype": "Data", "width": 100},
		{"label": _("Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 170},
		{"label": _("Customer"), "fieldname": "customer", "fieldtype": "Link", "options": "Customer", "width": 170},
		{"label": _("Grand Total"), "fieldname": "grand_total", "fieldtype": "Currency", "options": "currency", "width": 120},
		{"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "width": 70},
		{"label": _("ZATCA Status"), "fieldname": "green_zatca_status", "fieldtype": "Data", "width": 120},
		{"label": _("ZATCA UUID"), "fieldname": "green_zatca_uuid", "fieldtype": "Data", "width": 240},
		{"label": _("Last Error"), "fieldname": "green_zatca_error", "fieldtype": "Data", "width": 320},
	]


DOCTYPES = ("Sales Invoice", "POS Invoice")


def _conditions(doctype, filters, with_status=True):
	conditions = [
		[doctype, "docstatus", "=", 1],
		[doctype, "green_zatca_status", "is", "set"],
	]
	if filters.get("company"):
		conditions.append([doctype, "company", "=", filters.company])
	if filters.get("from_date") and filters.get("to_date"):
		conditions.append([doctype, "posting_date", "between", [filters.from_date, filters.to_date]])
	if with_status and filters.get("status"):
		conditions.append([doctype, "green_zatca_status", "=", filters.status])
	return conditions


def _rows(filters, fields, with_status=True):
	rows = []
	for doctype in DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			continue
		for row in frappe.get_all(
			doctype,
			filters=_conditions(doctype, filters, with_status),
			fields=fields,
			order_by="posting_date desc, creation desc",
			limit_page_length=0,
		):
			row["doc_type"] = doctype
			rows.append(row)
	return rows


def get_data(filters):
	rows = _rows(
		filters,
		[
			"name", "posting_date", "company", "customer", "grand_total", "currency",
			"green_zatca_status", "green_zatca_uuid", "green_zatca_error",
		],
	)
	return sorted(rows, key=lambda r: (str(r["posting_date"]), r["name"]), reverse=True)


def get_summary(filters):
	rows = _rows(filters, ["green_zatca_status"], with_status=False)
	counts = Counter(r.green_zatca_status for r in rows)
	summary = [
		{
			"value": counts.get(status, 0),
			"label": _(status),
			"datatype": "Int",
			"indicator": INDICATORS[status],
		}
		for status in STATUSES
	]
	summary.append({"value": len(rows), "label": _("Total"), "datatype": "Int", "indicator": "Grey"})
	return summary


def get_chart(filters):
	rows = _rows(filters, ["company", "green_zatca_status"], with_status=False)
	if not rows:
		return None

	per_company = defaultdict(Counter)
	for r in rows:
		per_company[r.company][r.green_zatca_status] += 1
	companies = sorted(per_company)

	return {
		"data": {
			"labels": companies,
			"datasets": [
				{"name": _(status), "values": [per_company[c].get(status, 0) for c in companies]}
				for status in STATUSES
			],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
		"colors": COLORS,
	}
