import frappe

from green_einvoicing_ksa.setup.custom_fields import ensure_custom_fields
from green_einvoicing_ksa.setup.print_format import (
	ensure_default_print_format,
	ensure_default_voucher_format,
	ensure_print_format,
)
from green_einvoicing_ksa.setup.uom_column import ensure_uom_column
from green_einvoicing_ksa.setup.workspace import ensure_workspace_links
from green_einvoicing_ksa.utils.currency_setup import ensure_saudi_currency
from green_einvoicing_ksa.utils.tax_setup import ensure_tax_templates_for_ksa
from green_einvoicing_ksa.zatca.constants import SUBMISSION_READY


def after_install():
	_run_all()


def after_migrate():
	_run_all()


def ensure_phase():
	"""Companies that finished onboarding move to Phase 2 once submission is released."""
	phase = "Phase 2" if SUBMISSION_READY else "Phase 1"
	for name in frappe.get_all("Company", filters={"green_onboarding_status": "Onboarded"}, pluck="name"):
		frappe.db.set_value("Company", name, "green_phase", phase, update_modified=False)


def _run_all():
	"""Run every setup step on its own so one failure never blocks install/migrate."""
	steps = (
		ensure_custom_fields,
		ensure_print_format,
		ensure_default_print_format,
		ensure_default_voucher_format,
		ensure_tax_templates_for_ksa,
		ensure_saudi_currency,
		ensure_uom_column,
		ensure_workspace_links,
		ensure_phase,
	)
	for step in steps:
		try:
			step()
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Green E-Invoicing KSA setup step failed: {step.__name__}")
			print(f"[Green E-Invoicing KSA] step '{step.__name__}' failed - see Error Log")
	frappe.clear_cache()
