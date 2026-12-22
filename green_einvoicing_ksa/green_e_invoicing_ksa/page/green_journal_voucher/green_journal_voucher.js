// Green Journal Voucher - search and view any voucher in the simple Account | Description | Debit | Credit form,
// with Print, PDF and Excel export. Vouchers are native Journal Entries, whichever way they were created
// (native form, import, or the "New Voucher" button here), so the General Ledger and reports stay native.

const GREEN_JV_CSS = `
	.gjv { max-width: 1100px; margin: 0 auto; }
	.gjv-filters, .gjv-head { display: flex; gap: 12px; flex-wrap: wrap; align-items: flex-end; }
	.gjv-filters > div { flex: 1 1 170px; min-width: 150px; }
	.gjv-head > div { flex: 1 1 220px; }
	.gjv-filters .form-group, .gjv-head .form-group { margin-bottom: 8px; }
	/* same look as the native list header (Sales Invoice list): soft grey bar, muted heading text */
	.gjv table { width: 100%; border-collapse: separate; border-spacing: 0; }
	.gjv thead th { background: var(--bg-light-gray, #f3f3f3); color: var(--text-muted, #525252); font-weight: 500;
		font-size: var(--text-sm, 12px); padding: 10px 12px; border: 0; text-align: left; }
	.gjv thead th:first-child { border-radius: var(--border-radius, 8px) 0 0 var(--border-radius, 8px); }
	.gjv thead th:last-child { border-radius: 0 var(--border-radius, 8px) var(--border-radius, 8px) 0; }
	.gjv tbody td, .gjv tfoot td { padding: 8px 12px; border: 0; border-bottom: 1px solid var(--border-color, #ededed);
		vertical-align: middle; color: var(--text-color, #171717); }
	.gjv td .form-group { margin: 0; }
	.gjv .amt { text-align: right !important; white-space: nowrap; }
	.gjv tr.pick { cursor: pointer; }
	.gjv tr.pick:hover td { background: var(--bg-light-gray, #f3f3f3); }
	.gjv tr.tot td, .gjv tfoot tr.tot td { background: var(--bg-light-gray, #f3f3f3); font-weight: 600; border-bottom: 0; }
	.gjv tr.tot td:first-child { border-radius: var(--border-radius, 8px) 0 0 var(--border-radius, 8px); }
	.gjv tr.tot td:last-child { border-radius: 0 var(--border-radius, 8px) var(--border-radius, 8px) 0; }
	.gjv .diff-bad { color: var(--red-600, #c0392b); }
	.gjv .diff-ok { color: var(--green-600, #1c6b35); }
	.gjv .x { cursor: pointer; color: var(--text-muted, #888); text-align: center; width: 28px; }
	.gjv .x:hover { color: var(--red-600, #c0392b); }
	.gjv .party { margin-top: 4px; }
	.gjv .bar { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0 12px; align-items: center; }
	.gjv .actions { margin-top: 12px; display: flex; gap: 8px; }
	.gjv .paper { background: var(--card-bg, #fff); border: 1px solid var(--border-color, #ededed);
		border-radius: var(--border-radius-lg, 12px); padding: 20px 24px; }
	.gjv .paper h3 { font-weight: 600; font-size: var(--text-xl, 18px); margin: 0 0 12px; }
	.gjv .meta { margin-bottom: 12px; line-height: 1.6; }
	.gjv .sub { color: var(--text-muted, #666); font-size: 12px; }
	.gjv .ar { unicode-bidi: plaintext; }
	.gjv .acc { width: 34%; }
	.gjv .more { margin: 10px 0; }
	.gjv .muted { color: var(--text-muted, #888); padding: 16px; text-align: center; }
`;

frappe.pages["green-journal-voucher"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Green Journal Voucher"),
		single_column: true,
	});
	$(`<style>${GREEN_JV_CSS}</style>`).appendTo(wrapper);
	wrapper.green_jv = new GreenJournalVoucher(page);
};

frappe.pages["green-journal-voucher"].on_page_show = function (wrapper) {
	const route = frappe.get_route();
	if (wrapper.green_jv) wrapper.green_jv.route(route[1] ? decodeURIComponent(route[1]) : null);
};

