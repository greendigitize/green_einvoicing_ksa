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

	// the main panel of the Home workspace (right of the sidebar), above "Your Shortcuts"
	function main_panel() {
		return $("#page-Workspaces .layout-main-section, .page-container[data-page-route='Workspaces'] .layout-main-section")
			.filter(":visible")
			.first();
	}

	function render(attempt) {
		if (!is_home()) {
			$(".ghm").remove();
			return;
		}
		if ($(".ghm").length) return;
		const panel = main_panel();
		if (!panel.length) {
			if ((attempt || 0) < 6) setTimeout(() => render((attempt || 0) + 1), 300);
			return;
		}
		const track = ZIKR.map((t) => `<span>${t}</span>`).join('<i class="ghm-star">&#10035;</i>');
		const el = $(`<div class="ghm"><div class="ghm-box"><div class="ghm-track">${track}</div></div></div>`);
		const editor = panel.children(".editor-js-container").first();
		if (editor.length) el.insertBefore(editor);
		else panel.prepend(el);
	}

	let timer;
	function schedule() {
		clearTimeout(timer);
		timer = setTimeout(() => render(0), 250);
	}

	$(document).on("page-change", schedule);
	if (frappe.router && frappe.router.on) frappe.router.on("change", schedule);
	$(schedule);
	// the workspace can redraw its content: put the marquee back if it was removed while Home is open
	setInterval(() => {
		if (is_home() && !$(".ghm").length) render(6);
	}, 1500);
})();
