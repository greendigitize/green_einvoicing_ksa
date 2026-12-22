import frappe
from frappe import _
from frappe.utils import flt, get_datetime, get_link_to_form

from green_einvoicing_ksa.utils.compliance import get_company_info, phase1_missing
from green_einvoicing_ksa.utils.qr import phase1_qr


def _timestamp(doc):
	try:
		value = get_datetime(f"{doc.posting_date} {doc.posting_time}")
	except Exception:
		value = frappe.utils.now_datetime()
	return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_qr(doc, info):
	if not info.vat:
		return None
	try:
		return phase1_qr(
			info.company_name,
			info.vat,
			_timestamp(doc),
			f"{abs(flt(doc.base_grand_total)):.2f}",
			f"{abs(flt(doc.base_total_taxes_and_charges)):.2f}",
		)
	except ValueError as e:
		frappe.throw(_("Cannot create the ZATCA QR code: {0}").format(e))


def _skip(doc):
	"""A Sales Invoice made by POS closing only merges POS Invoices that were already sent one by one."""
	return bool(doc.get("is_consolidated"))


def validate(doc, method=None):
	"""Drafts: keep the Phase 1 QR current (no errors here, only on submit)."""
	if doc.docstatus != 0 or _skip(doc):
		return

	doc.green_zatca_status = None
	doc.green_zatca_uuid = None
	doc.green_zatca_hash = None
	doc.green_zatca_error = None
	doc.green_zatca_retries = 0

	info = get_company_info(doc.company)
	if not info or not info.active:
		doc.green_zatca_qr = None
		return
	if info.green_phase == "Phase 2":
		doc.green_zatca_qr = None  # the signed Phase 2 QR is created when the invoice is submitted
		_warn_if_not_ready(doc)
		return
	doc.green_zatca_qr = _build_qr(doc, info)


def _warn_if_not_ready(doc):
	"""Draft save: tell the user now what ZATCA would reject (the submit itself is blocked later)."""
	if not doc.get("items") or doc.flags.get("in_import"):
		return
	from green_einvoicing_ksa.zatca.submission import check_invoice

	problems = check_invoice(doc)
	if problems:
		frappe.msgprint(
			"<br>".join(f"&bull; {frappe.utils.escape_html(p)}" for p in problems),
			title=_("ZATCA: complete this before submitting"),
			indicator="orange",
		)


def before_submit(doc, method=None):
	if _skip(doc):
		return
	info = get_company_info(doc.company)
	if not info or not info.active:
		return

	if info.green_phase == "Phase 2":
		from green_einvoicing_ksa.zatca.submission import prepare_signed_invoice

		result = prepare_signed_invoice(doc)
		doc.green_zatca_uuid = result["uuid"]
		doc.green_zatca_hash = result["hash"]
		doc.green_zatca_qr = result["qr"]
		doc.green_zatca_status = "Not Submitted"
		doc.green_zatca_error = None
		doc.flags.green_xml = result["xml"]
		return

	missing = phase1_missing(info)
	if missing:
		frappe.throw(
			_("ZATCA information is missing for company {0}:<br><b>{1}</b><br><br>"
			  "Please complete it in the <b>Green ZATCA Compliance</b> tab of the company, then submit again.").format(
				get_link_to_form("Company", doc.company), ", ".join(_(m) for m in missing)
			),
			title=_("Company Information Incomplete"),
		)

	doc.green_zatca_qr = _build_qr(doc, info)
	doc.green_zatca_status = "Phase 1"


def on_submit(doc, method=None):
	if _skip(doc):
		return
	if doc.get("green_zatca_status"):
		from green_einvoicing_ksa.utils.snapshot import take

		take(doc)  # seller / buyer details as issued, for re-printing later
	if doc.get("green_zatca_status") != "Not Submitted":
		return
	from green_einvoicing_ksa.zatca.submission import attach_xml

	attach_xml(doc)
	if frappe.db.get_value("Company", doc.company, "green_submission_mode") == "Auto":
		frappe.enqueue(
			"green_einvoicing_ksa.zatca.submission.send_many",
			names=[doc.name],
			force=False,
			doctype=doc.doctype,
			queue="short",
			enqueue_after_commit=True,
		)


def before_cancel(doc, method=None):
	if not _skip(doc) and doc.get("green_zatca_status") == "Submitted":
		frappe.throw(
			_("This invoice was already sent to ZATCA and cannot be cancelled. Issue a Credit Note (Sales Return) instead."),
			title=_("ZATCA"),
		)


# Fields that end up in the ZATCA invoice. After the invoice is issued they cannot change.
LOCKED_FIELDS = (
	"customer", "customer_name", "company", "posting_date", "posting_time", "currency", "conversion_rate",
	"is_return", "return_against", "is_debit_note", "discount_amount", "additional_discount_percentage",
	"apply_discount_on", "tax_id", "taxes_and_charges", "net_total", "total", "grand_total", "rounded_total",
	"total_taxes_and_charges", "customer_address", "company_address",
)
LOCKED_ITEM_FIELDS = ("item_code", "item_name", "uom", "qty", "rate", "amount", "net_amount", "discount_amount", "item_tax_template")
LOCKED_TAX_FIELDS = ("charge_type", "account_head", "rate", "tax_amount")


def _norm(value):
	"""None, empty and zero are the same value, so a form sending null for 0 is not a change."""
	if value in (None, "", 0):
		return ""
	return round(flt(value), 4) if isinstance(value, (int, float)) else value


def _rows(doc, table, fields):
	return [tuple(_norm(row.get(f)) for f in fields) for row in (doc.get(table) or [])]


def guard_after_submit(doc, method=None):
	"""An issued invoice keeps its customer, dates, items, prices, quantities and taxes.
	Salesperson and warehouse / store are changed from the "Change Salesperson / Store" button."""
	if _skip(doc) or not doc.get("green_zatca_status"):
		return
	old = doc.get_doc_before_save()
	if not old:
		return
	changed = [f for f in LOCKED_FIELDS if _norm(old.get(f)) != _norm(doc.get(f))]
	if _rows(old, "items", LOCKED_ITEM_FIELDS) != _rows(doc, "items", LOCKED_ITEM_FIELDS):
		changed.append("items")
	if _rows(old, "taxes", LOCKED_TAX_FIELDS) != _rows(doc, "taxes", LOCKED_TAX_FIELDS):
		changed.append("taxes")
	if changed:
		frappe.throw(
			_("This invoice was already issued, so its customer, dates, items, prices, quantities and taxes cannot be changed ({0}). "
			  "To correct them, issue a Credit Note (Sales Return) and a new invoice.").format(", ".join(changed)),
			title=_("Issued Invoice"),
		)
