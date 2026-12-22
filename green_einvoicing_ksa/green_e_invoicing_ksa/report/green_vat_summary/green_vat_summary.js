frappe.query_reports["Green VAT Summary"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company") || frappe.defaults.get_default("company"),
			reqd: 1,
		},
		{
			fieldname: "period",
			label: __("Period"),
			fieldtype: "Select",
			options: ["Custom", "This Month", "Last Month", "This Quarter", "Last Quarter", "This Year", "Last Year"].join("\n"),
			default: "This Month",
			on_change() {
				const period = frappe.query_report.get_filter_value("period");
				const range = green_period_range(period);
				if (!range) return;
				frappe.query_report.set_filter_value({ from_date: range[0], to_date: range[1] });
			},
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.month_end(),
			reqd: 1,
		},
		{
			fieldname: "group_by",
			label: __("Group By"),
			fieldtype: "Select",
			options: ["Total", "Day", "Month", "Quarter", "Year"].join("\n"),
			default: "Month",
		},
	],

	// Run the report every time the page is opened or shown again (not only after a filter is changed),
	// so new invoices are always included without pressing refresh.
	onload(report) {
		green_refresh_on_show(report, () => {
			if (report.get_filter_value("company")) return true;
			// no default company for this user: take the first one so the report still opens ready
			frappe.db.get_list("Company", { fields: ["name"], limit: 1 }).then((rows) => {
				if (rows && rows.length) report.set_filter_value("company", rows[0].name);
				else return;
				report.refresh();
			});
			return false;
		});
	},
};

function green_period_range(period) {
	const fmt = "YYYY-MM-DD";
	const now = moment();
	const span = (unit, shift) => {
		const base = shift ? now.clone().subtract(1, unit) : now.clone();
		return [base.clone().startOf(unit).format(fmt), base.clone().endOf(unit).format(fmt)];
	};
	switch (period) {
		case "This Month": return span("month", false);
		case "Last Month": return span("month", true);
		case "This Quarter": return span("quarter", false);
		case "Last Quarter": return span("quarter", true);
		case "This Year": return span("year", false);
		case "Last Year": return span("year", true);
		default: return null;
	}
}

function green_refresh_on_show(report, ready) {
	let last = 0;
	const run = () => {
		const now = Date.now();
		if (now - last < 800) return; // opening fires the event more than once
		last = now;
		if (!ready || ready()) setTimeout(() => report.refresh(), 150);
	};
	$(report.page.wrapper).on("show", run);
	run();
}
