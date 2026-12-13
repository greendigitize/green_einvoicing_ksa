// Green E-Invoicing KSA - Sales Invoice and POS Invoice form: QR preview and "Send to ZATCA" (background).

function green_bind_realtime() {
	if (window.__green_zatca_rt) return;
	window.__green_zatca_rt = true;
	frappe.realtime.on("green_zatca_result", (r) => {
		const ok = r.status === "Submitted";
		frappe.show_alert(
			{
				message: ok ? __("{0}: accepted by ZATCA", [r.name]) : __("{0}: {1}", [r.name, r.message || r.status]),
				indicator: ok ? "green" : r.status === "Error" ? "red" : "orange",
			},
			8
		);
		if (window.cur_frm && cur_frm.doc && cur_frm.doc.name === r.name) cur_frm.reload_doc();
		if (window.cur_list && ["Sales Invoice", "POS Invoice"].includes(cur_list.doctype)) cur_list.refresh();
	});
}

// Show the QR as a large image so it can be scanned straight from the screen.
function green_show_qr(frm) {
	const field = frm.fields_dict.green_zatca_qr_view;
	if (!field || frm.is_new() || !frm.doc.green_zatca_qr) return;
	frappe.call({
		method: "green_einvoicing_ksa.api.get_qr_image",
		args: { name: frm.doc.name, doctype: frm.doctype },
		callback(r) {
			if (r.message) {
				field.$wrapper.html(
					`<img src="${r.message}" style="background:#fff;border:1px solid #ddd">`
				);
			}
		},
	});
}

["Sales Invoice", "POS Invoice"].forEach((doctype) => {
	frappe.ui.form.on(doctype, {
		onload() {
			green_bind_realtime();
		},

		refresh(frm) {
			green_show_qr(frm);
			const status = frm.doc.green_zatca_status;
			// An invoice ZATCA already accepted can never be sent again, so the button is only for the others.
			if (frm.doc.docstatus !== 1 || !["Not Submitted", "Error"].includes(status)) return;

			frm.add_custom_button(
				__("Send to ZATCA"),
				() => {
					frappe.call({
						method: "green_einvoicing_ksa.api.send_to_zatca",
						args: { names: [frm.doc.name], doctype: frm.doctype },
						callback(r) {
							const res = r.message || {};
							frappe.show_alert({
								message: res.queued ? __("Sending to ZATCA in the background...") : __("Already sent to ZATCA"),
								indicator: res.queued ? "blue" : "green",
							});
						},
					});
				},
				__("ZATCA")
			);
		},
	});
});
