import frappe
from frappe import _
from frappe.utils import cint, flt

from green_einvoicing_ksa.utils.party_sync import address_values

PARTY_DOCTYPES = ("Company", "Customer", "Supplier")
INVOICE_DOCTYPES = ("Sales Invoice", "POS Invoice")


@frappe.whitelist()
def get_address_values(doctype, name):
	"""Current value of the native Address record, keyed by the form field names."""
	if doctype not in PARTY_DOCTYPES:
		frappe.throw(_("Not allowed"), frappe.PermissionError)
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	return address_values(doctype, name)


@frappe.whitelist()
def start_onboarding(company, environment, otp, branch, egs_name, industry, invoice_types):
	"""Phase 2 step: generate CSR and obtain the Compliance CSID from ZATCA."""
	from green_einvoicing_ksa.zatca.onboarding import start_compliance_csid

	return start_compliance_csid(company, environment, otp, branch, egs_name, industry, invoice_types)


@frappe.whitelist()
def complete_onboarding(company):
	"""Phase 2 steps 3 and 4: compliance check and Production CSID."""
	from green_einvoicing_ksa.zatca.onboarding import complete_onboarding as run

	return run(company)


@frappe.whitelist()
def get_qr_image(name, doctype="Sales Invoice"):
	"""QR of an invoice as an image (data URI) for scanning from the screen."""
	from green_einvoicing_ksa.utils.qr import qr_data_uri

	if doctype not in INVOICE_DOCTYPES:
		frappe.throw(_("Not allowed"), frappe.PermissionError)
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	return qr_data_uri(frappe.db.get_value(doctype, name, "green_zatca_qr"))


@frappe.whitelist()
def send_to_zatca(names, doctype="Sales Invoice"):
	"""Send submitted invoices to ZATCA in the background. Invoices already accepted are skipped."""
	import json

	if doctype not in INVOICE_DOCTYPES:
		frappe.throw(_("Not allowed"), frappe.PermissionError)
	names = json.loads(names) if isinstance(names, str) else names
	for name in names:
		frappe.has_permission(doctype, "submit", doc=name, throw=True)

	rows = frappe.get_all(
		doctype,
		filters={"name": ("in", names), "docstatus": 1},
		fields=["name", "green_zatca_status"],
	)
	todo = [r.name for r in rows if r.green_zatca_status in ("Not Submitted", "Error")]
	skipped = len(names) - len(todo)
	if todo:
		frappe.enqueue(
			"green_einvoicing_ksa.zatca.submission.send_many",
			names=todo,
			doctype=doctype,
			queue="short" if len(todo) <= 5 else "long",
			timeout=300 if len(todo) <= 5 else 1800,
		)
	return {"queued": len(todo), "skipped": skipped}


@frappe.whitelist()
def reset_onboarding(company):
	"""Send a company back to Phase 1 (QR only). Existing invoices are not changed."""
	from green_einvoicing_ksa.zatca.onboarding import READY_STATES, reset

	frappe.only_for("System Manager")
	status = frappe.db.get_value("Company", company, "green_onboarding_status") or "Not Started"
	if status in READY_STATES:
		return {"message": _("Nothing to reset: this company has not started Phase 2 onboarding.")}

	reset(company)
	return {"message": _("Onboarding reset. {0} is back on Phase 1.").format(company)}


@frappe.whitelist()
def party_changes(doctype, name):
	"""Details (VAT, CR, address ...) that changed since this invoice was issued."""
	from green_einvoicing_ksa.utils.snapshot import changes_since_issue

	if doctype not in INVOICE_DOCTYPES:
		frappe.throw(_("Not allowed"), frappe.PermissionError)
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	return changes_since_issue(frappe.get_doc(doctype, name))


@frappe.whitelist()
def update_issued_invoice(doctype, name, sales_person=None, warehouse=None):
	"""Change only the salesperson and/or the warehouse (store) of an issued invoice.
	Nothing that ZATCA sees is touched, so no return or cancellation is needed."""
	if doctype not in INVOICE_DOCTYPES:
		frappe.throw(_("Not allowed"), frappe.PermissionError)
	frappe.has_permission(doctype, "write", doc=name, throw=True)
	doc = frappe.get_doc(doctype, name)
	if doc.docstatus != 1:
		frappe.throw(_("Only a submitted invoice can be changed this way."))

	notes = []
	if sales_person:
		if not frappe.db.exists("Sales Person", sales_person):
			frappe.throw(_("Sales Person {0} not found.").format(sales_person))
		rows = doc.get("sales_team") or []
		if rows:
			frappe.db.set_value("Sales Team", rows[0].name, "sales_person", sales_person, update_modified=False)
		else:
			frappe.get_doc(
				{
					"doctype": "Sales Team",
					"parent": doc.name,
					"parenttype": doctype,
					"parentfield": "sales_team",
					"sales_person": sales_person,
					"allocated_percentage": 100,
				}
			).insert(ignore_permissions=True)
		notes.append(_("Salesperson: {0}").format(sales_person))

	if warehouse:
		if doc.get("update_stock"):
			frappe.throw(
				_("This invoice updated the stock, so its warehouse cannot be changed. Use a Credit Note and a new invoice."),
				title=_("Issued Invoice"),
			)
		if not frappe.db.exists("Warehouse", warehouse):
			frappe.throw(_("Warehouse {0} not found.").format(warehouse))
		for row in doc.get("items") or []:
			frappe.db.set_value(row.doctype, row.name, "warehouse", warehouse, update_modified=False)
		if frappe.get_meta(doctype).has_field("set_warehouse"):
			frappe.db.set_value(doctype, name, "set_warehouse", warehouse, update_modified=False)
		notes.append(_("Warehouse: {0}").format(warehouse))

	if notes:
		doc.add_comment("Edit", "; ".join(notes))
	return notes


