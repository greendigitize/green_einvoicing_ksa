import frappe
from frappe.utils import cint

# Item tables where the UOM column is shown in the grid for everybody (a Property Setter, so it stays
# after a hard refresh, a new browser or another user, unlike a column picked in "Edit Grid").
DOCTYPES = ("Sales Invoice Item", "Purchase Invoice Item", "POS Invoice Item")
FLAG = "green_ksa_uom_column_v1"
GRID_WIDTH = 10  # Frappe grids fit 10 width units in one row


def ensure_uom_column():
	"""Show UOM in the items table of sales and purchase invoices (once; later changes by the user are kept)."""
	if frappe.db.get_default(FLAG):
		return
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	for doctype in DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			continue
		meta = frappe.get_meta(doctype)
		uom = meta.get_field("uom")
		if not uom or cint(uom.in_list_view):
			continue
		make_property_setter(doctype, "uom", "in_list_view", 1, "Check")
		make_property_setter(doctype, "uom", "columns", 1, "Int")
		frappe.clear_cache(doctype=doctype)

		# keep the native columns (Qty, Rate, Amount ...) visible: if the row is now too wide, make Item Code
		# narrower by the missing amount (never below 2)
		meta = frappe.get_meta(doctype)
		listed = [df for df in meta.fields if cint(df.in_list_view) and not cint(df.hidden)]
		total = sum(cint(df.columns) or 2 for df in listed)
		over = total - GRID_WIDTH
		code = meta.get_field("item_code")
		if over > 0 and code and cint(code.in_list_view):
			width = max(2, (cint(code.columns) or 2) - over)
			make_property_setter(doctype, "item_code", "columns", width, "Int")
		frappe.clear_cache(doctype=doctype)
	frappe.db.set_default(FLAG, "1")
