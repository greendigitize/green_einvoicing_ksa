"""Run on the server to see exactly what the ZATCA gateway answers:

    bench --site yoursite execute green_einvoicing_ksa.zatca.diagnose.run

Sends CSR variants to the SANDBOX (any OTP is accepted there) and prints the raw answers.
Includes a CSR made by the OpenSSL command line with ZATCA's documented config, as a reference.
Nothing is saved on the site.
"""
import base64
import os
import subprocess
import tempfile

import requests

from green_einvoicing_ksa.zatca import api_client, csr

SAMPLE = {
	"vat_number": "399999999900003",
	"organization": "Maximum Speed Tech Supply LTD",
	"branch": "Riyadh Branch",
	"egs_name": "TST-886431145-399999999900003",
	"industry": "Supply activities",
	"invoice_types": "1100",
	"address": "RRRD2929",
}

OPENSSL_CONFIG = """oid_section = OIDs
[ OIDs ]
certificateTemplateName= 1.3.6.1.4.1.311.20.2

[ req ]
default_bits = 2048
req_extensions = req_ext
prompt = no
default_md = sha256
distinguished_name = dn

[ dn ]
C=SA
OU={branch}
O={organization}
CN={egs_name}

[req_ext]
certificateTemplateName = ASN1:PRINTABLESTRING:{template}
subjectAltName = dirName:alt_names

[alt_names]
SN=1-TST|2-TST|3-ed22f1d8-e6a2-1118-9b58-d9a8f11e445f
UID={vat_number}
title={invoice_types}
registeredAddress={address}
businessCategory={industry}
"""

HEADERS = {
	"Accept": "application/json",
	"Accept-Language": "en",
	"Accept-Version": "V2",
	"Content-Type": "application/json",
}


def _openssl_csr(data, template):
	"""CSR from the OpenSSL command line, exactly like ZATCA's onboarding documents."""
	with tempfile.TemporaryDirectory() as tmp:
		key, cfg, out = (os.path.join(tmp, n) for n in ("key.pem", "cfg.cnf", "csr.pem"))
		with open(cfg, "w") as f:
			f.write(OPENSSL_CONFIG.format(template=template, **data))
		subprocess.run(["openssl", "ecparam", "-name", "secp256k1", "-genkey", "-noout", "-out", key], check=True, capture_output=True)
		subprocess.run(["openssl", "req", "-new", "-sha256", "-key", key, "-config", cfg, "-out", out], check=True, capture_output=True)
		with open(out) as f:
			return f.read()


def _post(url, csr_text, otp="123345", raw=False):
	value = csr_text if raw else base64.b64encode(csr_text.encode("ascii")).decode("ascii")
	return requests.post(url, json={"csr": value}, headers={**HEADERS, "OTP": otp}, timeout=45)


def _show(label, resp):
	text = resp.text.replace("\n", " ")
	if resp.status_code == 200:
		try:
			data = resp.json()
			text = f"requestID={data.get('requestID')} disposition={data.get('dispositionMessage')} (certificate received)"
		except ValueError:
			pass
	print(f"{label}\n    -> HTTP {resp.status_code} | {text[:300]}\n")


def run(environment="Sandbox"):
	url = f"{api_client.BASES[environment]}/compliance"
	template = csr.TEMPLATE_NAMES[environment]
	print(f"\nTarget: {url}\nTemplate: {template}\n")

	tests = []
	try:
		tests.append(("1. OpenSSL command-line CSR (ZATCA documented config)", _openssl_csr(SAMPLE, template), False))
	except Exception as e:  # noqa: BLE001
		print(f"1. OpenSSL CSR could not be created: {e}\n")

	_p, py_csr, _u = csr.generate_csr(environment=environment, **SAMPLE)
	tests.append(("2. Python (cryptography) CSR, same data", py_csr, False))
	tests.append(("3. Python CSR with Windows line endings", py_csr.replace("\n", "\r\n"), False))
	tests.append(("4. Python CSR sent as plain PEM (not base64)", py_csr, True))

	for label, text, raw in tests:
		try:
			_show(label, _post(url, text, raw=raw))
		except requests.RequestException as e:
			print(f"{label}: network error: {e}\n")

	# keep the two CSRs for comparison
	try:
		with open("/tmp/csr_python.pem", "w") as f:
			f.write(py_csr)
		if tests and tests[0][0].startswith("1."):
			with open("/tmp/csr_openssl.pem", "w") as f:
				f.write(tests[0][1])
		print("CSR files saved: /tmp/csr_python.pem and /tmp/csr_openssl.pem")
	except OSError:
		pass