@frappe.whitelist()
def create_voucher(company, posting_date, description=None, lines=None, submit=0):
	"""Green Journal Voucher page: save a plain Account / Debit / Credit voucher as a native Journal Entry."""
	frappe.has_permission("Journal Entry", "create", throw=True)
	if not (company and posting_date):
		frappe.throw(_("Company and Date are required."))
	company_info = frappe.get_cached_value("Company", company, ["default_currency", "cost_center"], as_dict=True)
	if not company_info:
		frappe.throw(_("Company {0} not found.").format(company))

	rows, debit, credit = [], 0.0, 0.0
	for number, line in enumerate(frappe.parse_json(lines) or [], start=1):
		account, dr, cr = line.get("account"), flt(line.get("debit")), flt(line.get("credit"))
		if not (account or dr or cr):
			continue
		if not account:
			frappe.throw(_("Row {0}: select an account.").format(number))
		if dr and cr:
			frappe.throw(_("Row {0}: enter either Debit or Credit, not both.").format(number))
		if not (dr or cr):
			frappe.throw(_("Row {0}: enter a Debit or a Credit amount.").format(number))
		if dr < 0 or cr < 0:
			frappe.throw(_("Row {0}: amounts cannot be negative.").format(number))

		info = frappe.db.get_value(
			"Account", account, ["company", "account_type", "report_type", "is_group", "account_currency"], as_dict=True
		)
		if not info or info.company != company or info.is_group:
			frappe.throw(_("Row {0}: {1} is not a valid account of {2}.").format(number, account, company))
		if info.account_currency and info.account_currency != company_info.default_currency:
			frappe.throw(_("Row {0}: {1} is not in {2}. Use the standard Journal Entry for foreign currency.").format(
				number, account, company_info.default_currency))

		row = {
			"account": account,
			"debit_in_account_currency": dr,
			"credit_in_account_currency": cr,
			"user_remark": line.get("description") or "",
		}
		if info.account_type in ("Receivable", "Payable"):
			if not line.get("party"):
				frappe.throw(_("Row {0}: {1} needs a {2}.").format(
					number, account, _("Customer") if info.account_type == "Receivable" else _("Supplier")))
			row["party_type"] = "Customer" if info.account_type == "Receivable" else "Supplier"
			row["party"] = line.get("party")
		if info.report_type == "Profit and Loss" and company_info.cost_center:
			row["cost_center"] = company_info.cost_center
		rows.append(row)
		debit += dr
		credit += cr

	if len(rows) < 2:
		frappe.throw(_("Enter at least two lines."))
	if round(debit - credit, 2):
		frappe.throw(_("Debit ({0}) and Credit ({1}) must be equal.").format(round(debit, 2), round(credit, 2)))

	doc = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Journal Entry",
			"company": company,
			"posting_date": posting_date,
			"user_remark": description or "",
			"accounts": rows,
		}
	)
	doc.insert()
	if cint(submit):
		doc.submit()
	return {"name": doc.name, "docstatus": doc.docstatus}


# ---------------------------------------------------------------- Green Journal Voucher (search / view / export)
_STATUS = {"active": [0, 1], "submitted": [1], "draft": [0], "cancelled": [2], "all": [0, 1, 2]}


def _voucher_names(filters, start=0, limit=50):
	"""Names of native Journal Entries that match the search box values, newest first (permissions apply)."""
	f = frappe.parse_json(filters) or {}
	conds = [["Journal Entry", "docstatus", "in", _STATUS.get(f.get("status") or "active", [0, 1])]]
	if f.get("company"):
		conds.append(["Journal Entry", "company", "=", f["company"]])
	if f.get("from_date"):
		conds.append(["Journal Entry", "posting_date", ">=", f["from_date"]])
	if f.get("to_date"):
		conds.append(["Journal Entry", "posting_date", "<=", f["to_date"]])
	if f.get("account"):
		parents = frappe.get_all("Journal Entry Account", filters={"account": f["account"]}, pluck="parent", limit_page_length=0)
		conds.append(["Journal Entry", "name", "in", list(set(parents)) or ["-"]])
	if f.get("party"):
		parents = frappe.get_all("Journal Entry Account", filters={"party": f["party"]}, pluck="parent", limit_page_length=0)
		conds.append(["Journal Entry", "name", "in", list(set(parents)) or ["-"]])

	or_conds = []
	text = (f.get("text") or "").strip()
	if text:
		like = f"%{text}%"
		or_conds += [["Journal Entry", "name", "like", like], ["Journal Entry", "user_remark", "like", like], ["Journal Entry", "cheque_no", "like", like]]
		child = frappe.get_all(
			"Journal Entry Account",
			or_filters=[["user_remark", "like", like], ["party", "like", like], ["reference_name", "like", like]],
			pluck="parent",
			limit_page_length=2000,
		)
		if child:
			or_conds.append(["Journal Entry", "name", "in", list(set(child))])
		try:
			or_conds.append(["Journal Entry", "total_debit", "=", float(text.replace(",", ""))])
		except ValueError:
			pass

	return frappe.get_list(
		"Journal Entry",
		filters=conds,
		or_filters=or_conds or None,
		fields=["name", "posting_date", "user_remark", "total_debit", "total_credit", "docstatus", "company", "cheque_no", "voucher_type"],
		order_by="posting_date desc, creation desc",
		start=cint(start),
		page_length=cint(limit),
	)


