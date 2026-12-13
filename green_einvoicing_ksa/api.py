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
