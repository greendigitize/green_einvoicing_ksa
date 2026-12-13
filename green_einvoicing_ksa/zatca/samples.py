"""The sample documents ZATCA asks for during the compliance check.

Standard (B2B) and/or Simplified (B2C), each as invoice, credit note and debit note, built with the
same XML builder and signer that real invoices will use. Nothing here touches your ERP data.
"""
import time
import uuid

import frappe

from green_einvoicing_ksa.zatca import api_client, invoice_xml, signing
from green_einvoicing_ksa.zatca.constants import PIH_FIRST

TYPES = (("388", "Invoice"), ("381", "Credit Note"), ("383", "Debit Note"))

SAMPLE_BUYER = {
	"name": "Sample Customer Co.",
	"vat": "399999999800003",
	"street": "King Fahd Road",
	"building": "2345",
	"district": "Al Malaz",
	"city": "Riyadh",
	"postal": "12622",
	"country_code": "SA",
}


def kinds_for(invoice_types):
	kinds = []
	if invoice_types[0] == "1":
		kinds.append("standard")
	if invoice_types[1] == "1":
		kinds.append("simplified")
	return kinds


def seller_from_company(doc):
	return {
		"id_number": doc.green_crn,
		"id_scheme": "CRN",
		"street": doc.green_address_street,
		"building": doc.green_address_building,
		"district": doc.green_address_district,
		"city": doc.green_address_city,
		"postal": doc.green_address_postal,
		"country_code": "SA",
		"vat": doc.green_vat_number,
		"name": doc.green_company_name_ar or doc.company_name,
	}


def run_checks(doc, environment, token, secret, key_pem, cert_pem):
	"""Send the sample documents to ZATCA. Returns a list of dict(label, ok, status, errors, warnings)."""
	seller = seller_from_company(doc)
	now = frappe.utils.now_datetime()
	issue_date, issue_time = now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")
	timestamp = f"{issue_date}T{issue_time}"  # must match IssueDate/IssueTime (KSA-25)

	results, icv, pih = [], 0, PIH_FIRST
	for kind in kinds_for(doc.green_invoice_types or "1100"):
		base_id = f"{'STD' if kind == 'standard' else 'SIM'}-{now.strftime('%H%M%S')}"
		for type_code, label in TYPES:
			if icv:
				time.sleep(2)  # stay well below ZATCA's rate limit
			icv += 1
			data = {
				"id": f"{base_id}-{type_code}",
				"uuid": str(uuid.uuid4()),
				"issue_date": issue_date,
				"issue_time": issue_time,
				"kind": kind,
				"type_code": type_code,
				"currency": "SAR",
				"icv": icv,
				"pih": pih,
				"seller": seller,
				"buyer": SAMPLE_BUYER if kind == "standard" else {"name": "Walk-in Customer"},
				"delivery_date": issue_date,
				"billing_ref": f"{base_id}-388",
				"reason": "Sample adjustment for compliance check",
				"lines": [
					{"name": "Sample item A", "qty": 2, "price": "100.00", "vat_rate": 15},
					{"name": "Sample item B", "qty": 1, "price": "50.50", "vat_rate": 15},
				],
			}
			root, totals = invoice_xml.build_invoice(data)
			signed = signing.sign_invoice(
				root, key_pem, cert_pem, seller["name"], seller["vat"], timestamp, totals, simplified=(kind == "simplified")
			)
			answer = api_client.check_compliance_invoice(environment, token, secret, signed["hash"], data["uuid"], signed["xml"])
			pih = signed["hash"]
			if any("already completed" in e for e in answer["errors"]):  # accepted by ZATCA in an earlier run
				answer = {"status": "PASS", "errors": [], "warnings": ["Already completed earlier."]}
			results.append(
				{
					"label": f"{kind.title()} {label}",
					"ok": answer["status"] in ("PASS", "WARNING") or any("already completed" in e for e in answer["errors"]),  # a type ZATCA already accepted before
					"status": answer["status"],
					"errors": answer["errors"],
					"warnings": answer["warnings"],
				}
			)
	return results
