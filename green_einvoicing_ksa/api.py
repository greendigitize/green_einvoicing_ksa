import frappe
from frappe import _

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
	from frappe.utils import cint, flt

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
