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
	/* the list uses ERPNext's own list-view classes; this only keeps the spacing right inside a page */
	.gjv .gjv-native .list-row-head { background: var(--bg-light-gray, #f3f3f3); border-radius: var(--border-radius-md, 8px); }
	.gjv .gjv-native .list-row { padding: 10px 16px; border-bottom: 1px solid var(--border-color, #ededed); align-items: center; }
	.gjv .gjv-native .list-row-head { border-bottom: 0; }
	.gjv .gjv-native .gjv-pick { cursor: pointer; }
	.gjv .gjv-native .gjv-pick:hover { background: var(--bg-light-gray, #f3f3f3); }
	.gjv .gjv-native .list-row-col { padding-right: 8px; min-width: 0; }
	.gjv .gjv-native .pr { font-size: 12px; }
	.gjv .gjv-native .muted { padding: 24px; text-align: center; color: var(--text-muted, #888); }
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
	if (wrapper.green_jv) wrapper.green_jv.route(route[2] ? [decodeURIComponent(route[1]), decodeURIComponent(route[2])] : null);
};

function green_pdf_url(type, name, inline) {
	return `/api/method/green_einvoicing_ksa.api.voucher_pdf?voucher_type=${encodeURIComponent(type)}&voucher_no=${encodeURIComponent(name)}${inline ? "&inline=1" : ""}`;
}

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
					<div class="frappe-list gjv-native"><div class="result">
						<header class="level list-row list-row-head text-muted">
							<div class="level-left">
								<div class="list-row-col" style="flex:1.3">${__("Voucher")}</div>
								<div class="list-row-col" style="flex:1">${__("Date")}</div>
								<div class="list-row-col" style="flex:3">${__("Description")}</div>
								<div class="list-row-col text-right" style="flex:1.2">${__("Debit")}</div>
								<div class="list-row-col text-right" style="flex:1.2">${__("Credit")}</div>
								<div class="list-row-col" style="flex:1">${__("Status")}</div>
							</div>
							<div class="level-right" style="min-width:90px"></div>
						</header>
						<div class="gjv-results"></div>
					</div></div>
					<div class="more"></div>
				</div>
				<div class="gjv-view" style="display:none"></div>
			</div>
		`);
		this.$list = $main.find(".gjv-list");
		this.$view = $main.find(".gjv-view");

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

	route(ref) {
		if (ref) return this.open(ref[0], ref[1]);
		this.$view.hide();
		this.$list.show();
		this.search(true);
	}

	search(reset) {
		if (reset) {
			this.start = 0;
			this.names = [];
			this.$list.find(".gjv-results").empty();
		}
		const request = (this.request = (this.request || 0) + 1);
		frappe.call({
			method: "green_einvoicing_ksa.api.search_vouchers",
			args: { filters: this.filters(), start: this.start, page_length: 50 },
			callback: (r) => {
				if (request !== this.request) return; // a newer search is running
				const res = r.message || { rows: [], more: false };
				const $tb = this.$list.find(".gjv-results");
				const status = { 0: [__("Draft"), "red"], 1: [__("Submitted"), "blue"], 2: [__("Cancelled"), "red"] };
				res.rows.forEach((v) => {
					this.names.push([v.voucher_type, v.voucher_no]);
					const st = status[v.docstatus] || ["", "gray"];
					$(`<div class="list-row-container"><div class="level list-row gjv-pick">
						<div class="level-left">
							<div class="list-row-col" style="flex:1.3"><a>${frappe.utils.escape_html(v.voucher_no)}</a><div class="text-muted small">${__(v.voucher_type)}</div></div>
							<div class="list-row-col" style="flex:1">${frappe.datetime.str_to_user(v.posting_date)}</div>
							<div class="list-row-col ellipsis ar" style="flex:3">${frappe.utils.escape_html(v.description || "")}</div>
							<div class="list-row-col text-right" style="flex:1.2">${format_number(v.debit, null, 2)}</div>
							<div class="list-row-col text-right" style="flex:1.2">${format_number(v.credit, null, 2)}</div>
							<div class="list-row-col" style="flex:1"><span class="indicator-pill ${st[1]} ellipsis">${st[0]}</span></div>
						</div>
						<div class="level-right" style="min-width:90px">
							<a class="pr" target="_blank" href="${green_pdf_url(v.voucher_type, v.voucher_no, 1)}">${__("Print")}</a>&nbsp;&nbsp;
							<a class="pr" target="_blank" href="${green_pdf_url(v.voucher_type, v.voucher_no)}">${__("PDF")}</a>
						</div></div></div>`)
						.appendTo($tb)
						.on("click", () => frappe.set_route("green-journal-voucher", v.voucher_type, v.voucher_no))
						.find("a.pr")
						.on("click", (e) => e.stopPropagation());
				});
				this.start += res.rows.length;
				if (!this.names.length) $tb.html(`<div class="muted">${__("No vouchers found")}</div>`);
				const $more = this.$list.find(".more").empty();
				if (res.more) $(`<button class="btn btn-default btn-sm">${__("Load more")}</button>`).appendTo($more).on("click", () => this.search(false));
			},
		});
	}

	export_list() {
		green_post("/api/method/green_einvoicing_ksa.api.export_vouchers", { filters: JSON.stringify(this.filters()) });
	}

	show_new() {
		frappe.new_doc("Journal Entry", { company: this.f.company.get_value() || undefined });
	}

	open(type, name) {
		frappe.call({
			method: "green_einvoicing_ksa.api.get_voucher",
			args: { voucher_type: type, voucher_no: name },
			callback: (r) => r.message && this.render(r.message),
		});
	}

	render(v) {
		const esc = frappe.utils.escape_html;
		const sym = v.currency === "SAR" ? "\u20C1" : esc(v.currency || "");
		const status = { 0: __("Draft"), 1: __("Submitted"), 2: __("Cancelled") }[v.docstatus];
		const i = this.names.findIndex((n) => n[0] === v.voucher_type && n[1] === v.name);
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
		this.$view.html(`
			<div class="bar">
				<button class="btn btn-default btn-sm b-back">&larr; ${__("Back")}</button>
				<button class="btn btn-default btn-sm b-prev" ${i > 0 ? "" : "disabled"}>${__("Previous")}</button>
				<button class="btn btn-default btn-sm b-next" ${i >= 0 && i < this.names.length - 1 ? "" : "disabled"}>${__("Next")}</button>
				<span style="flex:1"></span>
				<a class="btn btn-primary btn-sm" target="_blank" href="${green_pdf_url(v.voucher_type, v.name, 1)}">${__("Print")}</a>
				<a class="btn btn-default btn-sm" target="_blank" href="${green_pdf_url(v.voucher_type, v.name)}">${__("PDF")}</a>
				<button class="btn btn-default btn-sm b-xls">${__("Export Excel")}</button>
				<button class="btn btn-default btn-sm b-open">${__("Open in ERPNext")}</button>
			</div>
			<div class="paper">
				<h3>${__("Journal Voucher")} #${esc(v.name)} ${v.voucher_type !== "Journal Entry" ? `<small class="text-muted">(${__(v.voucher_type)})</small>` : ""} <span class="indicator-pill ${v.docstatus === 1 ? "green" : v.docstatus === 2 ? "red" : "orange"}" style="font-size:12px;vertical-align:middle">${status}</span></h3>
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
		this.$view.find(".b-prev").on("click", () => frappe.set_route("green-journal-voucher", ...this.names[i - 1]));
		this.$view.find(".b-next").on("click", () => frappe.set_route("green-journal-voucher", ...this.names[i + 1]));
		this.$view.find(".b-open").on("click", () => frappe.set_route("Form", v.voucher_type, v.name));
		this.$view.find(".b-xls").on("click", () => green_post("/api/method/green_einvoicing_ksa.api.export_vouchers", { voucher_type: v.voucher_type, voucher_no: v.name }));
		this.$list.hide();
		this.$view.show();
	}
}
