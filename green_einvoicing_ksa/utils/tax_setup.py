"""KSA VAT accounts + Sales/Purchase tax templates.

Native first: a template that already exists for the company (for example the
ones ERPNext creates for Saudi Arabia) is never touched or duplicated.
"""
import frappe

# title, account name, rate, ZATCA category
TEMPLATES = (
	("KSA VAT 15%", "VAT 15%", 15, "S"),
	("KSA VAT Zero", "VAT Zero", 0, "Z"),
	("KSA VAT Exempted", "VAT Exempted", 0, "E"),
	("KSA VAT Out of Scope", "VAT Out of Scope", 0, "O"),
)


def ensure_tax_templates_for_ksa():
	for company in frappe.get_all("Company", filters={"country": "Saudi Arabia"}, pluck="name"):
		try:
			create_for_company(company)
		except Exception:
			frappe.log_error(title=f"Green E-Invoicing KSA: tax templates failed for {company}")


def create_for_company(company):
	result = {"created": [], "skipped": [], "message": ""}

	parent = frappe.db.get_value(
		"Account", {"company": company, "account_name": "Duties and Taxes", "is_group": 1}, "name"
	) or frappe.db.get_value("Account", {"company": company, "is_group": 1, "account_type": "Tax"}, "name")
	if not parent:
		result["message"] = "No 'Duties and Taxes' account group found. Set up the Chart of Accounts first."
		return result

	for index, (title, account_name, rate, category) in enumerate(TEMPLATES):
		account = _ensure_account(company, parent, account_name, rate, category)
		for doctype in ("Sales Taxes and Charges Template", "Purchase Taxes and Charges Template"):
			if frappe.db.exists(doctype, {"company": company, "title": title}):
				result["skipped"].append(f"{doctype}: {title}")
				continue
			_create_template(doctype, company, title, account, account_name, rate, make_default=(index == 0))
			result["created"].append(f"{doctype}: {title}")

	result["message"] = "Created {0}, already present {1}".format(len(result["created"]), len(result["skipped"]))
	return result


def _ensure_account(company, parent, account_name, rate, category):
	name = frappe.db.get_value("Account", {"company": company, "account_name": account_name})
	if name:
		return name
	doc = frappe.get_doc(
		{
			"doctype": "Account",
			"account_name": account_name,
			"company": company,
			"parent_account": parent,
			"account_type": "Tax",
			"tax_rate": rate,
			"is_group": 0,
			"green_zatca_tax_category": category,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _create_template(doctype, company, title, account, description, rate, make_default):
	row = {
		"charge_type": "On Net Total",
		"account_head": account,
		"description": description,
		"rate": rate,
	}
	if doctype.startswith("Purchase"):
		row.update({"category": "Total", "add_deduct_tax": "Add"})

	has_default = frappe.db.exists(doctype, {"company": company, "is_default": 1})
	frappe.get_doc(
		{
			"doctype": doctype,
			"title": title,
			"company": company,
			"is_default": 1 if (make_default and not has_default) else 0,
			"taxes": [row],
		}
	).insert(ignore_permissions=True)
