// Green E-Invoicing KSA - Company form
// The Green Compliance tab is a second window onto native Company / Address data.
// Phase 1 runs automatically for Saudi Arabia companies; Phase 2 starts from the dropdown.

const GREEN_PHASE1_FIELDS = [
	["green_address_street", "Street"],
	["green_address_city", "City"],
];
const GREEN_PHASE2_FIELDS = [
	["green_vat_number", "VAT Registration Number"],
	["green_crn", "Commercial Registration No. (CRN)"],
	["green_address_building", "Building Number"],
	["green_address_street", "Street"],
	["green_address_district", "District"],
	["green_address_city", "City"],
	["green_address_postal", "Postal Code"],
	["green_address_country", "Country"],
];

frappe.ui.form.on("Company", {
	refresh(frm) {
		green_load_address(frm);
		green_banner(frm);
		if (frm.is_new()) return;
		if (!(frm.perm && frm.perm[0] && frm.perm[0].write)) return;

		const group = __("Green Compliance");
		frm.add_custom_button(__("Phase 2 Onboarding"), () => green_onboarding(frm), group);
		frm.add_custom_button(__("Status"), () => green_status(frm), group);
		frm.add_custom_button(__("Reset"), () => green_reset(frm), group);
	},

	country(frm) {
		green_banner(frm);
	},

	tax_id(frm) {
		if ((frm.doc.tax_id || "") !== (frm.doc.green_vat_number || "")) {
			frm.set_value("green_vat_number", frm.doc.tax_id || "");
		}
		green_banner(frm);
	},

	green_vat_number(frm) {
		if ((frm.doc.tax_id || "") !== (frm.doc.green_vat_number || "")) {
			frm.set_value("tax_id", frm.doc.green_vat_number || "");
		}
		green_banner(frm);
	},
});

function green_is_active(frm) {
	return frm.doc.country === "Saudi Arabia" || !!frm.doc.green_zatca_enabled;
}

function green_missing(frm, extra_fields) {
	const missing = [];
	if (!(frm.doc.green_vat_number || frm.doc.tax_id)) missing.push(__("VAT Registration Number"));
	extra_fields.forEach(([field, label]) => {
		if (!frm.doc[field] && field !== "green_vat_number") missing.push(__(label));
	});
	return missing;
}

// Top of the Green Compliance tab: Arabic marquee, then a one-line status under it.
// Everything lives inside the tab, so the other (native) tabs of the Company form stay untouched.
const GREEN_ZIKR = [
	"ألا بذكر الله تطمئن القلوب",
	"سبحان الله وبحمده سبحان الله العظيم",
	"يا أيها الذين آمنوا صلوا عليه وسلموا تسليما",
	"اللهم صل على محمد وعلى آل محمد",
];

function green_tab_wrapper(frm) {
	const tab = (frm.layout.tabs || []).find((t) => t.df && t.df.fieldname === "green_compliance_tab");
	return tab && tab.wrapper ? tab.wrapper : null;
}

// Status line + marquee (debounced while typing; one element is replaced on every update, never stacked).
function green_banner(frm) {
	clearTimeout(frm.__green_banner_timer);
	frm.__green_banner_timer = setTimeout(() => green_render_banner(frm), 400);
}

function green_render_banner(frm) {
	if (!frm.layout || !frm.layout.wrapper) return;
	const tab = green_tab_wrapper(frm);
	if (!tab) return;
	tab.find(".green-top").remove();

	const top = $('<div class="green-top"></div>');
	const marquee = $('<div class="green-marquee"><div class="green-marquee-track"></div></div>');
	marquee.find(".green-marquee-track").html(
		GREEN_ZIKR.map((t) => `<span>${t}</span>`).join('<i class="green-star">&#10035;</i>')
	);
	top.append(marquee);
	const line = green_status_line(frm);
	if (line) {
		$('<div class="green-status"></div>')
			.text(line.text)
			.css({ background: line.bg, color: line.color })
			.appendTo(top);
	}
	tab.prepend(top);
	green_foot(tab);
}

function green_status_line(frm) {
	if (frm.is_new() || !green_is_active(frm)) return null;
	if (frm.doc.green_phase === "Phase 2") {
		return { text: __("ZATCA Phase 2 is active for this company."), bg: "#e8f6ec", color: "#1c6b35" };
	}
	if (frm.doc.green_onboarding_status === "Onboarded") {
		return {
			text: __("Onboarded with ZATCA. Phase 1 QR stays active until invoice submission is released in the next update."),
			bg: "#eaf1fb",
			color: "#1d4f91",
		};
	}
	const missing = green_missing(frm, GREEN_PHASE1_FIELDS);
	if (missing.length) {
		return {
			text: __("ZATCA Phase 1: information missing - {0}. Invoices cannot be submitted until completed (Green Compliance tab).", [missing.join(", ")]),
			bg: "#fdecec",
			color: "#a12020",
		};
	}
	return { text: __("ZATCA Phase 1 is ready: QR code is added to every submitted Sales Invoice."), bg: "#e8f6ec", color: "#1c6b35" };
}

