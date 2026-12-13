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
def set_print_details(doctype, name, mode):
	"""Remember whether this invoice prints the details as issued or the current ones."""
	if doctype not in INVOICE_DOCTYPES or mode not in ("As Issued", "Current"):
		frappe.throw(_("Not allowed"), frappe.PermissionError)
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	frappe.db.set_value(doctype, name, "green_print_details", mode, update_modified=False)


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
