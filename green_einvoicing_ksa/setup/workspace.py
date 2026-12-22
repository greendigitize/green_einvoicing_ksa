"""Add the "Green ZATCA Master" card to the native Accounting workspace (v15 and v16).

Same standard for every Green country app (Green FBR Master, Green ZATCA Master ...):
only change the three constants below (CARD, REPORTS, LINKS).

A link card on the Accounting workspace page (standard Workspace links table + page blocks), the same
way ERPNext builds its own cards in v15 and v16. No icons, no desktop icon, no change to native cards.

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
	ws.flags.ignore_validate = True
	ws.save()