function green_post(url, args) {
	const form = $(`<form method="POST" action="${url}" target="_blank" style="display:none"></form>`);
	Object.entries(Object.assign({ csrf_token: frappe.csrf_token }, args)).forEach(([k, v]) =>
		$("<input type='hidden'>").attr("name", k).val(v == null ? "" : v).appendTo(form)
	);
	form.appendTo("body").submit().remove();
}

class GreenJournalVoucher {
	constructor(page) {
		this.page = page;
		this.names = [];
		this.start = 0;
		this.build();
	}

	build() {
		const $main = $(this.page.main).empty();
		$main.html(`
			<div class="gjv">
				<div class="gjv-list">
					<div class="gjv-filters"></div>
					<div class="bar gjv-actions"></div>
					<table><thead><tr>
						<th>${__("Voucher")}</th><th>${__("Date")}</th><th>${__("Description")}</th>
						<th class="amt">${__("Debit")}</th><th class="amt">${__("Credit")}</th><th>${__("Status")}</th>
					</tr></thead><tbody class="gjv-results"></tbody></table>
					<div class="more"></div>
				</div>
				<div class="gjv-view" style="display:none"></div>
				<div class="gjv-new" style="display:none"></div>
			</div>
		`);
		this.$list = $main.find(".gjv-list");
		this.$view = $main.find(".gjv-view");
		this.$new = $main.find(".gjv-new");

		const mk = (df) => {
			const $c = $("<div></div>").appendTo(this.$list.find(".gjv-filters"));
			return frappe.ui.form.make_control({ df, parent: $c, render_input: true });
		};
		const go = () => this.search(true);
		this.f = {
			company: mk({ fieldtype: "Link", options: "Company", label: __("Company"), fieldname: "company", change: go }),
			from_date: mk({ fieldtype: "Date", label: __("From Date"), fieldname: "from_date", change: go }),
			to_date: mk({ fieldtype: "Date", label: __("To Date"), fieldname: "to_date", change: go }),
			text: mk({ fieldtype: "Data", label: __("Search (voucher no, description, amount)"), fieldname: "text" }),
			account: mk({ fieldtype: "Link", options: "Account", label: __("Account"), fieldname: "account", change: go }),
			party: mk({ fieldtype: "Data", label: __("Customer / Supplier ID"), fieldname: "party" }),
			status: mk({
				fieldtype: "Select",
				label: __("Status"),
				fieldname: "status",
				options: "Submitted + Draft\nSubmitted\nDraft\nCancelled\nAll",
				default: "Submitted + Draft",
				change: go,
			}),
		};
		this.f.status.set_value("Submitted + Draft");
		this.f.company.set_value(frappe.defaults.get_user_default("Company") || "");
		[this.f.text, this.f.party].forEach((c) => c.$input && c.$input.on("keydown", (e) => e.key === "Enter" && go()));

		const $a = this.$list.find(".gjv-actions");
		$(`<button class="btn btn-primary btn-sm">${__("Search")}</button>`).appendTo($a).on("click", go);
		$(`<button class="btn btn-default btn-sm">${__("Export Excel")}</button>`).appendTo($a).on("click", () => this.export_list());
		$(`<button class="btn btn-default btn-sm">${__("New Voucher")}</button>`).appendTo($a).on("click", () => this.show_new());
		this.search(true);
	}

	filters() {
		const map = { "Submitted + Draft": "active", Submitted: "submitted", Draft: "draft", Cancelled: "cancelled", All: "all" };
		const f = {};
		Object.keys(this.f).forEach((k) => (f[k] = this.f[k].get_value() || ""));
		f.status = map[f.status] || "active";
		return f;
	}

	route(name) {
		if (name) return this.open(name);
		this.$view.hide();
		this.$new.hide();
		this.$list.show();
	}

