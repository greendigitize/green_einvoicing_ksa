// Green E-Invoicing KSA - print guard for issued invoices.
// An issued invoice is never changed (ZATCA rule). If the company's or customer's details (VAT, CR, address ...)
// were edited after issue, the print still shows the details as issued; this tells the user why.
(function () {
	if (!(window.frappe && frappe.ui && frappe.ui.form && frappe.ui.form.Form)) return;
	const proto = frappe.ui.form.Form.prototype;
	if (proto.__green_print_guard) return;
	proto.__green_print_guard = true;
	const original = proto.print_doc;

	proto.print_doc = function () {
		const frm = this;
		const args = arguments;
		if (!["Sales Invoice", "POS Invoice"].includes(frm.doctype) || frm.doc.docstatus !== 1 || frm.is_new()) {
			return original.apply(frm, args);
		}
		frappe.call({
			method: "green_einvoicing_ksa.api.party_changes",
			args: { doctype: frm.doctype, name: frm.doc.name },
			callback(r) {
				const changes = r.message || [];
				if (!changes.length) return original.apply(frm, args);

				const esc = frappe.utils.escape_html;
				const rows = changes
					.map((c) => `<tr><td><b>${esc(__(c.label))}</b></td><td>${esc(c.old)}</td><td>${esc(c.new)}</td></tr>`)
					.join("");
				const d = new frappe.ui.Dialog({
					title: __("Details changed since this invoice was issued"),
					fields: [
						{
							fieldtype: "HTML",
							options:
								`<p>${__("This invoice will print with the details it was issued with, so it matches the invoice reported to ZATCA. To bill the new details, issue a Credit Note and a new invoice.")}</p>` +
								`<table class="table table-bordered table-sm"><thead><tr><th></th><th>${__("As issued (printed)")}</th><th>${__("Now")}</th></tr></thead><tbody>${rows}</tbody></table>`,
						},
					],
					primary_action_label: __("Print as issued"),
					primary_action: () => {
						d.hide();
						original.apply(frm, args);
					},
				});
				d.show();
			},
		});
	};
})();
