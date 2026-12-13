from green_einvoicing_ksa.utils.party_sync import apply_address, sync_tax_id


def validate(doc, method=None):
	sync_tax_id(doc)


def on_update(doc, method=None):
	apply_address(doc, doc.doctype)
