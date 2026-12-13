frappe.query_reports["Green VAT Summary"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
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
