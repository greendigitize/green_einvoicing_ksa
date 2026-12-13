"""Custom fields added to native doctypes.

All fields are prefixed `green_`. Nothing native is changed or removed; the
new fields live in their own tab/section at the end of each form.
Safe to run on every migrate: existing fields are updated in place and never moved.
"""
import frappe

ID_TYPES = "\nCRN\nMOM\nMLS\n700\nSAG\nTIN\nNAT\nGCC\nIQA\nPAS\nOTH"
TAX_CATEGORIES = "\nS\nZ\nE\nO"


def _address_block():
	return [
		{"fieldname": "green_address_section", "label": "National Address", "fieldtype": "Section Break"},
		{"fieldname": "green_address_building", "label": "Building Number", "fieldtype": "Data"},
		{"fieldname": "green_address_street", "label": "Street", "fieldtype": "Data"},
		{
			"fieldname": "green_address_street2",
			"label": "Additional Street / Address Line 2",
			"fieldtype": "Data",
		},
		{"fieldname": "green_address_col", "fieldtype": "Column Break"},
		{"fieldname": "green_address_district", "label": "District", "fieldtype": "Data"},
		{"fieldname": "green_address_city", "label": "City", "fieldtype": "Data"},
		{"fieldname": "green_address_postal", "label": "Postal Code", "fieldtype": "Data"},
		{"fieldname": "green_address_country", "label": "Country", "fieldtype": "Link", "options": "Country"},
	]


def _company_fields():
	return [
		{"fieldname": "green_compliance_tab", "label": "Green Compliance", "fieldtype": "Tab Break"},
		{"fieldname": "green_taxpayer_section", "label": "Taxpayer Info", "fieldtype": "Section Break"},
		{
			"fieldname": "green_zatca_enabled",
			"label": "Enable ZATCA for a non-KSA company (testing only)",
			"fieldtype": "Check",
			"default": "0",
			"depends_on": 'eval:doc.country!="Saudi Arabia"',
			"description": "Not needed for Saudi Arabia: Phase 1 runs automatically when the company country is Saudi Arabia.",
		},
		{
			"fieldname": "green_vat_number",
			"label": "VAT Registration Number",
			"fieldtype": "Data",
			"description": "15 digits, starts and ends with 3. Same value as Tax ID.",
		},
		{
			"fieldname": "green_crn",
			"label": "Commercial Registration No. (CRN)",
			"fieldtype": "Data",
			"description": "10 digits",
		},
		{"fieldname": "green_company_name_ar", "label": "Company Name (Arabic)", "fieldtype": "Data"},
		{"fieldname": "green_taxpayer_col", "fieldtype": "Column Break"},
		{
			"fieldname": "green_environment",
			"label": "ZATCA Environment",
			"fieldtype": "Select",
			"options": "Sandbox\nSimulation\nProduction",
			"default": "Sandbox",
			"read_only_depends_on": 'eval:!["Not Started","Taxpayer Details Complete"].includes(doc.green_onboarding_status)',
		},
		{
			"fieldname": "green_submission_mode",
			"label": "Invoice Submission (Phase 2)",
			"fieldtype": "Select",
			"options": "Auto\nManual",
			"default": "Auto",
		},
		{
			"fieldname": "green_onboarding_status",
			"label": "Onboarding Status",
			"fieldtype": "Select",
			"options": "Not Started\nTaxpayer Details Complete\nCompliance CSID Issued\nCompliance Passed\nOnboarded",
			"default": "Not Started",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "green_phase",
			"label": "Active Phase",
			"fieldtype": "Select",
			"options": "Phase 1\nPhase 2",
			"default": "Phase 1",
			"read_only": 1,
			"no_copy": 1,
			"description": "Phase 1 QR is used until onboarding is completed, then Phase 2 starts automatically.",
		},
		{
			"fieldname": "green_missing_info",
			"label": "Pending Information",
			"fieldtype": "Small Text",
			"read_only": 1,
			"no_copy": 1,
		},
	] + _address_block()


