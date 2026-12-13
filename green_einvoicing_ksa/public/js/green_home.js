// Green Digitize apps - Arabic marquee on the Home page (all desk users).
// The same file ships in green_einvoicing_ksa, green_einvoicing_fbr and green_expense.
// Only the first copy that loads does anything, so one marquee plays even when all apps are installed.
(function () {
	if (window.green_home_marquee_loaded) return;
	window.green_home_marquee_loaded = true;

	const ZIKR = [
		"ألا بذكر الله تطمئن القلوب",
		"سبحان الله وبحمده سبحان الله العظيم",
		"يا أيها الذين آمنوا صلوا عليه وسلموا تسليما",
		"اللهم صل على محمد وعلى آل محمد",
	];

	function is_home() {
		if (/\/(app|desk)\/home\/?$/i.test(window.location.pathname)) return true;
		const route = (frappe.get_route && frappe.get_route()) || [];
		return route[0] === "Workspaces" && route[1] === "Home";
	}

	function render(attempt) {
		$(".ghm").remove();
		if (!is_home()) return;
		const body = $("#page-Workspaces .page-body, .page-container[data-page-route='Workspaces'] .page-body").filter(":visible").first();
		if (!body.length) {
			if ((attempt || 0) < 6) setTimeout(() => render((attempt || 0) + 1), 300);
			return;
		}
		const track = ZIKR.map((t) => `<span>${t}</span>`).join('<i class="ghm-star">&#10035;</i>');
		$(`<div class="container ghm"><div class="ghm-box"><div class="ghm-track">${track}</div></div></div>`).insertBefore(body);
	}

	let timer;
	function schedule() {
		clearTimeout(timer);
		timer = setTimeout(() => render(0), 250);
	}

	$(document).on("page-change", schedule);
	if (frappe.router && frappe.router.on) frappe.router.on("change", schedule);
	$(schedule);
})();
