"""Add the two Green reports to the native Accounting workspace (Taxes card).

Best effort only: the reports are always reachable from the Report list and the
awesome bar, so a failure here is harmless. Existing links are never changed.
"""
import frappe

REPORTS = ("Green VAT Summary", "Green ZATCA Status")


def ensure_workspace_links():
	if not frappe.db.exists("Workspace", "Accounting"):
		return

	ws = frappe.get_doc("Workspace", "Accounting")
	existing = {row.link_to for row in ws.get("links") or []}
	missing = [r for r in REPORTS if r not in existing]
	if not missing:
		return

	links = list(ws.get("links") or [])
	card_idx = None
	for i, row in enumerate(links):
		if row.type == "Card Break" and "tax" in (row.label or "").lower():
			card_idx = i
			break
	if card_idx is None:
		return

	end = card_idx + 1
	while end < len(links) and links[end].type != "Card Break":
		end += 1

	new_rows = []
	for report in missing:
		row = ws.append(
			"links",
			{
				"type": "Link",
				"label": report,
				"link_type": "Report",
				"link_to": report,
				"is_query_report": 1,
				"onboard": 0,
				"hidden": 0,
			},
		)
		new_rows.append(row)

	for row in new_rows:
		ws.links.remove(row)
	for offset, row in enumerate(new_rows):
		ws.links.insert(end + offset, row)
	for idx, row in enumerate(ws.links, start=1):
		row.idx = idx

	card = ws.links[card_idx]
	card.link_count = (card.link_count or 0) + len(new_rows)

	ws.flags.ignore_permissions = True
	ws.save()