def try_invoice(name=None, timeout=120, doctype="Sales Invoice"):
	"""Send ONE stored invoice to ZATCA and print the raw answer. Changes nothing on the site.

	    bench --site yoursite execute green_einvoicing_ksa.zatca.diagnose.try_invoice
	    bench --site yoursite execute green_einvoicing_ksa.zatca.diagnose.try_invoice --kwargs "{'name': 'ACC-SINV-2026-00012'}"
	"""
	import time

	import frappe
	from frappe.utils.password import get_decrypted_password
	from lxml import etree

	from green_einvoicing_ksa.zatca import submission

	name = name or frappe.db.get_value(
		doctype, {"docstatus": 1, "green_zatca_status": ("in", ("Not Submitted", "Error"))}, "name", order_by="creation asc"
	)
	if not name:
		print("No pending invoice found.")
		return
	inv = frappe.db.get_value(
		doctype, name, ["company", "green_zatca_uuid", "green_zatca_hash", "green_zatca_status"], as_dict=True
	)
	company = frappe.db.get_value("Company", inv.company, ["green_environment"], as_dict=True)
	token = get_decrypted_password("Company", inv.company, "green_pcsid_token", raise_exception=False)
	secret = get_decrypted_password("Company", inv.company, "green_pcsid_secret", raise_exception=False)
	xml = submission._read_xml(doctype, name)
	root = etree.fromstring(xml)
	type_name = root.xpath("//cbc:InvoiceTypeCode/@name", namespaces=submission.NS)[0]
	mode = "clearance" if type_name.startswith("01") else "reporting"
	path = "invoices/clearance/single" if mode == "clearance" else "invoices/reporting/single"
	url = f"{api_client.BASES[company.green_environment]}/{path}"
	headers = api_client._auth_headers(token, secret)
	headers["Clearance-Status"] = "1" if mode == "clearance" else "0"
	body = {"invoiceHash": inv.green_zatca_hash, "uuid": inv.green_zatca_uuid, "invoice": base64.b64encode(xml).decode()}

	print(f"\nInvoice {name} ({inv.green_zatca_status}) | {mode} | XML {len(xml)} bytes\nPOST {url}\n")
	start = time.time()
	try:
		resp = requests.post(url, json=body, headers=headers, timeout=timeout)
	except requests.RequestException as e:
		print(f"NO ANSWER after {time.time() - start:.1f}s: {e}")
		return
	print(f"HTTP {resp.status_code} after {time.time() - start:.1f}s")
	keep = ("content-type", "retry-after", "date", "server")
	for key, value in resp.headers.items():
		if key.lower() in keep or key.lower().startswith(("x-", "ratelimit")):
			print(f"  {key}: {value}")
	print("Body:", resp.text[:1200])
	print("\n(Nothing was changed in the system. Use the Send to ZATCA button to send for real.)")


def ping():
	"""ONE gentle request: how does the ZATCA gateway answer this server right now?"""
	import time

	url = api_client.BASES["Sandbox"]
	start = time.time()
	try:
		resp = requests.get(url, timeout=60)
	except requests.RequestException as e:
		print(f"No answer after {time.time() - start:.1f}s: {e}")
		return
	text = resp.text[:200].replace("\n", " ")
	print(f"HTTP {resp.status_code} in {time.time() - start:.1f}s")
	if resp.status_code == 429:
		print("-> still rate limited by Cloudflare (error 1015). Wait longer, or try another network.")
	else:
		print("-> the gateway answers normally. Sending invoices should work now.")
		print("   Body:", text)


def status():
	"""Is automatic/manual sending paused because ZATCA rate limited us?"""
	from green_einvoicing_ksa.zatca import submission

	left = submission._cooldown_left()
	print(f"Paused for another {left} seconds." if left else "Not paused.")


def clear_cooldown():
	"""Only use this when you are sure the block is gone (ping answers normally)."""
	from green_einvoicing_ksa.zatca import submission

	submission._reset_backoff()
	print("Pause cleared.")