	search(reset) {
		if (reset) {
			this.start = 0;
			this.names = [];
			this.$list.find(".gjv-results").empty();
		}
		frappe.call({
			method: "green_einvoicing_ksa.api.search_vouchers",
			args: { filters: this.filters(), start: this.start, page_length: 50 },
			callback: (r) => {
				const res = r.message || { rows: [], more: false };
				const $tb = this.$list.find(".gjv-results");
				const status = { 0: __("Draft"), 1: __("Submitted"), 2: __("Cancelled") };
				res.rows.forEach((v) => {
					this.names.push(v.name);
					$(`<tr class="pick">
						<td><a>${frappe.utils.escape_html(v.name)}</a></td>
						<td>${frappe.datetime.str_to_user(v.posting_date)}</td>
						<td class="ar">${frappe.utils.escape_html(v.user_remark || "")}</td>
						<td class="amt">${format_number(v.total_debit, null, 2)}</td>
						<td class="amt">${format_number(v.total_credit, null, 2)}</td>
						<td>${status[v.docstatus] || ""}</td></tr>`)
						.appendTo($tb)
						.on("click", () => frappe.set_route("green-journal-voucher", v.name));
				});
				this.start += res.rows.length;
				if (!this.names.length) $tb.html(`<tr><td colspan="6" class="muted">${__("No vouchers found")}</td></tr>`);
				const $more = this.$list.find(".more").empty();
				if (res.more) $(`<button class="btn btn-default btn-sm">${__("Load more")}</button>`).appendTo($more).on("click", () => this.search(false));
			},
		});
	}

	export_list() {
		green_post("/api/method/green_einvoicing_ksa.api.export_vouchers", { filters: JSON.stringify(this.filters()) });
	}

	show_new() {
		this.$list.hide();
		this.$view.hide();
		this.$new.show();
		const $back = $(`<div class="bar"><button class="btn btn-default btn-sm">&larr; ${__("Back")}</button></div>`);
		this.$new.empty().append($back);
		$back.find("button").on("click", () => this.route(null));
		const $body = $("<div></div>").appendTo(this.$new);
		new GreenVoucherEntry($body, (res) => {
			this.$new.hide();
			frappe.set_route("green-journal-voucher", res.name);
			this.search(true);
		});
	}

	open(name) {
		frappe.call({
			method: "green_einvoicing_ksa.api.get_voucher",
			args: { name },
			callback: (r) => r.message && this.render(r.message),
		});
	}

	render(v) {
		const esc = frappe.utils.escape_html;
		const sym = v.currency === "SAR" ? "\u20C1" : esc(v.currency || "");
		const status = { 0: __("Draft"), 1: __("Submitted"), 2: __("Cancelled") }[v.docstatus];
		const i = this.names.indexOf(v.name);
		const rows = v.rows
			.map(
				(r) => `<tr>
				<td class="acc">${r.account_number ? esc(r.account_number) + " &nbsp;" : ""}<span class="ar">${esc(r.account_name)}</span>
					${r.party ? `<div class="sub ar">${esc(r.party_name || r.party)}</div>` : ""}</td>
				<td class="ar">${esc(r.description || v.user_remark || "")}</td>
				<td class="amt">${r.debit ? format_number(r.debit, null, 2) : ""}</td>
				<td class="amt">${r.credit ? format_number(r.credit, null, 2) : ""}</td></tr>`
			)
			.join("");
		const q = (f) => `/printview?doctype=Journal%20Entry&name=${encodeURIComponent(v.name)}&format=Green%20Journal%20Voucher&no_letterhead=1${f}`;
		this.$view.html(`
			<div class="bar">
				<button class="btn btn-default btn-sm b-back">&larr; ${__("Back")}</button>
				<button class="btn btn-default btn-sm b-prev" ${i > 0 ? "" : "disabled"}>${__("Previous")}</button>
				<button class="btn btn-default btn-sm b-next" ${i >= 0 && i < this.names.length - 1 ? "" : "disabled"}>${__("Next")}</button>
				<span style="flex:1"></span>
				<a class="btn btn-primary btn-sm" target="_blank" href="${q("&trigger_print=1")}">${__("Print")}</a>
				<a class="btn btn-default btn-sm" target="_blank" href="/api/method/frappe.utils.print_format.download_pdf?doctype=Journal%20Entry&name=${encodeURIComponent(v.name)}&format=Green%20Journal%20Voucher&no_letterhead=1">${__("PDF")}</a>
				<button class="btn btn-default btn-sm b-xls">${__("Export Excel")}</button>
				<button class="btn btn-default btn-sm b-open">${__("Open in ERPNext")}</button>
			</div>
			<div class="paper">
				<h3>${__("Journal Voucher")} #${esc(v.name)} <span class="indicator-pill ${v.docstatus === 1 ? "green" : v.docstatus === 2 ? "red" : "orange"}" style="font-size:12px;vertical-align:middle">${status}</span></h3>
				<div class="meta">
					<div>${__("Date")}: ${frappe.datetime.str_to_user(v.posting_date)}</div>
					${v.user_remark ? `<div>${__("Description")}: <span class="ar">${esc(v.user_remark)}</span></div>` : ""}
					${v.cheque_no ? `<div>${__("Reference")}: ${esc(v.cheque_no)}</div>` : ""}
				</div>
				<table><thead><tr><th>${__("Account")}</th><th>${__("Description")}</th><th class="amt" style="width:130px">${__("Debit")}</th><th class="amt" style="width:130px">${__("Credit")}</th></tr></thead>
				<tbody>${rows}
				<tr class="tot"><td colspan="2">${__("Total")}</td><td class="amt">${sym} ${format_number(v.total_debit, null, 2)}</td><td class="amt">${sym} ${format_number(v.total_credit, null, 2)}</td></tr>
				</tbody></table>
			</div>`);
		this.$view.find(".b-back").on("click", () => frappe.set_route("green-journal-voucher"));
		this.$view.find(".b-prev").on("click", () => frappe.set_route("green-journal-voucher", this.names[i - 1]));
		this.$view.find(".b-next").on("click", () => frappe.set_route("green-journal-voucher", this.names[i + 1]));
		this.$view.find(".b-open").on("click", () => frappe.set_route("Form", "Journal Entry", v.name));
		this.$view.find(".b-xls").on("click", () => green_post("/api/method/green_einvoicing_ksa.api.export_vouchers", { name: v.name }));
		this.$list.hide();
		this.$new.hide();
		this.$view.show();
	}
}

