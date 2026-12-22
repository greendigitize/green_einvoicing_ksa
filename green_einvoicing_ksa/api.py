import frappe
from frappe import _
from frappe.utils import cint, flt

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


# ---------------------------------------------------------------- Green Journal Voucher (search / view / print / export)
# A voucher is any submitted document that posted accounting entries (Sales Invoice, Payment Entry,
# Journal Entry ...), read from the native General Ledger, plus draft Journal Entries.
_STATUS = {"active": ("sub", "draft"), "submitted": ("sub",), "draft": ("draft",), "cancelled": ("canc",), "all": ("sub", "draft", "canc")}


def _like(text):
	return "%" + text.replace("%", "") + "%"


def _gl_vouchers(f, kinds, limit):
	companies = frappe.get_list("Company", pluck="name")
	if not companies:
		return []
	cond, val = ["ge.company in %(companies)s"], {"companies": companies, "limit": cint(limit)}
	cancelled = [k for k in kinds if k in ("sub", "canc")]
	cond.append("ge.is_cancelled in %(canc)s")
	val["canc"] = [0 if k == "sub" else 1 for k in cancelled]
	if f.get("company"):
		cond.append("ge.company = %(company)s")
		val["company"] = f["company"]
	if f.get("from_date"):
		cond.append("ge.posting_date >= %(from_date)s")
		val["from_date"] = f["from_date"]
	if f.get("to_date"):
		cond.append("ge.posting_date <= %(to_date)s")
		val["to_date"] = f["to_date"]
	if f.get("account"):
		cond.append("exists (select 1 from `tabGL Entry` g2 where g2.voucher_no = ge.voucher_no and g2.voucher_type = ge.voucher_type and g2.account = %(account)s)")
		val["account"] = f["account"]
	if f.get("party"):
		cond.append("exists (select 1 from `tabGL Entry` g3 where g3.voucher_no = ge.voucher_no and g3.voucher_type = ge.voucher_type and g3.party = %(party)s)")
		val["party"] = f["party"]
	text = (f.get("text") or "").strip()
	if text:
		val["like"] = _like(text)
		match = "ge.voucher_no like %(like)s or ge.voucher_type like %(like)s or ge.remarks like %(like)s or ge.party like %(like)s"
		try:
			val["amount"] = float(text.replace(",", ""))
			match += " or exists (select 1 from `tabGL Entry` g4 where g4.voucher_no = ge.voucher_no and g4.voucher_type = ge.voucher_type and (g4.debit = %(amount)s or g4.credit = %(amount)s))"
		except ValueError:
			pass
		cond.append("(" + match + ")")

	rows = frappe.db.sql(
		f"""
		select ge.voucher_type, ge.voucher_no, min(ge.posting_date) first_date, sum(ge.debit) debit, sum(ge.credit) credit,
			ge.company, max(ge.is_cancelled) is_cancelled, max(ge.creation) last_created,
			max(case when ge.remarks is null or ge.remarks in ('', 'No Remarks') then null else ge.remarks end) remarks,
			max(ge.party_type) party_type, max(ge.party) party
		from `tabGL Entry` ge
		where {' and '.join(cond)}
		group by ge.voucher_type, ge.voucher_no, ge.company
		order by first_date desc, last_created desc
		limit %(limit)s
		""",
		val,
		as_dict=True,
	)
	names = {}
	for r in rows:
		r["posting_date"], r["creation"] = r.pop("first_date"), r.pop("last_created")
		r["docstatus"] = 2 if r.is_cancelled else 1
		desc = r.remarks
		if not desc and r.party:
			key = (r.party_type, r.party)
			if key not in names:
				field = "customer_name" if r.party_type == "Customer" else "supplier_name" if r.party_type == "Supplier" else None
				names[key] = (frappe.db.get_value(r.party_type, r.party, field) if field else None) or r.party
			desc = names[key]
		r["description"] = desc or ""
	return rows


