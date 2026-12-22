// Green E-Invoicing KSA - Customer and Supplier forms
// The Green ZATCA Compliance tab is a second window onto native Tax ID / Address data.

["Customer", "Supplier"].forEach((doctype) => {
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			green_load_address(frm);
		},

		tax_id(frm) {
			if ((frm.doc.tax_id || "") !== (frm.doc.green_vat_number || "")) {
				frm.set_value("green_vat_number", frm.doc.tax_id || "");
			}
		},

		green_vat_number(frm) {
			if ((frm.doc.tax_id || "") !== (frm.doc.green_vat_number || "")) {
				frm.set_value("tax_id", frm.doc.green_vat_number || "");
			}
		},
	});
});

// Show the current native Address values without marking the form as changed.
function green_load_address(frm) {
	if (frm.is_new() || frm.is_dirty()) return;
	frappe.call({
		method: "green_einvoicing_ksa.api.get_address_values",
		args: { doctype: frm.doctype, name: frm.doc.name },
		callback(r) {
			if (frm.is_dirty()) return;
			const values = r.message || {};
			Object.keys(values).forEach((key) => {
				if ((frm.doc[key] || "") !== values[key]) {
					frm.doc[key] = values[key];
					frm.refresh_field(key);
				}
			});
		},
	});
}
