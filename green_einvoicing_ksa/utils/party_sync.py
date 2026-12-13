"""One source of truth: the native Address / Tax ID records.

The `green_*` fields on Company, Customer and Supplier are just a second window
onto the same data. Nothing is copied to a private table:

* Tax ID  <->  green_vat_number   (kept equal on save, either one can be edited)
* Address <->  green_address_*    (written to the party's native Address record)
"""
import frappe
from frappe import _
from frappe.utils import cstr

# form field on Company/Customer/Supplier -> field on Address
ADDRESS_MAP = {
	"green_address_building": "green_building_number",
	"green_address_street": "address_line1",
	"green_address_street2": "address_line2",
	"green_address_district": "green_district",
	"green_address_city": "city",
	"green_address_postal": "pincode",
	"green_address_country": "country",
}

REQUIRED = {
	"green_address_street": "Street",
	"green_address_city": "City",
	"green_address_country": "Country",
}


def _val(doc, fieldname):
	return cstr(doc.get(fieldname) if doc else "").strip()


def sync_tax_id(doc):
	"""Keep native `tax_id` and `green_vat_number` equal, whichever one was edited."""
	before = doc.get_doc_before_save()
	green, tax = _val(doc, "green_vat_number"), _val(doc, "tax_id")
	green_changed = green != _val(before, "green_vat_number")
	tax_changed = tax != _val(before, "tax_id")

	if green_changed and not tax_changed:
		doc.tax_id = green
	elif tax_changed and not green_changed:
		doc.green_vat_number = tax
	elif green and not tax:
		doc.tax_id = green
	elif tax and not green:
		doc.green_vat_number = tax
	elif green != tax:
		doc.tax_id = green


def find_address(link_doctype, link_name):
	parents = frappe.db.sql_list(
		"""select parent from `tabDynamic Link`
		where parenttype = 'Address' and link_doctype = %s and link_name = %s""",
		(link_doctype, link_name),
	)
	if not parents:
		return None
	rows = frappe.get_all(
		"Address",
		filters={"name": ("in", parents), "disabled": 0},
		fields=["name", "is_primary_address", "is_your_company_address", *ADDRESS_MAP.values()],
		order_by="is_primary_address desc, is_your_company_address desc, modified desc",
		limit_page_length=1,
	)
	return rows[0] if rows else None


def address_values(link_doctype, link_name):
	row = find_address(link_doctype, link_name)
	if not row:
		return {}
	return {form_field: cstr(row.get(addr_field)) for form_field, addr_field in ADDRESS_MAP.items()}


def apply_address(doc, link_doctype):
	"""Write edited green_address_* values to the party's native Address (create if missing)."""
	before = doc.get_doc_before_save()
	if not any(_val(doc, f) != _val(before, f) for f in ADDRESS_MAP):
		return

	new = {f: _val(doc, f) for f in ADDRESS_MAP}
	existing = find_address(link_doctype, doc.name)

	if existing:
		current = {f: cstr(existing.get(a)).strip() for f, a in ADDRESS_MAP.items()}
		if current == new:
			return
		address = frappe.get_doc("Address", existing.name)
		for form_field, addr_field in ADDRESS_MAP.items():
			address.set(addr_field, new[form_field])
		address.save(ignore_permissions=True)
		return

	if not any(new.values()):
		return

	missing = [label for f, label in REQUIRED.items() if not new[f]]
	if missing:
		frappe.throw(
			_("To save the address, please fill: {0}").format(", ".join(_(m) for m in missing))
		)

	address = frappe.new_doc("Address")
	address.address_title = doc.name
	address.address_type = "Office" if link_doctype == "Company" else "Billing"
	if link_doctype == "Company":
		address.is_your_company_address = 1
	else:
		address.is_primary_address = 1
	for form_field, addr_field in ADDRESS_MAP.items():
		address.set(addr_field, new[form_field])
	address.append("links", {"link_doctype": link_doctype, "link_name": doc.name})
	address.insert(ignore_permissions=True)

	primary_field = f"{link_doctype.lower()}_primary_address"
	if link_doctype != "Company" and frappe.get_meta(link_doctype).has_field(primary_field):
		if not doc.get(primary_field):
			doc.db_set(primary_field, address.name, update_modified=False)
