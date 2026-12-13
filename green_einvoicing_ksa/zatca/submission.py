"""Phase 2 for real invoices: sign at submit, send to ZATCA (reporting or clearance), retry."""
import time
import uuid
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_link_to_form
from frappe.utils.password import get_decrypted_password
from lxml import etree

from green_einvoicing_ksa.utils.party_sync import find_address
from green_einvoicing_ksa.zatca import api_client, invoice_xml, mapper, signing
from green_einvoicing_ksa.zatca.constants import PIH_FIRST

MAX_RETRIES = 10
COOLDOWN_KEY = "green_zatca_cooldown_until"
LEVEL_KEY = "green_zatca_backoff_level"
BASE_COOLDOWN = 30  # seconds, doubled after every consecutive 429 (Cloudflare's advice)
MAX_COOLDOWN = 1800
NS = {"cac": invoice_xml.NS_CAC, "cbc": invoice_xml.NS_CBC}


def _safe_log(title, message):
	try:
		frappe.log_error(title=title, message=message)
	except Exception:
		pass


# --------------------------------------------------------------------------- build + sign (before submit)


def _seller(company):
	return {
		"id_number": company.green_crn,
		"id_scheme": "CRN",
		"street": company.green_address_street,
		"building": company.green_address_building,
		"district": company.green_address_district,
		"city": company.green_address_city,
		"postal": company.green_address_postal,
		"country_code": "SA",
		"vat": company.green_vat_number or company.tax_id,
		"name": company.green_company_name_ar or company.company_name,
	}


def _buyer(doc):
	customer = frappe.db.get_value(
		"Customer",
		doc.customer,
		["customer_name", "customer_type", "tax_id", "green_vat_number", "green_id_type", "green_id_number"],
		as_dict=True,
	) or frappe._dict()
	address = None
	if doc.get("customer_address"):
		address = frappe.db.get_value(
			"Address",
			doc.customer_address,
			["address_line1", "city", "pincode", "country", "green_building_number", "green_district"],
			as_dict=True,
		)
		if address:
			address = {
				"green_address_street": address.address_line1, "green_address_city": address.city,
				"green_address_postal": address.pincode, "green_address_country": address.country,
				"green_address_building": address.green_building_number, "green_address_district": address.green_district,
			}
	if not address:
		row = find_address("Customer", doc.customer) or {}
		address = {
			"green_address_street": row.get("address_line1"), "green_address_city": row.get("city"),
			"green_address_postal": row.get("pincode"), "green_address_country": row.get("country"),
			"green_address_building": row.get("green_building_number"), "green_address_district": row.get("green_district"),
		}
	return {
		"name": customer.get("customer_name") or doc.get("customer_name") or doc.customer,
		"vat": (customer.get("green_vat_number") or customer.get("tax_id") or "").strip(),
		"street": address["green_address_street"],
		"building": address["green_address_building"],
		"district": address["green_address_district"],
		"city": address["green_address_city"],
		"postal": address["green_address_postal"],
		"country": address["green_address_country"],
		"id_number": customer.get("green_id_number"),
		"id_scheme": customer.get("green_id_type") or None,
		"customer_type": customer.get("customer_type"),
	}


def _accounts_for(doc):
	heads = {t.account_head for t in doc.get("taxes") or []}
	return {
		a.name: dict(a)
		for a in frappe.get_all(
			"Account",
			filters={"name": ("in", list(heads) or [""])},
			fields=["name", "account_type", "green_zatca_tax_category", "green_zatca_exemption_code", "green_zatca_exemption_reason"],
		)
	}


def _country_codes(*names):
	codes = {}
	for name in {n for n in names if n}:
		code = frappe.db.get_value("Country", name, "code")
		codes[name] = (code or "sa").upper()
	return codes


def _build_data(doc, company, icv, pih, uuid_):
	"""Shared by the pre-submit check and the real signing. Raises mapper.DataError."""
	buyer = _buyer(doc)
	payload = {
		"name": doc.name,
		"posting_date": doc.posting_date,
		"posting_time": doc.posting_time,
		"currency": doc.currency,
		"is_return": doc.is_return,
		"is_debit_note": doc.get("is_debit_note"),
		"return_against": doc.get("return_against"),
		"remarks": doc.get("remarks"),
		"outstanding_amount": doc.outstanding_amount,
		"discount_amount": doc.get("discount_amount"),
		"apply_discount_on": doc.get("apply_discount_on"),
		"taxes": [t.as_dict() for t in doc.get("taxes") or []],
		"items": [i.as_dict() for i in doc.items],
	}
	return mapper.build_data(
		payload, _seller(company), buyer, _accounts_for(doc), company.green_invoice_types or "1100",
		_country_codes(buyer.get("country")), icv, pih, uuid_,
	)


