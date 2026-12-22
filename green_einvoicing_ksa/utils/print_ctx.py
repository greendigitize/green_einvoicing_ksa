"""Everything the print format needs, computed once on the server.

Called from Jinja as green_print_context(doc). No JavaScript and no external
images are needed to print, which keeps preview and PDF fast.
"""

import frappe
from frappe.utils import cstr, flt, formatdate, get_fullname, get_time, strip_html

from green_einvoicing_ksa.utils.party_sync import ADDRESS_MAP, find_address
from green_einvoicing_ksa.utils.arabic_words import amount_in_words
from green_einvoicing_ksa.utils.qr import qr_data_uri, qr_print_uri
from green_einvoicing_ksa.utils.item_tax import item_wise


def _n(value, precision=2):
	return f"{flt(value, precision):,.{precision}f}"


def _qty(value):
	value = flt(value, 3)
	if value == int(value):
		return f"{int(value):,}"
	return f"{value:,.3f}".rstrip("0").rstrip(".")


def _address_line(row):
	if not row:
		return ""
	parts = [
		cstr(row.get("green_building_number")),
		cstr(row.get("address_line1")),
		cstr(row.get("address_line2")),
		cstr(row.get("green_district")),
		" ".join(p for p in (cstr(row.get("city")), cstr(row.get("pincode"))) if p),
		cstr(row.get("country")),
	]
	return ", ".join(p.strip() for p in parts if p and p.strip())


def _addr(row):
	row = row or {}
	street, district = cstr(row.get("address_line1")), cstr(row.get("green_district"))
	city, country = cstr(row.get("city")), cstr(row.get("country"))
	return frappe._dict(
		street=street,
		district=district,
		city=city,
		country=country,
		postal=cstr(row.get("pincode")),
		building=cstr(row.get("green_building_number")),
		additional=cstr(row.get("address_line2")),
		text=", ".join(p for p in (street, district, city, country) if p),
	)


def _address_row(name):
	if not name:
		return None
	return frappe.db.get_value("Address", name, list(ADDRESS_MAP.values()), as_dict=True)


def _item_vat(doc):
	"""item key (item_code or item_name) -> [rate, vat amount] summed over all tax rows."""
	result = {}
	for tax in doc.get("taxes") or []:
		for key, value in item_wise(doc, tax).items():
			entry = result.setdefault(key, [0, 0])
			entry[0] = max(entry[0], flt(value[0]))
			entry[1] += flt(value[1])
	return result


def _clock(value):
	"""HH:MM:SS, also for values like 7:48:4.123456."""
	try:
		return get_time(value).strftime("%H:%M:%S")
	except Exception:
		return cstr(value)[:8]


def green_font_base():
	"""Where the bundled fonts are loaded from.

	While a PDF is being made on the server (wkhtmltopdf) they are read straight from the app folder, so the PDF
	never depends on the site name resolving on the server; in the browser the normal /assets URL is used (empty
	string = use that).
	"""
	path = ""
	try:
		path = frappe.request.path if frappe.request else ""
	except Exception:
		path = ""
	if not path or "download_pdf" in path or "print_by_server" in path or "get_pdf" in path:
		return "file://" + frappe.get_app_path("green_einvoicing_ksa", "public", "fonts")
	return ""