def verify_invoice(name, doctype="Sales Invoice"):
	"""Check the stored signed XML of an invoice the way ZATCA does. Nothing is sent, nothing is changed.

	    bench --site yoursite execute green_einvoicing_ksa.zatca.diagnose.verify_invoice --kwargs "{'name': 'ACC-SINV-2026-00007'}"
	"""
	import frappe

	from green_einvoicing_ksa.zatca import signing, submission

	xml = submission._read_xml(doctype, name)
	if not xml:
		print("No stored XML found for", name)
		return
	status = frappe.db.get_value(doctype, name, ["green_zatca_status", "green_zatca_error"], as_dict=True)
	print(f"\n{doctype} {name}: status={status.green_zatca_status}\nmessage={status.green_zatca_error}\n")
	for check, ok, detail in signing.verify_xml(xml):
		print(("PASS  " if ok else "FAIL  ") + check + (f"   [{detail}]" if detail and not ok else ""))


def check_keys(company=None):
	"""Does the stored private key belong to the CSR and to the certificates ZATCA issued?

	In the SANDBOX the certificates are usually not made for our key (mock), in Simulation/Production they must match.
	"""
	import frappe
	from frappe.utils.password import get_decrypted_password

	from green_einvoicing_ksa.zatca import signing

	company = company or frappe.db.get_value("Company", {"green_onboarding_status": "Onboarded"}, "name")
	doc = frappe.get_doc("Company", company)
	key = get_decrypted_password("Company", company, "green_private_key", raise_exception=False)
	print(f"\nCompany {company} ({doc.green_environment})")
	for label, pem in (("CSR we sent", doc.green_csr), ("Compliance certificate", doc.green_ccsid_cert), ("Production certificate", doc.green_pcsid_cert)):
		if not (key and pem):
			print(f"  {label}: not stored")
			continue
		print(f"  Private key matches the {label}: {signing.key_matches(key, pem)}")


def experiment(name, doctype="Sales Invoice"):
	"""Send ONE rejected invoice again, signed in different ways, until ZATCA accepts one (6 s apart).

	    bench --site yoursite execute green_einvoicing_ksa.zatca.diagnose.experiment --kwargs "{'name': 'ACC-SINV-2026-00008'}"

	(keep the whole command on ONE line)
	The invoice content never changes, so the invoice hash and the PIH chain stay valid. If a variant is accepted the invoice is
	marked Submitted and the variant that worked is printed.
	"""
	import time

	import frappe
	from frappe.utils.password import get_decrypted_password
	from lxml import etree

	from green_einvoicing_ksa.zatca import signing, submission

	inv = frappe.db.get_value(
		doctype, name, ["company", "green_zatca_uuid", "green_zatca_hash", "green_zatca_status"], as_dict=True
	)
	if inv.green_zatca_status == "Submitted":
		print("This invoice is already accepted by ZATCA. Nothing to do.")
		return
	company = frappe.db.get_value(
		"Company", inv.company, ["green_environment", "green_pcsid_cert", "green_ccsid_cert"], as_dict=True
	)
	key = get_decrypted_password("Company", inv.company, "green_private_key", raise_exception=False)
	token = get_decrypted_password("Company", inv.company, "green_pcsid_token", raise_exception=False)
	secret = get_decrypted_password("Company", inv.company, "green_pcsid_secret", raise_exception=False)
	xml = submission._read_xml(doctype, name)
	matching = signing.pick_certificate(key, company.green_pcsid_cert, company.green_ccsid_cert)

	variants = [
		("current signing (indented, no Z, issuer with spaces, DigestMethod self-closing)", {}, matching),
		("same, SigningTime with Z", {"time": "z"}, matching),
		("same, issuer without spaces", {"issuer": "compact"}, matching),
		("same, DigestMethod hashed as <a></a>", {"props": "exclusive"}, matching),
		("same, no indentation", {"pretty": False}, matching),
		("same, inclusive c14n", {"props": "inclusive"}, matching),
	]
	print(f"\n{doctype} {name}: sending up to {len(variants)} variants to {company.green_environment}")
	print("certificate used:", "production" if matching == company.green_pcsid_cert else "compliance (the production one does not match our key)", "\n")
	for label, options, cert in variants:
		new = signing.resign_xml(xml, key, cert, options=options)
		type_name = etree.fromstring(new["xml"]).xpath("//cbc:InvoiceTypeCode/@name", namespaces=submission.NS)[0]
		mode = "clearance" if type_name.startswith("01") else "reporting"
		try:
			answer = api_client.post_invoice(company.green_environment, token, secret, mode, new["hash"], inv.green_zatca_uuid, new["xml"])
		except api_client.ZatcaError as e:
			print(f"- {label}\n    -> no answer: {e}\n    (stopping: {'rate limited, wait and try later' if e.rate_limited else 'network problem'})")
			return
		errors = "; ".join(answer["errors"]) or "-"
		print(f"- {label}\n    -> {answer['status']} (HTTP {answer['http']}) {errors[:200]}")
		if answer["status"] in ("PASS", "WARNING") and not answer["errors"]:
			old = submission._file_name(doctype, name)
			if old:
				frappe.delete_doc("File", old, ignore_permissions=True, force=True)
			submission._store_file(doctype, name, f"{name}.xml", new["xml"])
			submission._set(doctype, name, green_zatca_status="Submitted", green_zatca_error=None, green_zatca_qr=new["qr"])
			frappe.db.commit()
			print(f"\nACCEPTED with: {label}\nThe invoice is now marked Submitted. Send this line to the developer.")
			return
		time.sleep(6)
	print("\nNo variant was accepted. Send this whole output to the developer.")