// Small credit line at the very bottom of the tab (added once).
function green_foot(tab) {
	if (!tab.find(".green-foot").length) {
		$(
			'<div class="green-foot"><span>Contact: <a href="mailto:greendigitize@gmail.com">greendigitize@gmail.com</a> by <b>HAFIZ SAQIB</b></span>' +
				"<span>Made with &#128157; from Pakistan</span></div>"
		).appendTo(tab);
	}
	// an older footer / marquee added by something else would show twice: hide it, ours is the only one
	tab.find(".frappe-control, div").filter(function () {
		const el = $(this);
		return !el.closest(".green-top, .green-foot").length && !el.find(".green-top, .green-foot").length &&
			el.children().length <= 3 && /HAFIZ SAQIB/.test(el.text()) && el.text().length < 400;
	}).hide();
}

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
			green_banner(frm);
		},
	});
}

const GREEN_STATES = ["Not Started", "Taxpayer Details Complete", "Compliance CSID Issued", "Compliance Passed", "Onboarded"];

// How many onboarding steps are finished for the current status (step 1 is counted from live data).
function green_steps_done(frm, missing) {
	const idx = GREEN_STATES.indexOf(frm.doc.green_onboarding_status || "Not Started");
	if (idx >= 2) return idx; // 2 = steps 1-2, 3 = steps 1-3, 4 = all
	return missing.length ? 0 : 1;
}

function green_onboarding(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Please save the company first."));
		return;
	}
	const missing = green_missing(frm, GREEN_PHASE2_FIELDS);
	const done = green_steps_done(frm, missing);

	// Step 2: connect to ZATCA.
	if (!missing.length && done === 1) {
		green_onboarding_dialog(frm);
		return;
	}

	const mark = (ok) => (ok ? "<span style='color:#29a745'>&#10004;</span>" : "<span style='color:#d33'>&#10008;</span>");
	const later = "<span style='color:#888'>&#9675;</span>";
	const steps = [
		["1. Taxpayer details", missing.length ? frappe.utils.escape_html(missing.join(", ")) + " " + __("missing") : __("Complete")],
		["2. CSR and Compliance CSID", done >= 2 ? __("Issued. Valid until {0}", [frappe.datetime.str_to_user(frm.doc.green_cert_expiry || "")]) : ""],
		["3. Compliance check", done >= 3 ? __("Passed") : ""],
		["4. Production CSID", done >= 4 ? __("Issued") : ""],
	];
	let html = "<table style='width:100%'>";
	steps.forEach(([label, note], i) => {
		const ok = done >= i + 1;
		html += `<tr><td style='padding:6px 0'>${ok ? mark(true) : i === 0 ? mark(false) : later} <b>${__(label)}</b></td>
			<td style='color:${ok ? "inherit" : "#888"}'>${note}</td></tr>`;
	});
	html += "</table>";

	// Steps 3 and 4: compliance check + Production CSID.
	if (done === 2 || done === 3) {
		frappe.confirm(
			html +
				`<p style='margin-top:12px'>${__("ZATCA will now check sample invoices (standard and/or simplified: invoice, credit note, debit note) and then issue the Production CSID. Continue?")}</p>`,
			() => green_complete_onboarding(frm)
		);
		return;
	}

	frappe.msgprint({
		title: __("Phase 2 Onboarding"),
		message:
			html +
			(missing.length
				? `<p style='margin-top:12px'>${__("Complete step 1 in the Green Compliance tab, then check again.")}</p>`
				: `<p style='margin-top:12px'>${__("Onboarding is complete for this company.")}</p>`),
		indicator: missing.length ? "red" : "green",
	});
}

