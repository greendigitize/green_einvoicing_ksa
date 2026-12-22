import re

import frappe
from frappe import _
from frappe.utils import cint, cstr

from green_einvoicing_ksa.utils.compliance import KSA
from green_einvoicing_ksa.zatca.constants import SUBMISSION_READY
from green_einvoicing_ksa.utils.party_sync import apply_address, sync_tax_id
from green_einvoicing_ksa.utils.currency_setup import ensure_saudi_currency
from green_einvoicing_ksa.utils.tax_setup import create_for_company

TEXT_FIELDS = (
	"green_vat_number",
	"green_crn",
	"green_company_name_ar",
	"green_address_building",
	"green_address_street",
	"green_address_street2",
	"green_address_district",
	"green_address_city",
	"green_address_postal",
)

# needed before Phase 2 onboarding can start -> label shown in "Pending Information"
REQUIRED_FOR_ONBOARDING = (
	("green_vat_number", "VAT Number"),
	("green_crn", "CRN"),
	("green_address_building", "Building Number"),
	("green_address_street", "Street"),
	("green_address_district", "District"),
	("green_address_city", "City"),
	("green_address_postal", "Postal Code"),
	("green_address_country", "Country"),
)

FORMATS = (
	("green_vat_number", r"^3\d{13}3$", _("VAT Registration Number must be 15 digits, starting and ending with 3.")),
	("green_crn", r"^\d{10}$", _("CRN must be 10 digits.")),
	("green_address_building", r"^\d{4}$", _("Building Number must be 4 digits.")),
	("green_address_postal", r"^\d{5}$", _("Postal Code must be 5 digits.")),
)


def _val(doc, fieldname):
	return cstr(doc.get(fieldname) if doc else "").strip()


def validate(doc, method=None):
	before = doc.get_doc_before_save()
	vat_edited = _val(doc, "green_vat_number") != _val(before, "green_vat_number") or _val(
		doc, "tax_id"
	) != _val(before, "tax_id")
	changed = {f for f in TEXT_FIELDS if _val(doc, f) != _val(before, f)}
	if vat_edited:
		changed.add("green_vat_number")

	for fieldname in TEXT_FIELDS:
		if doc.get(fieldname):
			doc.set(fieldname, _val(doc, fieldname))

	sync_tax_id(doc)
	active = doc.get("country") == KSA or cint(doc.get("green_zatca_enabled"))

	# only validate what the user just edited, so unrelated Company saves are never blocked
	if active:
		for fieldname, pattern, message in FORMATS:
			if fieldname in changed and doc.get(fieldname) and not re.match(pattern, doc.get(fieldname)):
				frappe.throw(message, title=_("Green ZATCA Compliance"))

	missing = [label for fieldname, label in REQUIRED_FOR_ONBOARDING if not doc.get(fieldname)]
	doc.green_missing_info = ", ".join(missing) if active else ""

	status = doc.get("green_onboarding_status") or "Not Started"
	if status in ("Not Started", "Taxpayer Details Complete"):
		status = "Taxpayer Details Complete" if (active and not missing) else "Not Started"
	doc.green_onboarding_status = status
	doc.green_phase = "Phase 2" if (status == "Onboarded" and SUBMISSION_READY) else "Phase 1"


def on_update(doc, method=None):
	apply_address(doc, "Company")
	_ensure_tax_templates(doc)


def _ensure_tax_templates(doc):
	"""Saudi company created (or country changed to Saudi Arabia): add any missing VAT templates.

	ERPNext already creates its own KSA templates; existing ones are never touched.
	Runs after the Chart of Accounts exists (this hook runs after the native on_update).
	"""
	if doc.get("country") != KSA:
		return
	before = doc.get_doc_before_save()
	country_changed = before is not None and before.get("country") != doc.get("country")
	if not (doc.flags.in_insert or country_changed):
		return

	frappe.db.savepoint("green_tax_templates")
	try:
		create_for_company(doc.name)
		ensure_saudi_currency()
	except Exception:
		frappe.db.rollback(save_point="green_tax_templates")
		frappe.log_error(title=f"Green E-Invoicing KSA: tax templates failed for {doc.name}")