def cross_test(name, doctype="Sales Invoice"):
	"""SANDBOX only. Finds out whether a rejected invoice is wrong itself, or whether the reporting endpoint rejects anything we sign.

	    bench --site yoursite execute green_einvoicing_ksa.zatca.diagnose.cross_test --kwargs "{'name': 'ACC-SINV-2026-00008'}"

	A: the real invoice -> compliance endpoint (Compliance CSID)
	B: a fresh sample simplified invoice -> compliance endpoint (control, should pass)
	C: the same sample -> reporting endpoint (Production CSID)
	"""
	import time
	import uuid as uuid_lib
	from datetime import datetime

	import frappe
	from frappe.utils.password import get_decrypted_password

	from green_einvoicing_ksa.zatca import invoice_xml, samples, signing, submission
	from green_einvoicing_ksa.zatca.constants import PIH_FIRST

	inv = frappe.db.get_value(doctype, name, ["company", "green_zatca_uuid", "green_zatca_hash"], as_dict=True)
	company = frappe.get_doc("Company", inv.company)
	if company.green_environment != "Sandbox":
		print("This test only runs in the Sandbox environment.")
		return
	key = get_decrypted_password("Company", inv.company, "green_private_key", raise_exception=False)
	c_token = get_decrypted_password("Company", inv.company, "green_ccsid_token", raise_exception=False)
	c_secret = get_decrypted_password("Company", inv.company, "green_ccsid_secret", raise_exception=False)
	p_token = get_decrypted_password("Company", inv.company, "green_pcsid_token", raise_exception=False)
	p_secret = get_decrypted_password("Company", inv.company, "green_pcsid_secret", raise_exception=False)
	env = company.green_environment

	def show(label, answer):
		errors = "; ".join(answer["errors"]) or "-"
		warnings = "; ".join(answer["warnings"]) or "-"
		print(f"- {label}\n    -> {answer['status']} (HTTP {answer['http']})\n       errors: {errors[:250]}\n       warnings: {warnings[:200]}")

	print(f"\n{doctype} {name} ({env})\n")
	try:
		xml = submission._read_xml(doctype, name)
		show("A. the real invoice -> compliance endpoint", api_client.check_compliance_invoice(env, c_token, c_secret, inv.green_zatca_hash, inv.green_zatca_uuid, xml))
		time.sleep(6)

		seller = samples.seller_from_company(company)
		now = datetime.now()
		data = {
			"id": "CROSS-" + now.strftime("%H%M%S"), "uuid": str(uuid_lib.uuid4()), "issue_date": now.strftime("%Y-%m-%d"),
			"issue_time": now.strftime("%H:%M:%S"), "kind": "simplified", "type_code": "388", "currency": "SAR", "icv": 1,
			"pih": PIH_FIRST, "seller": seller, "buyer": {"name": "Walk-in Customer"},
			"lines": [{"name": "Sample item", "qty": 1, "price": "100.00", "vat_rate": 15}],
		}
		root, totals = invoice_xml.build_invoice(data)
		signed = signing.sign_invoice(
			root, key, company.green_ccsid_cert, seller["name"], seller["vat"], f"{data['issue_date']}T{data['issue_time']}", totals, True
		)
		show("B. a sample simplified invoice -> compliance endpoint (control)", api_client.check_compliance_invoice(env, c_token, c_secret, signed["hash"], data["uuid"], signed["xml"]))
		time.sleep(6)
		show("C. the same sample -> REPORTING endpoint", api_client.post_invoice(env, p_token, p_secret, "reporting", signed["hash"], data["uuid"], signed["xml"]))
	except api_client.ZatcaError as e:
		print(f"\nStopped: {e}")
		return

	print("""
How to read it:
  A passes, C rejected  -> the invoice is fine; the sandbox reporting endpoint rejects whatever we sign (credentials / shared sandbox).
  A rejected too        -> something in the invoice content, send the whole output to the developer.
  C accepted            -> the reporting endpoint works; the real invoice differs from the sample in some detail.""")