def check_invoice(doc):
	"""List of things ZATCA would reject (empty list = ready). Never raises."""
	try:
		company = frappe.get_doc("Company", doc.company)
		_build_data(doc, company, 1, PIH_FIRST, str(uuid.uuid4()))
		return []
	except mapper.DataError as e:
		return e.problems
	except Exception:
		return []  # a check must never block saving; real errors surface when submitting


def _throw_problems(problems, company_name):
	frappe.throw(
		_("ZATCA information is missing or not supported for this invoice:<br>{0}<br><br>Fix it, then submit again. Company: {1}").format(
			"<br>".join(f"&bull; {frappe.utils.escape_html(p)}" for p in problems), get_link_to_form("Company", company_name)
		),
		title=_("ZATCA Check"),
	)


def prepare_signed_invoice(doc):
	"""Build, number (ICV/PIH) and sign the invoice XML. Returns dict(uuid, hash, qr, xml)."""
	company = frappe.get_doc("Company", doc.company)
	key_pem = get_decrypted_password("Company", doc.company, "green_private_key", raise_exception=False)
	if not (key_pem and company.green_pcsid_cert):
		frappe.throw(_("Phase 2 credentials are missing for {0}. Run Phase 2 Onboarding again.").format(doc.company))
	cert_pem = signing.pick_certificate(key_pem, company.green_pcsid_cert, company.green_ccsid_cert)
	if not cert_pem:
		frappe.throw(_("The stored private key does not belong to any ZATCA certificate of {0}. Reset and run Phase 2 Onboarding again.").format(doc.company))

	counters = frappe.db.get_value("Company", doc.company, ["green_icv", "green_last_hash"], as_dict=True, for_update=True)
	icv = cint(counters.green_icv) + 1
	pih = counters.green_last_hash or PIH_FIRST
	uuid_ = str(uuid.uuid4())

	try:
		data = _build_data(doc, company, icv, pih, uuid_)
	except mapper.DataError as e:
		_throw_problems(e.problems, doc.company)

	root, totals = invoice_xml.build_invoice(data)
	diff = abs(totals["tax_inclusive"] - invoice_xml.q2(abs(doc.grand_total)))
	if diff > invoice_xml.D("0.05"):
		frappe.throw(
			_("The invoice total ({0}) differs from the ZATCA total ({1}). Check discounts and rounding, then submit again.").format(
				invoice_xml.f2(abs(doc.grand_total)), invoice_xml.f2(totals["tax_inclusive"])
			),
			title=_("ZATCA Check"),
		)

	timestamp = f"{data['issue_date']}T{data['issue_time']}"
	seller = data["seller"]
	signed = signing.sign_invoice(
		root, key_pem, cert_pem, seller["name"], seller["vat"], timestamp, totals,
		simplified=(data["kind"] == "simplified"),
	)

	frappe.db.set_value(
		"Company", doc.company, {"green_icv": icv, "green_last_hash": signed["hash"]}, update_modified=False
	)
	return {"uuid": uuid_, "hash": signed["hash"], "qr": signed["qr"], "xml": signed["xml"]}


def attach_xml(doc):
	xml = doc.flags.get("green_xml")
	if not xml:
		return
	_store_file(doc.doctype, doc.name, f"{doc.name}.xml", xml)