@frappe.whitelist()
def search_vouchers(filters=None, start=0, page_length=50):
	"""Green Journal Voucher: list of vouchers, from any source (native form, import, Green page)."""
	page_length = cint(page_length) or 50
	rows = _voucher_names(filters, start, page_length + 1)
	return {"rows": rows[:page_length], "more": len(rows) > page_length}


def _voucher_lines(names):
	if not names:
		return {}
	lines = frappe.get_all(
		"Journal Entry Account",
		filters={"parent": ["in", names]},
		fields=["parent", "idx", "account", "party_type", "party", "user_remark", "debit_in_account_currency", "credit_in_account_currency"],
		order_by="parent, idx",
		limit_page_length=0,
	)
	accounts = {
		a.name: a
		for a in frappe.get_all(
			"Account", filters={"name": ["in", list({l.account for l in lines})]}, fields=["name", "account_number", "account_name"], limit_page_length=0
		)
	}
	by_voucher = {}
	for l in lines:
		acc = accounts.get(l.account)
		by_voucher.setdefault(l.parent, []).append(
			{
				"account": l.account,
				"account_number": (acc.account_number if acc else "") or "",
				"account_name": (acc.account_name if acc else l.account),
				"party_type": l.party_type,
				"party": l.party,
				"description": l.user_remark or "",
				"debit": flt(l.debit_in_account_currency),
				"credit": flt(l.credit_in_account_currency),
			}
		)
	return by_voucher


@frappe.whitelist()
def get_voucher(name):
	"""One voucher in the simple Account | Description | Debit | Credit form."""
	frappe.has_permission("Journal Entry", "read", doc=name, throw=True)
	doc = frappe.db.get_value(
		"Journal Entry",
		name,
		["name", "posting_date", "company", "user_remark", "cheque_no", "voucher_type", "total_debit", "total_credit", "docstatus", "owner"],
		as_dict=True,
	)
	if not doc:
		frappe.throw(_("Voucher {0} not found.").format(name), frappe.DoesNotExistError)
	doc["currency"] = frappe.get_cached_value("Company", doc.company, "default_currency")
	doc["rows"] = _voucher_lines([name]).get(name, [])
	for row in doc["rows"]:
		if row["party"]:
			field = "customer_name" if row["party_type"] == "Customer" else "supplier_name" if row["party_type"] == "Supplier" else None
			row["party_name"] = (frappe.db.get_value(row["party_type"], row["party"], field) if field else None) or row["party"]
	return doc


@frappe.whitelist()
def export_vouchers(filters=None, name=None):
	"""Excel file with the lines of one voucher, or of every voucher in the current search."""
	from frappe.utils.xlsxutils import make_xlsx

	if name:
		frappe.has_permission("Journal Entry", "read", doc=name, throw=True)
		heads = frappe.get_all(
			"Journal Entry", filters={"name": name}, fields=["name", "posting_date", "docstatus", "user_remark", "company"], limit_page_length=1
		)
	else:
		heads = _voucher_names(filters, 0, 5000)
	lines = _voucher_lines([h.name for h in heads])
	status = {0: "Draft", 1: "Submitted", 2: "Cancelled"}
	company = (heads[0].company if heads else "") if name else (frappe.parse_json(filters) or {}).get("company") or ""
	data = [[company], [_("Journal Voucher") if name else _("Journal Vouchers")], []]
	data.append(["Voucher", "Date", "Status", "Account No", "Account", "Party", "Description", "Debit", "Credit"])
	for h in heads:
		for l in lines.get(h.name, []):
			data.append(
				[h.name, str(h.posting_date), status.get(h.docstatus, ""), l["account_number"], l["account_name"], l["party"] or "", l["description"] or h.user_remark or "", l["debit"], l["credit"]]
			)
	frappe.response["filename"] = f"{name or 'Green_Journal_Vouchers'}.xlsx"
	frappe.response["filecontent"] = make_xlsx(data, "Vouchers", column_widths=[16, 12, 11, 12, 34, 24, 44, 14, 14]).getvalue()
	frappe.response["type"] = "binary"