def compliance_variants(company=None):
	"""SIMULATION/PRODUCTION onboarding helper: tries ways of writing the signed properties on a sample SIMPLIFIED invoice
	against the compliance endpoint (Compliance CSID, no OTP needed) and stops at the first one ZATCA accepts.

	    bench --site yoursite execute green_einvoicing_ksa.zatca.diagnose.compliance_variants --kwargs "{'company': 'Company Name'}"

	Nothing is changed on the site. A rejected sample is not counted by ZATCA.
	"""
	import itertools
	import time
	import uuid as uuid_lib
	from datetime import datetime

	import frappe
	from frappe.utils.password import get_decrypted_password

	from green_einvoicing_ksa.zatca import invoice_xml, samples, signing
	from green_einvoicing_ksa.zatca.constants import PIH_FIRST

	company = company or frappe.db.get_value(
		"Company", {"green_onboarding_status": ["in", ["Compliance CSID Issued", "Compliance Passed"]]}, "name"
	)
	doc = frappe.get_doc("Company", company)
	env = doc.green_environment
	key = get_decrypted_password("Company", company, "green_private_key", raise_exception=False)
	token = get_decrypted_password("Company", company, "green_ccsid_token", raise_exception=False)
	secret = get_decrypted_password("Company", company, "green_ccsid_secret", raise_exception=False)
	if not (key and token and secret and doc.green_ccsid_cert):
		print("This company has no Compliance CSID yet. Run Phase 2 Onboarding first.")
		return
	seller = samples.seller_from_company(doc)

	grid = itertools.product(
		({}, {"props": "exclusive"}),  # current signing first
		({}, {"time": "z"}),
		({}, {"issuer": "compact"}, {"issuer": "reversed"}),
		({}, {"pretty": False}),
	)
	print(f"\nCompany {company} ({env}): trying signing variants on a sample simplified invoice\n")
	for index, parts in enumerate(grid, start=1):
		options = {}
		for part in parts:
			options.update(part)
		now = datetime.now()
		data = {
			"id": "VAR-" + now.strftime("%H%M%S"), "uuid": str(uuid_lib.uuid4()), "issue_date": now.strftime("%Y-%m-%d"),
			"issue_time": now.strftime("%H:%M:%S"), "kind": "simplified", "type_code": "388", "currency": "SAR", "icv": 1,
			"pih": PIH_FIRST, "seller": seller, "buyer": {"name": "Walk-in Customer"},
			"lines": [{"name": "Sample item", "qty": 1, "price": "100.00", "vat_rate": 15}],
		}
		root, totals = invoice_xml.build_invoice(data)
		signed = signing.sign_invoice(
			root, key, doc.green_ccsid_cert, seller["name"], seller["vat"], f"{data['issue_date']}T{data['issue_time']}",
			totals, True, options=options,
		)
		try:
			answer = api_client.check_compliance_invoice(env, token, secret, signed["hash"], data["uuid"], signed["xml"])
		except api_client.ZatcaError as e:
			print(f"stopped: {e}")
			return
		errors = "; ".join(answer["errors"]) or "-"
		print(f"{index:2d}. {options or 'current signing'} -> {answer['status']} (HTTP {answer['http']}) {errors[:90]}")
		if answer["status"] in ("PASS", "WARNING") and not answer["errors"]:
			print(f"\nACCEPTED with {options or 'current signing'}. Send this whole output to the developer.")
			return
		time.sleep(4)
	print("\nNo variant was accepted. Send this whole output to the developer.")