def _company_onboarding_fields():
	shown = 'eval:!["Not Started","Taxpayer Details Complete"].includes(doc.green_onboarding_status)'
	ro = {"read_only": 1, "no_copy": 1}
	hid = {"read_only": 1, "no_copy": 1, "hidden": 1}
	return [
		{"fieldname": "green_onboarding_section", "label": "Phase 2 Onboarding Details", "fieldtype": "Section Break", "depends_on": shown},
		{"fieldname": "green_egs_name", "label": "EGS Unit Name", "fieldtype": "Data", **ro},
		{"fieldname": "green_branch_name", "label": "Branch Name", "fieldtype": "Data", **ro},
		{"fieldname": "green_industry", "label": "Business Category", "fieldtype": "Data", **ro},
		{"fieldname": "green_invoice_types", "label": "Invoice Types", "fieldtype": "Data", **ro},
		{"fieldname": "green_compliance_request_id", "label": "Compliance Request ID", "fieldtype": "Data", **ro},
		{"fieldname": "green_pcsid_request_id", "label": "Production Request ID", "fieldtype": "Data", **ro},
		{"fieldname": "green_onboarding_col", "fieldtype": "Column Break"},
		{"fieldname": "green_cert_expiry", "label": "Certificate Valid Until", "fieldtype": "Datetime", **ro},
		{"fieldname": "green_csid_info", "label": "CSID Status", "fieldtype": "Small Text", **ro},
		{"fieldname": "green_compliance_result", "label": "Compliance Check Result", "fieldtype": "Small Text", **ro},
		{"fieldname": "green_ccsid_token", "label": "Compliance CSID (Token)", "fieldtype": "Password", **hid},
		{"fieldname": "green_ccsid_secret", "label": "Compliance CSID (Secret)", "fieldtype": "Password", **hid},
		{"fieldname": "green_ccsid_cert", "label": "Compliance Certificate", "fieldtype": "Long Text", **hid},
		{"fieldname": "green_pcsid_token", "label": "Production CSID (Token)", "fieldtype": "Password", **hid},
		{"fieldname": "green_pcsid_secret", "label": "Production CSID (Secret)", "fieldtype": "Password", **hid},
		{"fieldname": "green_pcsid_cert", "label": "Production Certificate", "fieldtype": "Long Text", **hid},
		{"fieldname": "green_csr", "label": "CSR", "fieldtype": "Long Text", **hid},
		{"fieldname": "green_icv", "label": "Last Invoice Counter (ICV)", "fieldtype": "Int", **ro},
		{"fieldname": "green_last_hash", "label": "Last Invoice Hash", "fieldtype": "Data", **hid},
		{"fieldname": "green_private_key", "label": "Private Key", "fieldtype": "Password", **hid},
	]


def _party_fields(customer=False):
	help_text = (
		[
			{
				"fieldname": "green_party_help",
				"fieldtype": "HTML",
				"options": (
					"<div class='text-muted' style='margin-bottom:8px'>"
					"<b>Customer Type</b> (Details tab) decides the ZATCA invoice: "
					"<b>Company</b> / <b>Partnership</b> = Standard (B2B), VAT number or ID and address are required. "
					"<b>Individual</b> = Simplified (B2C), nothing is required (walk-in or regular person)."
					"</div>"
				),
			}
		]
		if customer
		else []
	)
	return [
		{"fieldname": "green_compliance_tab", "label": "Green Compliance", "fieldtype": "Tab Break"},
	] + help_text + [
		{"fieldname": "green_tax_section", "label": "Tax Identity", "fieldtype": "Section Break"},
		{
			"fieldname": "green_vat_number",
			"label": "VAT Registration Number",
			"fieldtype": "Data",
			"description": "Same value as Tax ID.",
		},
		{
			"fieldname": "green_id_type",
			"label": "Other ID Type",
			"fieldtype": "Select",
			"options": ID_TYPES,
			"description": "Used when there is no VAT number (CRN, MOM, MLS, 700, SAG, TIN, NAT, GCC, IQA, PAS, OTH).",
		},
		{"fieldname": "green_tax_col", "fieldtype": "Column Break"},
		{"fieldname": "green_id_number", "label": "Other ID Number", "fieldtype": "Data"},
	] + _address_block()


