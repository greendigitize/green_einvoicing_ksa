// Green E-Invoicing KSA - Sales Invoice / POS Invoice list: bulk "Send to ZATCA" (background, never re-sends accepted invoices).
["Sales Invoice", "POS Invoice"].forEach((doctype) => {
	const settings = (frappe.listview_settings[doctype] = frappe.listview_settings[doctype] || {});
	if (settings.__green_zatca) return;
	settings.__green_zatca = true;
	const previous_onload = settings.onload;

	settings.onload = function (listview) {
		if (previous_onload) previous_onload(listview);

		if (!window.__green_zatca_rt) {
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
				if (window.cur_list && ["Sales Invoice", "POS Invoice"].includes(cur_list.doctype)) cur_list.refresh();
				if (window.cur_frm && cur_frm.doc && cur_frm.doc.name === r.name) cur_frm.reload_doc();
			});
		}

		listview.page.add_action_item(__("Send to ZATCA"), () => {
			const docs = listview.get_checked_items();
			const names = docs.filter((d) => ["Not Submitted", "Error"].includes(d.green_zatca_status)).map((d) => d.name);
			const skipped = docs.length - names.length;
			if (!names.length) {
				frappe.show_alert({ message: __("Nothing to send: select invoices with ZATCA Status Not Submitted or Error."), indicator: "orange" });
				return;
			}
			frappe.call({
				method: "green_einvoicing_ksa.api.send_to_zatca",
				args: { names, doctype: listview.doctype },
				callback(r) {
					const res = r.message || {};
					frappe.show_alert({
						message:
							__("{0} invoice(s) are being sent to ZATCA in the background.", [res.queued || 0]) +
							(skipped || res.skipped ? " " + __("{0} skipped (already sent).", [skipped + (res.skipped || 0)]) : ""),
						indicator: "blue",
					});
				},
			});
		});
	};
});
