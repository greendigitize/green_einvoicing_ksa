app_name = "green_einvoicing_ksa"
app_title = "Green E-Invoicing KSA"
app_publisher = "Green Digitize"
app_description = "ZATCA Phase 1 and Phase 2 e-invoicing for KSA on ERPNext"
app_email = "greendigitize@gmail.com"
app_license = "mit"
required_apps = ["erpnext"]

# Everything is created/updated idempotently (custom fields, print formats, tax templates, workspace links),
# so running migrate again is always safe.
after_install = "green_einvoicing_ksa.install.after_install"
after_migrate = "green_einvoicing_ksa.install.after_migrate"

# Form / list scripts (loaded straight from the app folder, no `bench build` needed)
doctype_js = {
	"Company": "public/js/company.js",
	"Customer": "public/js/party.js",
	"Supplier": "public/js/party.js",
	"Sales Invoice": "public/js/zatca_invoice.js",
	"POS Invoice": "public/js/zatca_invoice.js",
}

doctype_list_js = {
	"Sales Invoice": "public/js/zatca_invoice_list.js",
	"POS Invoice": "public/js/zatca_invoice_list.js",
}

# Small look-and-feel touches (orange Green Compliance / ZATCA tabs, orange hover on workspace links)
app_include_css = "/assets/green_einvoicing_ksa/css/green.css?v=20261222"
app_include_js = [
	"/assets/green_einvoicing_ksa/js/green_home.js?v=20261222",
	"/assets/green_einvoicing_ksa/js/green_print_guard.js?v=20261222",
]

scheduler_events = {
	"cron": {
		"*/5 * * * *": ["green_einvoicing_ksa.zatca.submission.retry_pending"],
	}
}

_invoice_events = {
	"validate": "green_einvoicing_ksa.events.sales_invoice.validate",
	"before_submit": "green_einvoicing_ksa.events.sales_invoice.before_submit",
	"on_submit": "green_einvoicing_ksa.events.sales_invoice.on_submit",
	"before_update_after_submit": "green_einvoicing_ksa.events.sales_invoice.guard_after_submit",
	"before_cancel": "green_einvoicing_ksa.events.sales_invoice.before_cancel",
}

doc_events = {
	"Company": {
		"validate": "green_einvoicing_ksa.events.company.validate",
		"on_update": "green_einvoicing_ksa.events.company.on_update",
	},
	"Customer": {
		"validate": "green_einvoicing_ksa.events.party.validate",
		"on_update": "green_einvoicing_ksa.events.party.on_update",
	},
	"Supplier": {
		"validate": "green_einvoicing_ksa.events.party.validate",
		"on_update": "green_einvoicing_ksa.events.party.on_update",
	},
	"Sales Invoice": dict(_invoice_events),
	"POS Invoice": dict(_invoice_events),
}

jinja = {
	"methods": [
		"green_einvoicing_ksa.utils.print_ctx.green_print_context",
		"green_einvoicing_ksa.api.green_voucher",
		"green_einvoicing_ksa.utils.print_ctx.green_font_base",
	],
}