class GreenVoucherEntry {
	constructor(parent, on_done) {
		this.parent = parent;
		this.on_done = on_done;
		this.rows = [];
		this.build();
	}

	build() {
		const $main = $(this.parent).empty();
		$main.html(`
			<div class="gjv">
				<div class="last" style="display:none"></div>
				<div class="gjv-head">
					<div class="f-company"></div>
					<div class="f-date"></div>
				</div>
				<div class="f-desc"></div>
				<table>
					<thead><tr>
						<th style="width:34%">${__("Account")}</th>
						<th>${__("Description")}</th>
						<th class="amt" style="width:130px">${__("Debit")}</th>
						<th class="amt" style="width:130px">${__("Credit")}</th>
						<th style="width:28px"></th>
					</tr></thead>
					<tbody class="gjv-rows"></tbody>
					<tfoot><tr class="tot">
						<td colspan="2"><a class="add-row">+ ${__("Add Row")}</a> <span class="diff" style="float:right"></span></td>
						<td class="amt t-debit">0.00</td><td class="amt t-credit">0.00</td><td></td>
					</tr></tfoot>
				</table>
				<div class="actions"></div>
			</div>
		`);
		this.$root = $main.find(".gjv");

		const mk = (sel, df) =>
			frappe.ui.form.make_control({ df, parent: this.$root.find(sel), render_input: true });
		this.company = mk(".f-company", { fieldtype: "Link", options: "Company", label: __("Company"), fieldname: "company", reqd: 1 });
		this.date = mk(".f-date", { fieldtype: "Date", label: __("Date"), fieldname: "posting_date", reqd: 1 });
		this.desc = mk(".f-desc", { fieldtype: "Small Text", label: __("Description"), fieldname: "description" });
		this.company.set_value(frappe.defaults.get_user_default("Company") || "");
		this.date.set_value(frappe.datetime.get_today());

		this.$rows = this.$root.find(".gjv-rows");
		this.$root.find(".add-row").on("click", () => this.add_row(true));
		this.add_row();
		this.add_row();

		const $a = this.$root.find(".actions");
		$(`<button class="btn btn-primary btn-sm">${__("Submit")}</button>`).appendTo($a).on("click", () => this.save(1));
		$(`<button class="btn btn-default btn-sm">${__("Save as Draft")}</button>`).appendTo($a).on("click", () => this.save(0));

	}

