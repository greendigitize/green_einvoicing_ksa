import frappe

PRINT_FORMAT_NAME = "Green ZATCA Invoice"
POS_PRINT_FORMAT_NAME = "Green ZATCA POS Invoice"
RECEIPT_FORMAT_NAME = "Green ZATCA Receipt"
POS_RECEIPT_FORMAT_NAME = "Green ZATCA POS Receipt"
VOUCHER_FORMAT_NAME = "Green Journal Voucher"
RETIRED = ("Green ZATCA Invoice Compact",)


FORMATS = (
	# (print format, doctype, template file, margins in mm: top, bottom, left, right)
	(PRINT_FORMAT_NAME, "Sales Invoice", "green_zatca_invoice.html"),
	(POS_PRINT_FORMAT_NAME, "POS Invoice", "green_zatca_invoice.html"),
	(RECEIPT_FORMAT_NAME, "Sales Invoice", "green_zatca_receipt.html"),
	(POS_RECEIPT_FORMAT_NAME, "POS Invoice", "green_zatca_receipt.html"),
	(VOUCHER_FORMAT_NAME, "Journal Entry", "green_journal_voucher.html"),
)


def ensure_print_format():
	for name, doctype, filename in FORMATS:
		if not frappe.db.exists("DocType", doctype):
			continue
		path = frappe.get_app_path("green_einvoicing_ksa", "templates", "print_formats", filename)
		with open(path, encoding="utf-8") as f:
			html = f.read()
		if frappe.db.exists("Print Format", name):
			# keep the template current after app updates; never re-enable if the admin disabled it
			frappe.db.set_value("Print Format", name, {"html": html, "print_format_type": "Jinja", "custom_format": 1})
		else:
			frappe.get_doc(
				{
					"doctype": "Print Format",
					"name": name,
					"doc_type": doctype,
					"module": "Green E-Invoicing KSA",
					"standard": "No",
					"custom_format": 1,
					"print_format_type": "Jinja",
					"html": html,
				}
			).insert(ignore_permissions=True)
		if filename.endswith("invoice.html"):
			_small_margins(name)


def ensure_default_print_format():
	"""Sales Invoice: Green ZATCA Invoice (A4). POS Invoice: Green ZATCA POS Receipt (80 mm thermal).
	Applied once, and only where the default is empty or one of ours, so the admin can still change it in Customize Form."""
	if frappe.db.get_default("green_ksa_default_print_v2"):
		return
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	ours = {name for name, _d, _f in FORMATS}
	for doctype, name in (("Sales Invoice", PRINT_FORMAT_NAME), ("POS Invoice", POS_RECEIPT_FORMAT_NAME)):
		if not (frappe.db.exists("DocType", doctype) and frappe.db.exists("Print Format", name)):
			continue
		current = frappe.get_meta(doctype).default_print_format
		if not current or current in ours:
			make_property_setter(doctype, None, "default_print_format", name, "Data", for_doctype=True)
	_pos_profiles_use_receipt()
	frappe.db.set_default("green_ksa_default_print_v2", "1")


def _pos_profiles_use_receipt():
	"""The POS screen prints with the POS Profile's print format, so Saudi companies' empty profiles get the receipt too."""
	if not (frappe.db.exists("DocType", "POS Profile") and frappe.get_meta("POS Profile").has_field("print_format")):
		return
	for row in frappe.get_all("POS Profile", fields=["name", "company", "print_format"]):
		if row.print_format:
			continue
		if frappe.db.get_value("Company", row.company, "country") == "Saudi Arabia":
			frappe.db.set_value("POS Profile", row.name, "print_format", POS_RECEIPT_FORMAT_NAME, update_modified=False)


def _small_margins(name):
	"""Use small page margins where this ERPNext version stores them on the Print Format."""
	meta = frappe.get_meta("Print Format")
	sizes = {"top": 4, "bottom": 4, "left": 3, "right": 3}
	values = {f"margin_{side}": mm for side, mm in sizes.items() if meta.has_field(f"margin_{side}")}
	if values:
		frappe.db.set_value("Print Format", name, values)


def ensure_default_voucher_format():
	"""Journal Entry prints with the simple Green Journal Voucher layout (once, only if no default is set)."""
	if frappe.db.get_default("green_ksa_default_print_jv_v1"):
		return
	if frappe.db.exists("DocType", "Journal Entry") and frappe.db.exists("Print Format", VOUCHER_FORMAT_NAME):
		from frappe.custom.doctype.property_setter.property_setter import make_property_setter

		if not frappe.get_meta("Journal Entry").default_print_format:
			make_property_setter("Journal Entry", None, "default_print_format", VOUCHER_FORMAT_NAME, "Data", for_doctype=True)
	frappe.db.set_default("green_ksa_default_print_jv_v1", "1")
