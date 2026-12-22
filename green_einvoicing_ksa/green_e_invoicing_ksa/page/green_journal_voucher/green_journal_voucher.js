// Green Journal Voucher - a simple Account | Description | Debit | Credit entry screen.
// It saves a native Journal Entry, so the General Ledger and every report stay native.

frappe.pages["green-journal-voucher"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Green Journal Voucher"),
		single_column: true,
	});
	new GreenJournalVoucher(page);
};

class GreenJournalVoucher {
	constructor(page) {
		this.page = page;
		this.rows = [];
		this.build();
	}

	build() {
		const $main = $(this.page.main).empty();
		$main.html(`
			<style>
				.gjv { max-width: 980px; margin: 0 auto; }
				.gjv-head { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 8px; }
				.gjv-head > div { flex: 1 1 220px; }
				.gjv table { width: 100%; border-collapse: collapse; }
				.gjv th { background: #eef1f4; padding: 8px; border: 1px solid #cfd6de; font-weight: 700; }
				.gjv td { padding: 4px 6px; border: 1px solid #cfd6de; vertical-align: top; }
				.gjv td .form-group { margin: 0; }
				.gjv .amt { text-align: right; }
				.gjv .tot td { background: #eef1f4; font-weight: 700; }
				.gjv .tot .diff-bad { color: #c0392b; }
				.gjv .tot .diff-ok { color: #1c6b35; }
				.gjv .x { cursor: pointer; color: #999; text-align: center; width: 28px; }
				.gjv .x:hover { color: #c0392b; }
				.gjv .party { margin-top: 4px; }
				.gjv .last { margin: 10px 0; padding: 8px 12px; border: 1px solid rgba(47,158,68,.35); border-radius: 4px; background: #f4fbf6; }
				.gjv .actions { margin-top: 12px; display: flex; gap: 8px; }
			</style>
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
						<th style="width:130px">${__("Debit")}</th>
						<th style="width:130px">${__("Credit")}</th>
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

		this.page.set_secondary_action(__("All Journal Vouchers"), () => frappe.set_route("List", "Journal Entry"));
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
		const url = (format) =>
			frappe.urllib.get_full_url(
				`/printview?doctype=Journal%20Entry&name=${encodeURIComponent(res.name)}&format=${encodeURIComponent(format)}&trigger_print=0`
			);
		const state = res.docstatus === 1 ? __("submitted") : __("saved as draft");
		this.$root.find(".last").html(
			`${__("Voucher {0} {1}.", [`<b>${frappe.utils.escape_html(res.name)}</b>`, state])}
			 &nbsp; <a href="/app/journal-entry/${encodeURIComponent(res.name)}">${__("Open")}</a>
			 &nbsp;|&nbsp; <a target="_blank" href="${url("Green Journal Voucher")}">${__("Print")}</a>`
		).show();
		this.$rows.empty();
		this.rows = [];
		this.desc.set_value("");
		this.add_row();
		this.add_row();
	}
}