function green_complete_onboarding(frm) {
	frappe.call({
		method: "green_einvoicing_ksa.api.complete_onboarding",
		args: { company: frm.doc.name },
		freeze: true,
		freeze_message: __("Running ZATCA compliance checks... this can take up to a minute."),
		callback(r) {
			const res = r.message || {};
			const esc = frappe.utils.escape_html;
			let html = "<table style='width:100%'>";
			(res.results || []).forEach((x) => {
				const color = x.ok ? "#29a745" : "#d33";
				html += `<tr><td style='padding:4px 0;vertical-align:top'><b>${esc(x.label)}</b></td>
					<td style='color:${color};vertical-align:top'>${esc(x.status)}</td></tr>`;
				(x.errors || []).forEach((m) => (html += `<tr><td></td><td style='color:#d33;font-size:12px'>${esc(m)}</td></tr>`));
				(x.warnings || []).forEach((m) => (html += `<tr><td></td><td style='color:#b8860b;font-size:12px'>${esc(m)}</td></tr>`));
			});
			html += "</table>";
			frappe.msgprint({
				title: res.onboarded ? __("Onboarding Complete") : __("Compliance Check Failed"),
				indicator: res.onboarded ? "green" : "red",
				message:
					(res.onboarded ? `<p>${__("ZATCA issued the Production CSID. This company is onboarded.")}</p>` : `<p>${__("ZATCA rejected some documents. Details below.")}</p>`) + html,
			});
			frm.reload_doc();
		},
	});
}

function green_onboarding_dialog(frm) {
	const vat = frm.doc.green_vat_number || frm.doc.tax_id || "";
	const d = new frappe.ui.Dialog({
		title: __("Phase 2 Onboarding: CSR and Compliance CSID"),
		size: "large",
		fields: [
			{ fieldtype: "Section Break", label: __("ZATCA Connection") },
			{
				fieldtype: "Select",
				fieldname: "environment",
				label: __("Environment"),
				options: "Sandbox\nSimulation\nProduction",
				default: frm.doc.green_environment || "Sandbox",
				reqd: 1,
				description: __("Production is the live ZATCA system. Use it only when the company details are final."),
			},
			{
				fieldtype: "Data",
				fieldname: "otp",
				label: __("OTP"),
				reqd: 1,
				description: __("Sandbox: 123345. Simulation / Production: 6-digit OTP from the Fatoora portal."),
			},
			{ fieldtype: "Column Break" },
			{ fieldtype: "Data", fieldname: "branch", label: __("Branch Name"), default: "Main Branch", reqd: 1 },
			{ fieldtype: "Data", fieldname: "egs_name", label: __("EGS Unit Name"), default: "EGS1-" + vat, reqd: 1 },
			{ fieldtype: "Section Break", label: __("Business") },
			{ fieldtype: "Data", fieldname: "industry", label: __("Business Category"), default: "Supply activities", reqd: 1 },
			{ fieldtype: "Column Break" },
			{
				fieldtype: "Select",
				fieldname: "invoice_types",
				label: __("Invoice Types"),
				options: "1100\n0100\n1000",
				default: "1100",
				reqd: 1,
				description: __("1100 = Standard (B2B) and Simplified (B2C). 0100 = Simplified only. 1000 = Standard only."),
			},
		],
		primary_action_label: __("Generate CSR and Get Compliance CSID"),
		primary_action(values) {
			d.hide();
			frappe.call({
				method: "green_einvoicing_ksa.api.start_onboarding",
				args: Object.assign({ company: frm.doc.name }, values),
				freeze: true,
				freeze_message: __("Contacting ZATCA..."),
				callback(r) {
					const res = r.message || {};
					frappe.msgprint({
						title: __("Compliance CSID Issued"),
						indicator: "green",
						message:
							__("ZATCA issued the Compliance CSID. Request ID: {0}. Valid until: {1}.", [res.request_id, res.expiry]) +
							"<br><br>" +
							__("Next: compliance check and Production CSID (next update)."),
					});
					frm.reload_doc();
				},
			});
		},
	});
	d.show();
}

function green_reset(frm) {
	frappe.confirm(
		__("Reset Phase 2 onboarding for {0}? The company goes back to Phase 1 (QR only). Existing invoices are not changed.", [frm.doc.name]),
		() => {
			frappe.call({
				method: "green_einvoicing_ksa.api.reset_onboarding",
				args: { company: frm.doc.name },
				freeze: true,
				callback(r) {
					frappe.msgprint({ title: __("Reset"), message: (r.message || {}).message || "", indicator: "green" });
					frm.reload_doc();
				},
			});
		}
	);
}

function green_status(frm) {
	const row = (label, value) =>
		`<tr><td style="padding:4px 12px 4px 0"><b>${__(label)}</b></td><td>${frappe.utils.escape_html(value || "-")}</td></tr>`;
	frappe.msgprint({
		title: __("Green Compliance Status"),
		message:
			"<table>" +
			row("ZATCA Covered", green_is_active(frm) ? __("Yes") : __("No")) +
			row("Active Phase", frm.doc.green_phase) +
			row("Environment", frm.doc.green_environment) +
			row("Onboarding Status", frm.doc.green_onboarding_status) +
			row("Pending Information", frm.doc.green_missing_info) +
			"</table>",
	});
}