def _sales_invoice_fields():
	hide = "eval:doc.green_zatca_status || doc.green_zatca_qr"
	return [
		{
			"fieldname": "green_zatca_tab",
			"label": "ZATCA",
			"fieldtype": "Tab Break",
			"depends_on": hide,
		},
		{
			"fieldname": "green_zatca_status",
			"label": "ZATCA Status",
			"fieldtype": "Select",
			"options": "\nPhase 1\nNot Submitted\nSubmitted\nError",
			"read_only": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
		},
		{
			"fieldname": "green_zatca_uuid",
			"label": "ZATCA UUID",
			"fieldtype": "Data",
			"read_only": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "green_zatca_hash",
			"label": "Invoice Hash",
			"fieldtype": "Data",
			"read_only": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "green_zatca_retries",
			"label": "Send Attempts",
			"fieldtype": "Int",
			"read_only": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
			"hidden": 1,
		},
		{"fieldname": "green_zatca_col", "fieldtype": "Column Break"},
		{"fieldname": "green_zatca_qr_view", "label": "QR Code", "fieldtype": "HTML"},
		{
			"fieldname": "green_zatca_qr",
			"label": "QR Code (TLV Base64)",
			"fieldtype": "Small Text",
			"read_only": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "green_zatca_error",
			"label": "ZATCA Message",
			"fieldtype": "Small Text",
			"read_only": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "green_party_snapshot",
			"label": "Party Details As Issued",
			"fieldtype": "Long Text",
			"read_only": 1,
			"hidden": 1,
			"no_copy": 1,
			"print_hide": 1,
			"report_hide": 1,
		},
		{
			"fieldname": "green_print_details",
			"label": "Print Party Details",
			"fieldtype": "Select",
			"options": "As Issued\nCurrent",
			"default": "As Issued",
			"hidden": 1,
			"no_copy": 1,
			"print_hide": 1,
			"report_hide": 1,
			"allow_on_submit": 1,
		},
	]


def _account_fields():
	return [
		{
			"fieldname": "green_zatca_section",
			"label": "ZATCA VAT Category",
			"fieldtype": "Section Break",
			"depends_on": 'eval:doc.account_type=="Tax"',
		},
		{
			"fieldname": "green_zatca_tax_category",
			"label": "ZATCA Tax Category",
			"fieldtype": "Select",
			"options": TAX_CATEGORIES,
			"description": "S = Standard rate, Z = Zero rated, E = Exempt, O = Out of scope",
		},
		{"fieldname": "green_zatca_col", "fieldtype": "Column Break"},
		{
			"fieldname": "green_zatca_exemption_code",
			"label": "Exemption / Zero-rate Reason Code",
			"fieldtype": "Data",
			"description": "e.g. VATEX-SA-EDU, VATEX-SA-HEA, VATEX-SA-32 (needed for Z, E, O in Phase 2)",
			"depends_on": 'eval:doc.green_zatca_tax_category && doc.green_zatca_tax_category!="S"',
		},
		{
			"fieldname": "green_zatca_exemption_reason",
			"label": "Exemption / Zero-rate Reason",
			"fieldtype": "Data",
			"depends_on": 'eval:doc.green_zatca_tax_category && doc.green_zatca_tax_category!="S"',
		},
	]


def _address_doc_fields():
	return [
		{"fieldname": "green_building_number", "label": "Building Number", "fieldtype": "Data"},
		{"fieldname": "green_district", "label": "District", "fieldtype": "Data"},
	]


def _spec():
	# doctype -> (fixed anchor or None for "end of form", fields)
	return {
		"Company": (None, _company_fields() + _company_onboarding_fields()),
		"Customer": (None, _party_fields(customer=True)),
		"Supplier": (None, _party_fields()),
		"Sales Invoice": (None, _sales_invoice_fields()),
		"POS Invoice": (None, _sales_invoice_fields()),
		"Account": (None, _account_fields()),
		"Address": ("address_line2", _address_doc_fields()),
	}


def _last_native_field(doctype):
	frappe.clear_cache(doctype=doctype)
	meta = frappe.get_meta(doctype, cached=False)
	names = [df.fieldname for df in meta.fields if df.fieldname and not df.fieldname.startswith("green_")]
	return names[-1] if names else None


RETIRED = (("Customer", "green_invoice_type"),)


def ensure_custom_fields():
	for dt, fieldname in RETIRED:
		name = frappe.db.get_value("Custom Field", {"dt": dt, "fieldname": fieldname})
		if name:
			frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)

	for doctype, (anchor, fields) in _spec().items():
		if not frappe.db.exists("DocType", doctype):
			continue

		if anchor:
			meta = frappe.get_meta(doctype, cached=False)
			if not meta.has_field(anchor):
				anchor = None
		if not anchor:
			anchor = _last_native_field(doctype)

		previous = anchor
		for df in fields:
			_upsert(doctype, dict(df), previous)
			previous = df["fieldname"]
		frappe.clear_cache(doctype=doctype)


def _upsert(doctype, df, insert_after):
	name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": df["fieldname"]})
	if name:
		doc = frappe.get_doc("Custom Field", name)
		changed = False
		for key, value in df.items():
			if key in ("fieldname", "insert_after", "dt"):
				continue
			if str(doc.get(key) or "") != str(value or ""):
				doc.set(key, value)
				changed = True
		if changed:
			doc.save(ignore_permissions=True)
		return

	doc = frappe.get_doc({"doctype": "Custom Field", "dt": doctype, "insert_after": insert_after, **df})
	doc.insert(ignore_permissions=True)
