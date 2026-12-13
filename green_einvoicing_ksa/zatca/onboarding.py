"""Onboarding steps that talk to ZATCA. Each step stores its result on the Company."""
import re
import time

import frappe
from frappe import _
from frappe.utils.password import get_decrypted_password, remove_encrypted_password

from green_einvoicing_ksa.events.company import REQUIRED_FOR_ONBOARDING
from green_einvoicing_ksa.zatca import api_client, csr, samples, signing

SECRET_FIELDS = ("green_private_key", "green_ccsid_token", "green_ccsid_secret", "green_pcsid_token", "green_pcsid_secret")
PLAIN_FIELDS = (
	"green_egs_name",
	"green_branch_name",
	"green_industry",
	"green_invoice_types",
	"green_compliance_request_id",
	"green_cert_expiry",
	"green_ccsid_cert",
	"green_csr",
	"green_csid_info",
	"green_compliance_result",
	"green_pcsid_cert",
	"green_pcsid_request_id",
	"green_last_hash",
)
READY_STATES = ("Not Started", "Taxpayer Details Complete")


def start_compliance_csid(company, environment, otp, branch, egs_name, industry, invoice_types):
	"""Step 2: generate key + CSR, ask ZATCA for the Compliance CSID, store everything."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc("Company", company)

	if environment not in csr.TEMPLATE_NAMES:
		frappe.throw(_("Unknown environment: {0}").format(environment))
	if (doc.green_onboarding_status or "Not Started") not in READY_STATES:
		frappe.throw(_("This company is already onboarding. Use Reset first if you want to start again."))
	if not re.match(r"^\d{6}$", cstr_(otp)):
		frappe.throw(_("The OTP must be 6 digits."))
	if not re.match(r"^[01]{4}$", cstr_(invoice_types)):
		frappe.throw(_("Invoice types must be 4 digits of 0 or 1, for example 1100."))

	missing = [label for fieldname, label in REQUIRED_FOR_ONBOARDING if not doc.get(fieldname)]
	if missing:
		frappe.throw(_("Taxpayer details are incomplete: {0}").format(", ".join(missing)))

	address = " ".join(
		p
		for p in (
			doc.green_address_building,
			doc.green_address_street,
			doc.green_address_district,
			doc.green_address_city,
			doc.green_address_postal,
		)
		if p
	)[:120]

	private_pem, csr_pem, _egs_uuid = csr.generate_csr(
		environment=environment,
		vat_number=doc.green_vat_number,
		organization=doc.company_name,
		branch=branch,
		egs_name=egs_name,
		industry=industry,
		invoice_types=invoice_types,
		address=address,
	)

	try:
		data = api_client.request_compliance_csid(environment, csr_pem, otp)
		cert_pem = api_client.token_to_pem(data["binarySecurityToken"])
		expiry = api_client.certificate_expiry(cert_pem)
	except api_client.ZatcaError as e:
		_safe_log(
			"Green E-Invoicing KSA: ZATCA onboarding rejected",
			f"{e}\n\nEnvironment: {environment}\n\n{e.details}\n\nCSR:\n{csr_pem}",
		)
		frappe.throw(_("ZATCA rejected the request: {0}").format(str(e)), title=_("Onboarding Failed"))
	except Exception:
		_safe_log("Green E-Invoicing KSA: unreadable ZATCA response", frappe.get_traceback())
		frappe.throw(
			_("ZATCA answered, but the certificate could not be read. See Error Log."),
			title=_("Onboarding Failed"),
		)

	doc.green_environment = environment
	doc.green_egs_name = egs_name
	doc.green_branch_name = branch
	doc.green_industry = industry
	doc.green_invoice_types = invoice_types
	doc.green_csr = csr_pem
	doc.green_private_key = private_pem
	doc.green_ccsid_cert = cert_pem
	doc.green_ccsid_token = data["binarySecurityToken"]
	doc.green_ccsid_secret = data["secret"]
	doc.green_compliance_request_id = str(data.get("requestID") or "")
	doc.green_csid_info = "Compliance CSID issued. Token and secret are stored encrypted."
	doc.green_cert_expiry = expiry
	doc.green_onboarding_status = "Compliance CSID Issued"
	doc.save(ignore_permissions=True)
	doc.add_comment(
		"Info",
		_("Green Compliance: Compliance CSID issued by ZATCA ({0}). Request ID {1}.").format(
			environment, doc.green_compliance_request_id
		),
	)

	return {
		"request_id": doc.green_compliance_request_id,
		"expiry": str(expiry),
		"message": data.get("dispositionMessage") or "ISSUED",
	}


def complete_onboarding(company):
	"""Steps 3 and 4: compliance check with ZATCA, then the Production CSID."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc("Company", company)
	status = doc.green_onboarding_status or "Not Started"
	if status not in ("Compliance CSID Issued", "Compliance Passed"):
		frappe.throw(_("Complete the CSR and Compliance CSID step first."))

	environment = doc.green_environment
	token = get_decrypted_password("Company", company, "green_ccsid_token", raise_exception=False)
	secret = get_decrypted_password("Company", company, "green_ccsid_secret", raise_exception=False)
	key_pem = get_decrypted_password("Company", company, "green_private_key", raise_exception=False)
	if not (token and secret and key_pem and doc.green_ccsid_cert):
		frappe.throw(_("The stored credentials are incomplete. Use Reset and start again."))

	results = []
	if status == "Compliance CSID Issued":
		try:
			results = samples.run_checks(doc, environment, token, secret, key_pem, doc.green_ccsid_cert)
		except api_client.ZatcaError as e:
			_safe_log("Green E-Invoicing KSA: compliance check failed", f"{e}\n\n{e.details}")
			frappe.throw(_("ZATCA compliance check failed: {0}").format(str(e)), title=_("Compliance Check"))

		lines = []
		for r in results:
			lines.append(f"{r['label']}: {r['status']}")
			lines += [f"   ERROR {m}" for m in r["errors"]]
			lines += [f"   WARNING {m}" for m in r["warnings"]]
		doc.green_compliance_result = "\n".join(lines)[:3000]

		if not all(r["ok"] for r in results):
			doc.save(ignore_permissions=True)
			return {"passed": False, "onboarded": False, "results": results}

		doc.green_onboarding_status = "Compliance Passed"
		doc.save(ignore_permissions=True)

	try:
		for attempt in range(3):
			data = api_client.request_production_csid(environment, token, secret, doc.green_compliance_request_id)
			cert_pem = api_client.token_to_pem(data["binarySecurityToken"])
			expiry = api_client.certificate_expiry(cert_pem)
			if environment != "Sandbox" or signing.key_matches(key_pem, cert_pem):
				break
			time.sleep(5)  # the shared sandbox sometimes answers with a certificate made for someone else's key
	except api_client.ZatcaError as e:
		_safe_log("Green E-Invoicing KSA: production CSID rejected", f"{e}\n\n{e.details}")
		frappe.throw(_("ZATCA rejected the Production CSID request: {0}").format(str(e)), title=_("Onboarding Failed"))

	doc.green_pcsid_token = data["binarySecurityToken"]
	doc.green_pcsid_secret = data["secret"]
	doc.green_pcsid_cert = cert_pem
	doc.green_pcsid_request_id = str(data.get("requestID") or "")
	doc.green_cert_expiry = expiry
	matches = signing.key_matches(key_pem, cert_pem)
	doc.green_csid_info = "Production CSID issued. Token and secret are stored encrypted." + (
		"" if matches else " Note: ZATCA's sandbox returned a certificate that does not belong to our key (shared sandbox)."
	)
	doc.green_onboarding_status = "Onboarded"
	doc.save(ignore_permissions=True)
	doc.add_comment("Info", _("Green Compliance: Production CSID issued by ZATCA ({0}).").format(environment))
	return {"passed": True, "onboarded": True, "results": results}


def reset(company):
	doc = frappe.get_doc("Company", company)
	for fieldname in PLAIN_FIELDS:
		doc.set(fieldname, None)
	for fieldname in SECRET_FIELDS:
		doc.set(fieldname, None)
		remove_encrypted_password("Company", company, fieldname)
	doc.green_icv = 0
	doc.green_onboarding_status = "Not Started"  # validate() recalculates status and phase
	doc.save(ignore_permissions=True)
	doc.add_comment("Info", _("Green Compliance: Phase 2 onboarding was reset. Company is back on Phase 1."))


def cstr_(value):
	return str(value or "").strip()


def _safe_log(title, message):
	try:
		frappe.log_error(title=title, message=message)
	except Exception:
		pass
