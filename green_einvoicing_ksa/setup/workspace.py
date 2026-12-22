"""Add the "Green ZATCA Master" card to the native Accounting workspace (v15 and v16).

Same standard for every Green country app (Green FBR Master, Green ZATCA Master ...):
only change the three constants below (CARD, REPORTS, LINKS).

* v15: a link card on the Accounting workspace page (standard Workspace links table + page blocks).
* v16: the desk also has a left sidebar (the "Workspace Sidebar" record of Accounting), so the same
  entries are added there as a collapsible section. No icons are set, so native styling is used.

Best effort: reports stay reachable from the Report list and the awesome bar, so a failure here is
harmless. Native cards and items are never changed; only our own entries are replaced.
"""
import json

import frappe

CARD = "Green ZATCA Master"
REPORTS = ("Green VAT Summary", "Green ZATCA Status")
LINKS = (
	{"label": "ZATCA Status", "link_type": "Report", "link_to": "Green ZATCA Status", "is_query_report": 1},
	{"label": "ZATCA VAT Summary", "link_type": "Report", "link_to": "Green VAT Summary", "is_query_report": 1},
	{"label": "Green Journal Voucher", "link_type": "Page", "link_to": "green-journal-voucher", "is_query_report": 0},
)
WORKSPACE = "Accounting"


def ensure_workspace_links():
	_workspace_card()
	_sidebar_section()


# ------------------------------------------------------------------ v15 (and the v16 workspace page)
def _workspace_card():
	if not frappe.db.exists("Workspace", WORKSPACE):
		return
	ws = frappe.get_doc("Workspace", WORKSPACE)

	# 1. drop our own earlier links (old Taxes-card entries and a previous copy of the card)
	ours = {l["link_to"] for l in LINKS}
	kept, in_ours, card_row = [], False, None
	for row in ws.get("links") or []:
		if row.type == "Card Break":
			in_ours = row.label == CARD
			card_row = row
			if in_ours:
				continue
		elif in_ours or (row.link_to in ours and row.link_type in ("Report", "Page")):
			if not in_ours and card_row is not None:
				card_row.link_count = max((card_row.link_count or 1) - 1, 0)
			continue
		kept.append(row)
	ws.set("links", kept)

	# 2. add the card
	ws.append("links", {"type": "Card Break", "label": CARD, "hidden": 0, "link_count": len(LINKS)})
	for link in LINKS:
		ws.append("links", {"type": "Link", "hidden": 0, "onboard": 0, **link})
	for idx, row in enumerate(ws.links, start=1):
		row.idx = idx

	# 3. show the card on the workspace page (the page layout is a list of blocks in `content`)
	try:
		blocks = json.loads(ws.content or "[]")
	except Exception:
		blocks = None
	if isinstance(blocks, list):
		has = any(b.get("type") == "card" and (b.get("data") or {}).get("card_name") == CARD for b in blocks)
		if not has:
			blocks.append({"id": frappe.generate_hash(length=10), "type": "card", "data": {"card_name": CARD, "col": 4}})
			ws.content = json.dumps(blocks)

	ws.flags.ignore_permissions = True
	ws.save()


# ------------------------------------------------------------------ v16 left sidebar
def _sidebar_section():
	if not (frappe.db.exists("DocType", "Workspace Sidebar") and frappe.db.exists("Workspace Sidebar", WORKSPACE)):
		return
	meta = frappe.get_meta("Workspace Sidebar Item")
	child_table = next((d.fieldname for d in frappe.get_meta("Workspace Sidebar").get_table_fields() if d.options == "Workspace Sidebar Item"), "items")
	type_options = (meta.get_field("type").options or "").split("\n") if meta.has_field("type") else []
	section_type = next((o for o in type_options if o == "Section Break"), None) or next(
		(o for o in type_options if "section" in o.lower()), None
	)
	if not section_type or "Link" not in type_options:
		return  # unknown layout: leave the native sidebar alone

	def put(values):
		return {k: v for k, v in values.items() if meta.has_field(k)}

	# remove our earlier entries
	ours = {l["link_to"] for l in LINKS}
	for name in frappe.get_all(
		"Workspace Sidebar Item",
		filters={"parent": WORKSPACE, "parenttype": "Workspace Sidebar"},
		or_filters=[["label", "=", CARD], ["link_to", "in", list(ours)]],
		pluck="name",
	):
		frappe.delete_doc("Workspace Sidebar Item", name, ignore_permissions=True, force=True)

	last = frappe.db.sql("select max(idx) from `tabWorkspace Sidebar Item` where parent=%s", WORKSPACE)[0][0] or 0
	rows = [put({"type": section_type, "label": CARD, "collapsible": 1, "keep_closed": 0, "indent": 0})]
	for link in LINKS:
		rows.append(
			put({"type": "Link", "label": link["label"], "link_type": link["link_type"], "link_to": link["link_to"], "child": 1, "indent": 0})
		)
	for offset, values in enumerate(rows, start=1):
		frappe.get_doc(
			{
				"doctype": "Workspace Sidebar Item",
				"parent": WORKSPACE,
				"parenttype": "Workspace Sidebar",
				"parentfield": child_table,
				"idx": last + offset,
				**values,
			}
		).insert(ignore_permissions=True)