def _draft_vouchers(f, limit):
	conds = [["Journal Entry", "docstatus", "=", 0]]
	if f.get("company"):
		conds.append(["Journal Entry", "company", "=", f["company"]])
	if f.get("from_date"):
		conds.append(["Journal Entry", "posting_date", ">=", f["from_date"]])
	if f.get("to_date"):
		conds.append(["Journal Entry", "posting_date", "<=", f["to_date"]])
	if f.get("account"):
		parents = frappe.get_all("Journal Entry Account", filters={"account": f["account"]}, pluck="parent", limit_page_length=0)
		conds.append(["Journal Entry", "name", "in", list(set(parents)) or ["-"]])
	if f.get("party"):
		parents = frappe.get_all("Journal Entry Account", filters={"party": f["party"]}, pluck="parent", limit_page_length=0)
		conds.append(["Journal Entry", "name", "in", list(set(parents)) or ["-"]])
	or_conds, text = [], (f.get("text") or "").strip()
	if text:
		like = f"%{text}%"
		or_conds = [["Journal Entry", "name", "like", like], ["Journal Entry", "user_remark", "like", like]]
		try:
			or_conds.append(["Journal Entry", "total_debit", "=", float(text.replace(",", ""))])
		except ValueError:
			pass
	rows = frappe.get_list(
		"Journal Entry",
		filters=conds,
		or_filters=or_conds or None,
		fields=["name", "posting_date", "user_remark", "total_debit", "total_credit", "company", "creation"],
		order_by="posting_date desc, creation desc",
		page_length=cint(limit),
	)
	return [
		frappe._dict(
			voucher_type="Journal Entry", voucher_no=r.name, posting_date=r.posting_date, debit=r.total_debit,
			credit=r.total_credit, company=r.company, docstatus=0, description=r.user_remark or "", creation=r.creation,
		)
		for r in rows
	]


def _voucher_list(filters, start=0, limit=50):
	f = frappe.parse_json(filters) or {}
	kinds = _STATUS.get(f.get("status") or "active", _STATUS["active"])
	need = cint(start) + cint(limit)
	rows = []
	if "sub" in kinds or "canc" in kinds:
		rows += _gl_vouchers(f, kinds, need)
	if "draft" in kinds:
		rows += _draft_vouchers(f, need)
	rows.sort(key=lambda r: (str(r.posting_date), str(r.creation), r.voucher_no), reverse=True)
	return rows[cint(start): cint(start) + cint(limit)]


@frappe.whitelist()
def search_vouchers(filters=None, start=0, page_length=50):
	"""Green Journal Voucher: every voucher found in the accounts, whichever way it was created."""
	page_length = cint(page_length) or 50
	rows = _voucher_list(filters, start, page_length + 1)
	return {"rows": rows[:page_length], "more": len(rows) > page_length}


def _account_names(accounts):
	return {
		a.name: a
		for a in frappe.get_all(
			"Account", filters={"name": ["in", list(accounts) or [""]]}, fields=["name", "account_number", "account_name"], limit_page_length=0
		)
	}


def _party_name(party_type, party):
	field = "customer_name" if party_type == "Customer" else "supplier_name" if party_type == "Supplier" else None
	return (frappe.db.get_value(party_type, party, field) if field else None) or party


def voucher_data(voucher_type, voucher_no):
	"""One voucher as a plain dict (also used by the print layout)."""
	frappe.has_permission(voucher_type, "read", doc=voucher_no, throw=True)
	head = frappe.db.get_value(voucher_type, voucher_no, ["docstatus", "company", "posting_date", "owner"], as_dict=True)
	if not head:
		frappe.throw(_("{0} {1} not found.").format(voucher_type, voucher_no), frappe.DoesNotExistError)
	rows, remark, reference = [], "", ""
	if voucher_type == "Journal Entry":
		je = frappe.get_doc("Journal Entry", voucher_no)
		remark, reference = je.user_remark or "", je.cheque_no or ""
		accounts = _account_names({r.account for r in je.accounts})
		for r in je.accounts:
			a = accounts.get(r.account)
			rows.append(
				{
					"account_number": (a.account_number if a else "") or "", "account_name": a.account_name if a else r.account,
					"party": r.party, "party_name": _party_name(r.party_type, r.party) if r.party else "",
					"description": r.user_remark or "", "debit": flt(r.debit_in_account_currency), "credit": flt(r.credit_in_account_currency),
				}
			)
	else:
		gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": voucher_type, "voucher_no": voucher_no},
			fields=["account", "party_type", "party", "remarks", "debit", "credit"],
			order_by="creation, name",
			limit_page_length=0,
		)
		accounts = _account_names({g.account for g in gl})
		for g in gl:
			a = accounts.get(g.account)
			text = "" if g.remarks in (None, "", "No Remarks") else g.remarks
			rows.append(
				{
					"account_number": (a.account_number if a else "") or "", "account_name": a.account_name if a else g.account,
					"party": g.party, "party_name": _party_name(g.party_type, g.party) if g.party else "",
					"description": text, "debit": flt(g.debit), "credit": flt(g.credit),
				}
			)
		remark = next((r["description"] for r in rows if r["description"]), "")
		party = next((r["party_name"] for r in rows if r["party_name"]), "")
		if party and not remark:
			remark = party
	return {
		"voucher_type": voucher_type,
		"name": voucher_no,
		"posting_date": head.posting_date,
		"company": head.company,
		"currency": frappe.get_cached_value("Company", head.company, "default_currency"),
		"user_remark": remark,
		"cheque_no": reference,
		"docstatus": head.docstatus,
		"issued_by": frappe.db.get_value("User", head.owner, "full_name") or head.owner,
		"total_debit": sum(r["debit"] for r in rows),
		"total_credit": sum(r["credit"] for r in rows),
		"rows": rows,
	}


