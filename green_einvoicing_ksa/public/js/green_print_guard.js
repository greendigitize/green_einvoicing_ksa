// Green E-Invoicing KSA - print guard for issued invoices.
// If the company's or customer's details (VAT, CR, address ...) changed after the invoice was issued,
// ask before printing: print the details as issued, or print with the current ones.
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
				const print_with = (mode) => {
					frappe.call({
						method: "green_einvoicing_ksa.api.set_print_details",
						args: { doctype: frm.doctype, name: frm.doc.name, mode },
						freeze: true,
						callback() {
							d.hide();
							original.apply(frm, args);
						},
					});
				};
				const d = new frappe.ui.Dialog({
					title: __("Details changed since this invoice was issued"),
					fields: [
						{
							fieldtype: "HTML",
							options:
								`<p>${__("Some company or customer details are different now. Which details should be printed?")}</p>` +
								`<table class="table table-bordered table-sm"><thead><tr><th></th><th>${__("As issued")}</th><th>${__("Now")}</th></tr></thead><tbody>${rows}</tbody></table>`,
						},
					],
					primary_action_label: __("Print as issued"),
					primary_action: () => print_with("As Issued"),
					secondary_action_label: __("Print with current details"),
					secondary_action: () => print_with("Current"),
				});
				d.show();
			},
		});
	};
})();
