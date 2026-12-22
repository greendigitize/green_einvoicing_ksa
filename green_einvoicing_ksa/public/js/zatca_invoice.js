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
					`<img src="${r.message}" style="background:#fff;border:1px solid #ddd;width:182px;height:auto">`
				);
			}
		},
	});
}

// The background send can finish after the form is already open (and live updates may not reach the browser),
// so look at the saved status a few times and reload the form when it changes.
function green_watch_status(frm) {
	if (frm.__green_watch) clearInterval(frm.__green_watch);
	if (frm.doc.docstatus !== 1 || frm.doc.green_zatca_status !== "Not Submitted") return;
	let tries = 0;
	frm.__green_watch = setInterval(() => {
		if (++tries > 20 || window.cur_frm !== frm || frm.is_dirty()) return clearInterval(frm.__green_watch);
		frappe.db.get_value(frm.doctype, frm.doc.name, "green_zatca_status").then((r) => {
			const status = r.message && r.message.green_zatca_status;
			if (status && status !== frm.doc.green_zatca_status) {
				clearInterval(frm.__green_watch);
				frm.reload_doc();
			}
		});
	}, 3000);
}

["Sales Invoice", "POS Invoice"].forEach((doctype) => {
	frappe.ui.form.on(doctype, {
		onload() {
			green_bind_realtime();
		},

		refresh(frm) {
			green_show_qr(frm);
			green_watch_status(frm);
			const status = frm.doc.green_zatca_status;
			if (frm.doc.docstatus === 1 && status) green_change_button(frm);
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
							if (!res.queued) frm.reload_doc(); // the form was showing an old status
						},
					});
				},
				__("ZATCA")
			);
		},
	});
});

// Salesperson and warehouse / store may change after the invoice is issued: ZATCA does not see them.
function green_change_button(frm) {
	frm.add_custom_button(
		__("Change Salesperson / Store"),
		() => {
			const d = new frappe.ui.Dialog({
				title: __("Change Salesperson / Store"),
				fields: [
					{ fieldname: "sales_person", label: __("Sales Person"), fieldtype: "Link", options: "Sales Person" },
					{
						fieldname: "warehouse",
						label: __("Warehouse / Store"),
						fieldtype: "Link",
						options: "Warehouse",
						get_query: () => ({ filters: { company: frm.doc.company, is_group: 0 } }),
					},
					{
						fieldtype: "HTML",
						options: `<div class="text-muted small">${__(
							"Customer, dates, items, prices, quantities and taxes stay as issued. Leave a field empty to keep it."
						)}</div>`,
					},
				],
				primary_action_label: __("Update"),
				primary_action(values) {
					if (!values.sales_person && !values.warehouse) return d.hide();
					frappe.call({
						method: "green_einvoicing_ksa.api.update_issued_invoice",
						args: { doctype: frm.doctype, name: frm.doc.name, sales_person: values.sales_person, warehouse: values.warehouse },
						freeze: true,
						callback() {
							d.hide();
							frm.reload_doc();
						},
					});
				},
			});
			d.show();
		},
		__("ZATCA")
	);
}
