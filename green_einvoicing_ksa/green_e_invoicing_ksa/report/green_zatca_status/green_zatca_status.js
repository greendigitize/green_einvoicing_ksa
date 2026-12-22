frappe.query_reports["Green ZATCA Status"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			description: __("Leave empty to see all companies"),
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
			fieldname: "status",
			label: __("ZATCA Status"),
			fieldtype: "Select",
			options: "\nPhase 1\nNot Submitted\nSubmitted\nError",
		},
	],

	// Run the report every time the page is opened or shown again.
	onload(report) {
		let last = 0;
		const run = () => {
			if (Date.now() - last < 800) return;
			last = Date.now();
			setTimeout(() => report.refresh(), 150);
		};
		$(report.page.wrapper).on("show", run);
		run();
	},
};