def green_voucher(doc):
	"""Jinja method of the print layout: the voucher dict of a Journal Entry document."""
	return voucher_data(doc.doctype, doc.name)


@frappe.whitelist()
def get_voucher(voucher_type, voucher_no):
	return voucher_data(voucher_type, voucher_no)


def _voucher_html(voucher_type, voucher_no):
	"""The Debit | Credit layout with the company Letter Head (header and footer)."""
	v = voucher_data(voucher_type, voucher_no)
	path = frappe.get_app_path("green_einvoicing_ksa", "templates", "print_formats", "green_journal_voucher.html")
	fonts = "file://" + frappe.get_app_path("green_einvoicing_ksa", "public", "fonts")
	with open(path, encoding="utf-8") as fh:
		body = frappe.render_template(fh.read(), {"doc": v, "green_voucher": lambda d: d, "font_base": fonts})
	letter_head = frappe.get_cached_value("Company", v["company"], "default_letter_head") or frappe.db.get_value(
		"Letter Head", {"is_default": 1}, "name"
	)
	head = foot = ""
	if letter_head:
		lh = frappe.db.get_value("Letter Head", letter_head, ["content", "footer"], as_dict=True) or {}
		document = frappe.get_doc(voucher_type, voucher_no)
		# a Letter Head may contain Jinja (company name, address ...): render it with the voucher
		for key in ("content", "footer"):
			text = lh.get(key) or ""
			if text:
				try:
					text = frappe.render_template(text, {"doc": document})
				except Exception:
					frappe.clear_last_message()
					text = ""
			if key == "content":
				head = text
			else:
				foot = text
	return f'<html><head><meta charset="utf-8"></head><body>{head}{body}{foot}</body></html>'


@frappe.whitelist()
def voucher_pdf(voucher_type, voucher_no, inline=0):
	"""PDF of any voucher (opens in the browser PDF viewer, which has its own Print button)."""
	from frappe.utils.pdf import get_pdf

	html = _voucher_html(voucher_type, voucher_no)
	options = {"margin-top": "8mm", "margin-bottom": "8mm", "margin-left": "8mm", "margin-right": "8mm"}
	frappe.response["filename"] = f"{voucher_no}.pdf"
	frappe.response["filecontent"] = get_pdf(html, options)
	frappe.response["type"] = "pdf"
	if cint(inline):
		frappe.response["display_content_as"] = "inline"


@frappe.whitelist()
def export_vouchers(filters=None, voucher_type=None, voucher_no=None):
	"""Excel file with the lines of one voucher, or of every voucher in the current search."""
	from frappe.utils.xlsxutils import make_xlsx

	if voucher_no:
		refs = [(voucher_type, voucher_no)]
		company = frappe.db.get_value(voucher_type, voucher_no, "company")
	else:
		refs = [(r.voucher_type, r.voucher_no) for r in _voucher_list(filters, 0, 3000)]
		company = (frappe.parse_json(filters) or {}).get("company") or ""
	status = {0: "Draft", 1: "Submitted", 2: "Cancelled"}
	data = [[company], [_("Journal Vouchers") if not voucher_no else _("Journal Voucher")], []]
	data.append(["Voucher Type", "Voucher", "Date", "Status", "Account No", "Account", "Party", "Description", "Debit", "Credit"])
	for vt, vn in refs:
		v = voucher_data(vt, vn)
		for r in v["rows"]:
			data.append(
				[vt, vn, str(v["posting_date"]), status.get(v["docstatus"], ""), r["account_number"], r["account_name"], r["party_name"] or "", r["description"] or v["user_remark"] or "", r["debit"], r["credit"]]
			)
	frappe.response["filename"] = f"{voucher_no or 'Green_Journal_Vouchers'}.xlsx"
	frappe.response["filecontent"] = make_xlsx(data, "Vouchers", column_widths=[16, 20, 12, 11, 12, 34, 24, 44, 14, 14]).getvalue()
	frappe.response["type"] = "binary"
