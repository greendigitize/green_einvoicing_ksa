"""Who is covered by ZATCA, and is the information complete?

* A company is covered automatically when its native Country is Saudi Arabia.
  (`green_zatca_enabled` is only an override for non-KSA companies, e.g. for testing.)
* Phase 1 needs: VAT number, Street, City. Phase 2 needs more (see events/company.py).
* Everything is read from native data: Company Tax ID and the company Address.
"""
import re

import frappe
from frappe.utils import cint

from green_einvoicing_ksa.utils.party_sync import find_address

KSA = "Saudi Arabia"
VAT_PATTERN = re.compile(r"^3\d{13}3$")


def get_company_info(company):
	info = frappe.db.get_value(
		"Company",
		company,
		[
			"company_name",
			"country",
			"tax_id",
			"green_vat_number",
			"green_zatca_enabled",
			"green_phase",
			"green_onboarding_status",
		],
		as_dict=True,
	)
	if not info:
		return None
	info.vat = (info.green_vat_number or info.tax_id or "").strip()
	info.address = find_address("Company", company) or {}
	info.active = info.country == KSA or bool(cint(info.green_zatca_enabled))
	return info


def phase1_missing(info):
	missing = []
	if not info.vat:
		missing.append("VAT Registration Number")
	elif not VAT_PATTERN.match(info.vat):
		missing.append("VAT Registration Number (15 digits, starts and ends with 3)")
	if not info.address.get("address_line1"):
		missing.append("Street")
	if not info.address.get("city"):
		missing.append("City")
	return missing