	add_row(balance) {
		const row = {};
		const $tr = $(`<tr>
			<td><div class="c-acc"></div><div class="party c-party" style="display:none"></div></td>
			<td><input type="text" class="form-control input-sm c-desc"></td>
			<td><input type="number" step="0.01" min="0" class="form-control input-sm amt c-debit"></td>
			<td><input type="number" step="0.01" min="0" class="form-control input-sm amt c-credit"></td>
			<td class="x" title="${__("Remove")}">&times;</td>
		</tr>`).appendTo(this.$rows);
		row.$tr = $tr;

		row.account = frappe.ui.form.make_control({
			df: {
				fieldtype: "Link",
				options: "Account",
				fieldname: "account",
				placeholder: __("Account"),
				get_query: () => ({ filters: { company: this.company.get_value(), is_group: 0 } }),
				change: () => this.account_changed(row),
			},
			parent: $tr.find(".c-acc"),
			render_input: true,
			only_input: true,
		});
		row.party = null;

		if (balance) {
			const diff = this.totals().debit - this.totals().credit;
			if (diff > 0.004) $tr.find(".c-credit").val(diff.toFixed(2));
			else if (diff < -0.004) $tr.find(".c-debit").val((-diff).toFixed(2));
		}
		$tr.find(".c-debit").on("input", () => {
			if (flt($tr.find(".c-debit").val())) $tr.find(".c-credit").val("");
			this.refresh_totals();
		});
		$tr.find(".c-credit").on("input", () => {
			if (flt($tr.find(".c-credit").val())) $tr.find(".c-debit").val("");
			this.refresh_totals();
		});
		$tr.find(".x").on("click", () => {
			if (this.rows.length <= 2) return;
			this.rows = this.rows.filter((r) => r !== row);
			$tr.remove();
			this.refresh_totals();
		});
		this.rows.push(row);
		this.refresh_totals();
	}

	account_changed(row) {
		const account = row.account.get_value();
		const $box = row.$tr.find(".c-party");
		if (!account) {
			$box.hide();
			row.party_type = null;
			return;
		}
		frappe.db.get_value("Account", account, "account_type").then((r) => {
			const type = r && r.message && r.message.account_type;
			const party_type = type === "Receivable" ? "Customer" : type === "Payable" ? "Supplier" : null;
			row.party_type = party_type;
			if (!party_type) return $box.hide();
			if (!row.party) {
				row.party = frappe.ui.form.make_control({
					df: { fieldtype: "Link", options: party_type, fieldname: "party", placeholder: party_type },
					parent: $box,
					render_input: true,
					only_input: true,
				});
			} else if (row.party.df.options !== party_type) {
				row.party.df.options = party_type;
				row.party.set_value("");
				row.party.$input && row.party.$input.attr("placeholder", party_type);
			}
			$box.show();
		});
	}

	totals() {
		let debit = 0, credit = 0;
		this.rows.forEach((r) => {
			debit += flt(r.$tr.find(".c-debit").val());
			credit += flt(r.$tr.find(".c-credit").val());
		});
		return { debit, credit };
	}

	refresh_totals() {
		const t = this.totals();
		const diff = flt(t.debit - t.credit, 2);
		this.$root.find(".t-debit").text(format_number(t.debit, null, 2));
		this.$root.find(".t-credit").text(format_number(t.credit, null, 2));
		this.$root.find(".diff").html(
			diff === 0
				? `<span class="diff-ok">${__("Balanced")}</span>`
				: `<span class="diff-bad">${__("Difference")}: ${format_number(Math.abs(diff), null, 2)}</span>`
		);
	}

	save(submit) {
		const lines = this.rows.map((r) => ({
			account: r.account.get_value(),
			description: r.$tr.find(".c-desc").val(),
			debit: flt(r.$tr.find(".c-debit").val()),
			credit: flt(r.$tr.find(".c-credit").val()),
			party: r.party && r.party_type ? r.party.get_value() : null,
		}));
		frappe.call({
			method: "green_einvoicing_ksa.api.create_voucher",
			args: {
				company: this.company.get_value(),
				posting_date: this.date.get_value(),
				description: this.desc.get_value(),
				lines: lines,
				submit: submit,
			},
			freeze: true,
			callback: (r) => {
				if (!r.message) return;
				this.done(r.message);
			},
		});
	}

	done(res) {
		frappe.show_alert({ message: __("Voucher {0} saved.", [res.name]), indicator: "green" });
		this.on_done && this.on_done(res);
	}
}