def _store_file(doctype, name, file_name, content):
	frappe.get_doc(
		{
			"doctype": "File",
			"file_name": file_name,
			"attached_to_doctype": doctype,
			"attached_to_name": name,
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)


# --------------------------------------------------------------------------- send to ZATCA


def _file_name(doctype, name):
	return frappe.db.get_value(
		"File", {"attached_to_doctype": doctype, "attached_to_name": name, "file_name": f"{name}.xml"}
	)


def _read_xml(doctype, name):
	file_name = _file_name(doctype, name)
	if not file_name:
		return None
	content = frappe.get_doc("File", file_name).get_content()
	return content if isinstance(content, bytes) else content.encode("utf-8")


def _set(doctype, name, **values):
	frappe.db.set_value(doctype, name, values, update_modified=False)


def _cooldown_left():
	until = frappe.cache().get_value(COOLDOWN_KEY)
	if not until:
		return 0
	return max(0, int(float(until) - time.time()))


def _start_cooldown(seconds):
	"""Pause all sending: ZATCA's advice (at least 30 s), doubled for every consecutive 429, at most 30 min."""
	level = int(frappe.cache().get_value(LEVEL_KEY) or 0)
	wait = min(max(int(seconds or 0), BASE_COOLDOWN) * (2 ** level), MAX_COOLDOWN)
	frappe.cache().set_value(LEVEL_KEY, level + 1, expires_in_sec=6 * 3600)
	frappe.cache().set_value(COOLDOWN_KEY, str(time.time() + wait), expires_in_sec=wait)
	return wait


def _reset_backoff():
	frappe.cache().delete_value(LEVEL_KEY)
	frappe.cache().delete_value(COOLDOWN_KEY)


def resign_stored(doctype, name):
	"""Sign the stored invoice again (same content, new signature) and replace the attachment. Returns the new XML or None."""
	inv = frappe.db.get_value(doctype, name, ["company", "green_zatca_hash"], as_dict=True)
	xml = _read_xml(doctype, name)
	key_pem = get_decrypted_password("Company", inv.company, "green_private_key", raise_exception=False)
	certs = frappe.db.get_value("Company", inv.company, ["green_pcsid_cert", "green_ccsid_cert"], as_dict=True)
	cert_pem = signing.pick_certificate(key_pem, certs.green_pcsid_cert, certs.green_ccsid_cert) if key_pem else None
	if not (xml and key_pem and cert_pem):
		return None
	new = signing.resign_xml(xml, key_pem, cert_pem)
	if new["hash"] != inv.green_zatca_hash:  # the content must be unchanged, otherwise the PIH chain would break
		return None
	old = _file_name(doctype, name)
	if old:
		frappe.delete_doc("File", old, ignore_permissions=True, force=True)
	_store_file(doctype, name, f"{name}.xml", new["xml"])
	_set(doctype, name, green_zatca_qr=new["qr"])
	return new["xml"]


def submit_invoice(name, force=False, doctype="Sales Invoice"):
	"""Send one submitted invoice (Sales Invoice or POS Invoice) to ZATCA.

	Safe to call again: only invoices that are 'Not Submitted' or 'Error' are sent, an accepted invoice never is.
	While ZATCA is rate limiting this server nothing is sent (not even manually): every blocked request only makes
	the block last longer. `force=True` is for diagnostics only.
	"""
	left = 0 if force else _cooldown_left()
	if left:
		resume = (frappe.utils.now_datetime() + timedelta(seconds=left)).strftime("%H:%M")
		return {"name": name, "status": "Not Submitted", "message": f"ZATCA is rate limiting this server. Sending resumes after about {resume}."}

	# one sender at a time per invoice: a second attempt at the same moment is simply skipped
	if not frappe.db.sql(f"select name from `tab{doctype}` where name = %s for update skip locked", name):
		return {"name": name, "status": "Busy", "message": "This invoice is already being sent."}
	inv = frappe.db.get_value(
		doctype,
		name,
		["docstatus", "company", "green_zatca_status", "green_zatca_uuid", "green_zatca_hash", "green_zatca_retries"],
		as_dict=True,
	)
	if not inv or inv.docstatus != 1 or inv.green_zatca_status not in ("Not Submitted", "Error"):
		return {"name": name, "status": inv.green_zatca_status if inv else "missing", "message": ""}

	company = frappe.db.get_value("Company", inv.company, ["green_environment", "green_onboarding_status"], as_dict=True)
	token = get_decrypted_password("Company", inv.company, "green_pcsid_token", raise_exception=False)
	secret = get_decrypted_password("Company", inv.company, "green_pcsid_secret", raise_exception=False)
	xml = _read_xml(doctype, name)
	if not (token and secret and xml and inv.green_zatca_hash):
		_set(doctype, name, green_zatca_status="Error", green_zatca_error="Signed XML or production credentials not found.")
		frappe.db.commit()
		return {"name": name, "status": "Error", "message": "Signed XML or production credentials not found."}

	root = etree.fromstring(xml)
	type_name = root.xpath("//cbc:InvoiceTypeCode/@name", namespaces=NS)[0]
	mode = "clearance" if type_name.startswith("01") else "reporting"

	try:
		answer = api_client.post_invoice(company.green_environment, token, secret, mode, inv.green_zatca_hash, inv.green_zatca_uuid, xml)
	except api_client.ZatcaError as e:
		_safe_log("Green E-Invoicing KSA: ZATCA call failed", f"{name}\n{e}\n{e.details}")
		if not e.temporary:
			_set(doctype, name, green_zatca_status="Error", green_zatca_error=str(e)[:900])
			frappe.db.commit()
			return {"name": name, "status": "Error", "message": str(e)}
		if e.rate_limited:
			wait = _start_cooldown(e.retry_after)
			_set(doctype, name, green_zatca_error=f"[{frappe.utils.now_datetime().strftime('%H:%M')}] {e} Next attempt in about {wait // 60 + 1} min."[:500])
			frappe.db.commit()
			return {"name": name, "status": "Not Submitted", "message": str(e)}
		retries = cint(inv.green_zatca_retries) + 1
		stamp = frappe.utils.now_datetime().strftime("%H:%M")
		_set(doctype, name, green_zatca_retries=retries, green_zatca_error=f"[{stamp}] {e} (retry {retries}/{MAX_RETRIES})"[:500])
		frappe.db.commit()
		return {"name": name, "status": "Not Submitted", "message": str(e)}

	warnings = "; ".join(answer["warnings"])[:400]
	if answer["errors"] or answer["status"] == "ERROR":
		message = "; ".join(answer["errors"])[:900]
		# a signature problem is fixable without touching the invoice: sign the same content again, once
		if "signed-properties-hashing" in message and cint(inv.green_zatca_retries) < 1:
			_set(doctype, name, green_zatca_retries=1)
			try:
				new_xml = resign_stored(doctype, name)
			except Exception:
				new_xml = None
				_safe_log("Green E-Invoicing KSA: re-signing failed", f"{name}\n{frappe.get_traceback()}")
			if new_xml:
				frappe.db.commit()
				return submit_invoice(name, force=True, doctype=doctype)
		_set(doctype, name, green_zatca_status="Error", green_zatca_error=message)
		frappe.db.commit()
		return {"name": name, "status": "Error", "message": message}

	_reset_backoff()
	values = {"green_zatca_status": "Submitted", "green_zatca_error": (f"Accepted with warnings: {warnings}" if warnings else None)}
	if answer.get("cleared_xml"):
		cleared = etree.fromstring(answer["cleared_xml"])
		qr = cleared.xpath("//cac:AdditionalDocumentReference[cbc:ID='QR']//cbc:EmbeddedDocumentBinaryObject/text()", namespaces=NS)
		if qr:
			values["green_zatca_qr"] = qr[0].strip()
		_store_file(doctype, name, f"{name}-cleared.xml", answer["cleared_xml"])
	_set(doctype, name, **values)
	frappe.db.commit()
	return {"name": name, "status": "Submitted", "message": warnings}


def send_many(names, force=False, doctype="Sales Invoice"):
	results = []
	for index, name in enumerate(names):
		if index:
			time.sleep(1.5)  # be gentle with ZATCA's rate limit
		try:
			result = submit_invoice(name, force=force, doctype=doctype)
		except Exception:
			_safe_log("Green E-Invoicing KSA: sending to ZATCA failed", f"{name}\n{frappe.get_traceback()}")
			result = {"name": name, "status": "Error", "message": "Unexpected error, see Error Log"}
		result["doctype"] = doctype
		results.append(result)
		try:  # tell the user's open screen
			frappe.publish_realtime("green_zatca_result", message=result, user=frappe.session.user)
		except Exception:
			pass
	return results


def retry_pending():
	"""Scheduler (every 5 min): resend pending invoices of Auto companies, a few at a time, stop at the first failure."""
	if _cooldown_left():
		return
	modes = {}
	for doctype in ("Sales Invoice", "POS Invoice"):
		if not frappe.db.exists("DocType", doctype):
			continue
		rows = frappe.get_all(
			doctype,
			filters={"docstatus": 1, "green_zatca_status": "Not Submitted", "green_zatca_retries": ("<", MAX_RETRIES)},
			fields=["name", "company"],
			order_by="creation asc",
			limit_page_length=5,
		)
		for row in rows:
			if row.company not in modes:
				modes[row.company] = frappe.db.get_value("Company", row.company, "green_submission_mode")
			if modes[row.company] != "Auto":
				continue
			result = send_many([row.name], force=False, doctype=doctype)[0]
			if result["status"] != "Submitted":
				return