def green_print_context(doc, use_snapshot=True):
	company = (
		frappe.db.get_value(
			"Company",
			doc.company,
			[
				"company_name", "tax_id", "green_vat_number", "green_crn", "green_company_name_ar",
				"company_logo", "phone_no", "email", "website",
			],
			as_dict=True,
		)
		or frappe._dict()
	)
	seller_addr = (doc.get("company_address") and _address_row(doc.company_address)) or find_address(
		"Company", doc.company
	)

	buyer = (
		frappe.db.get_value(
			"Customer",
			doc.customer,
			["tax_id", "green_vat_number", "green_id_type", "green_id_number"],
			as_dict=True,
		)
		or frappe._dict()
	)
	buyer_addr = (doc.get("customer_address") and _address_row(doc.customer_address)) or find_address(
		"Customer", doc.customer
	)
	buyer_vat = buyer.get("green_vat_number") or buyer.get("tax_id")

	if doc.get("is_return"):
		title_en, title_ar = "Credit Note", "إشعار دائن"
	elif doc.get("is_debit_note"):
		title_en, title_ar = "Debit Note", "إشعار مدين"
	elif buyer_vat:
		title_en, title_ar = "Tax Invoice", "فاتورة ضريبية"
	else:
		title_en, title_ar = "Simplified Tax Invoice", "فاتورة ضريبية مبسطة"

	item_vat = _item_vat(doc)

	rows = []
	for index, item in enumerate(doc.get("items") or [], start=1):
		vat = item_vat.get(item.item_code or item.item_name) or [0, 0]
		net = flt(item.net_amount)
		desc = cstr(strip_html(item.description or "")).strip()
		if desc == cstr(item.item_name).strip():
			desc = ""
		rows.append(
			{
				"idx": index,
				"name": item.item_name,
				"desc": desc[:100],
				"qty": _qty(item.qty),
				"uom": item.uom or "",
				"rate": _n(item.rate),
				"net": _n(net),
				"vat_rate": f"{flt(vat[0]):g}%",
				"vat": _n(vat[1]),
				"total": _n(net + flt(vat[1])),
			}
		)

	rates = {entry[0] for entry in item_vat.values()}
	if len(rates) == 1:
		rate = next(iter(rates))
		vat_label_en, vat_label_ar = f"VAT {rate:g}%", f"الضريبة {rate:g}%"
	else:
		vat_label_en, vat_label_ar = "VAT", "ضريبة القيمة المضافة"

	payments = [p.mode_of_payment for p in (doc.get("payments") or []) if p.get("mode_of_payment") and flt(p.get("amount"))]
	payment_type = ", ".join(dict.fromkeys(payments)) or ("Customer Account" if flt(doc.get("outstanding_amount")) else "")
	buyer_address = _addr(buyer_addr)
	seller_address_parts = _addr(seller_addr)
	grand = flt(doc.get("grand_total"))
	outstanding = flt(doc.get("outstanding_amount"))
	sales_team = doc.get("sales_team") or []
	remarks = cstr(doc.get("remarks")).strip()
	qr_text = doc.get("green_zatca_qr")

	ctx = frappe._dict(
		title_en=title_en,
		title_ar=title_ar,
		currency=doc.get("currency"),
		# seller
		seller_name=company.get("company_name") or doc.company,
		seller_name_ar=company.get("green_company_name_ar"),
		seller_vat=company.get("green_vat_number") or company.get("tax_id"),
		seller_crn=company.get("green_crn"),
		seller_address=_address_line(seller_addr),
		seller_phone=company.get("phone_no"),
		seller_email=company.get("email"),
		logo=company.get("company_logo"),
		# buyer
		buyer_name=doc.get("customer_name") or doc.customer,
		buyer_id=doc.customer,
		buyer_vat=buyer_vat,
		buyer_other_id=" ".join(
			p for p in (cstr(buyer.get("green_id_type")), cstr(buyer.get("green_id_number"))) if p
		),
		buyer_mobile=doc.get("contact_mobile"),
		buyer_address=_address_line(buyer_addr),
		# invoice info
		date=formatdate(doc.posting_date),
		time=_clock(doc.get("posting_time")),
		due_date=formatdate(doc.due_date) if doc.get("due_date") else "",
		warehouse=doc.get("set_warehouse") or ((doc.get("items") or [frappe._dict()])[0].get("warehouse") or ""),
		issued_by=get_fullname(doc.owner) if doc.get("owner") else "",
		salesman=sales_team[0].sales_person if sales_team else "",
		remarks="" if remarks.lower() in ("", "no remarks") else remarks,
		# lines and totals (already formatted)
		rows=rows,
		total_qty=_qty(doc.get("total_qty")),
		amount=_n(doc.get("total")),
		net_total=_n(doc.get("net_total")),
		discount=_n(doc.get("discount_amount")),
		vat_total=_n(doc.get("total_taxes_and_charges")),
		vat_label_en=vat_label_en,
		vat_label_ar=vat_label_ar,
		grand_total=_n(grand),
		paid=_n(grand - outstanding),
		outstanding=_n(outstanding),
		in_words=doc.get("in_words") or "",
		words_ar=amount_in_words(grand, doc.get("currency") or "SAR"),
		seller_addr=seller_address_parts,
		seller_website=company.get("website"),
		buyer_addr=buyer_address,
		supply_date=formatdate(doc.get("delivery_date") or doc.posting_date),
		payment_terms=doc.get("payment_terms_template") or "",
		reference=doc.get("po_no") or "",
		payment_type=payment_type,
		place_of_supply=buyer_address.district or buyer_address.city or seller_address_parts.city,
		contact_no=doc.get("contact_mobile") or "",
		# qr
		qr_text=qr_text,
		qr_uri=qr_data_uri(qr_text),
		qr_print_uri=qr_print_uri(qr_text),
	)

	if use_snapshot:
		from green_einvoicing_ksa.utils.snapshot import apply_snapshot

		apply_snapshot(doc, ctx)
	return ctx
