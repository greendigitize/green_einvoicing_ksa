"""Saudi Riyal defaults for sites that have a company in Saudi Arabia.

* Currency SAR is enabled and its symbol becomes the new Saudi Riyal sign (U+20C1), but only when the symbol
  is still one of the usual old ones (ر.س, SR, SAR) - a symbol the admin typed is never overwritten.
* Global Defaults > Default Currency becomes SAR once (the first time a Saudi company exists). After that
  the admin can change it freely; it is not forced back.
"""
import frappe

SAUDI_RIYAL_SIGN = "⃁"
OLD_SYMBOLS = {"", "ر.س", "رس", "ر.س.", "SR", "SAR", "﷼"}
DONE_KEY = "green_ksa_currency_done"


def ensure_saudi_currency():
	if not frappe.db.exists("Company", {"country": "Saudi Arabia"}):
		return
	if not frappe.db.exists("Currency", "SAR"):
		return

	currency = frappe.db.get_value("Currency", "SAR", ["symbol", "enabled"], as_dict=True)
	values = {}
	if not currency.enabled:
		values["enabled"] = 1
	if (currency.symbol or "").strip() in OLD_SYMBOLS:
		values["symbol"] = SAUDI_RIYAL_SIGN
	if values:
		frappe.db.set_value("Currency", "SAR", values)

	if not frappe.db.get_default(DONE_KEY):
		if frappe.db.get_single_value("Global Defaults", "default_currency") != "SAR":
			doc = frappe.get_doc("Global Defaults")
			doc.default_currency = "SAR"
			doc.save(ignore_permissions=True)
		frappe.db.set_default(DONE_KEY, "1")
