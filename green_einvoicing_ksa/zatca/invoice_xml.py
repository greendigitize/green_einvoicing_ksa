"""UBL 2.1 invoice XML as required by ZATCA (standard / simplified invoice, credit note, debit note).

The XML is written compact (no indentation), so hashing and signing never depend on whitespace.
Amounts use Decimal and 2-decimal half-up rounding.
"""
from decimal import ROUND_HALF_UP, Decimal

from lxml import etree

NS_INVOICE = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
NS_CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
NS_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
NS_EXT = "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"
NSMAP = {None: NS_INVOICE, "cac": NS_CAC, "cbc": NS_CBC, "ext": NS_EXT}
PREFIX = {"cac": NS_CAC, "cbc": NS_CBC, "ext": NS_EXT}

TWO = Decimal("0.01")


def D(value):
	return Decimal(str(value if value is not None else 0))


def q2(value):
	return D(value).quantize(TWO, rounding=ROUND_HALF_UP)


def f2(value):
	return format(q2(value), "f")


def _el(parent, qname, text=None, **attrs):
	prefix, tag = qname.split(":")
	el = etree.SubElement(parent, "{%s}%s" % (PREFIX[prefix], tag))
	if text is not None:
		el.text = str(text)
	for key, value in attrs.items():
		el.set(key, str(value))
	return el


def _money(parent, name, value, currency):
	return _el(parent, name, f2(value), currencyID=currency)


def fp(value):
	"""Unit price: at least 2 decimals, up to 4."""
	text = format(D(value).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), "f")
	whole, _, frac = text.partition(".")
	frac = frac.rstrip("0").ljust(2, "0")
	return f"{whole}.{frac}"


def _tax_category(parent, name, category, rate, with_scheme_attrs=False, code=None, reason=None):
	cat = _el(parent, name)
	if with_scheme_attrs:
		_el(cat, "cbc:ID", category, schemeID="UN/ECE 5305", schemeAgencyID="6")
	else:
		_el(cat, "cbc:ID", category)
	_el(cat, "cbc:Percent", f2(rate))
	if code:
		_el(cat, "cbc:TaxExemptionReasonCode", code)
	if reason:
		_el(cat, "cbc:TaxExemptionReason", reason)
	scheme = _el(cat, "cac:TaxScheme")
	if with_scheme_attrs:
		_el(scheme, "cbc:ID", "VAT", schemeID="UN/ECE 5153", schemeAgencyID="6")
	else:
		_el(scheme, "cbc:ID", "VAT")
	return cat


def _address(parent, a):
	addr = _el(parent, "cac:PostalAddress")
	if a.get("street"):
		_el(addr, "cbc:StreetName", a["street"])
	if a.get("building"):
		_el(addr, "cbc:BuildingNumber", a["building"])
	if a.get("plot"):
		_el(addr, "cbc:PlotIdentification", a["plot"])
	if a.get("district"):
		_el(addr, "cbc:CitySubdivisionName", a["district"])
	if a.get("city"):
		_el(addr, "cbc:CityName", a["city"])
	if a.get("postal"):
		_el(addr, "cbc:PostalZone", a["postal"])
	country = _el(addr, "cac:Country")
	_el(country, "cbc:IdentificationCode", a.get("country_code") or "SA")


def _party(parent, wrapper, p, scheme_id=None):
	party = _el(_el(parent, wrapper), "cac:Party")
	if p.get("id_number"):
		ident = _el(party, "cac:PartyIdentification")
		_el(ident, "cbc:ID", p["id_number"], schemeID=p.get("id_scheme") or scheme_id or "CRN")
	if any(p.get(k) for k in ("street", "city", "building", "postal")):
		_address(party, p)
	if p.get("vat"):
		tax = _el(party, "cac:PartyTaxScheme")
		_el(tax, "cbc:CompanyID", p["vat"])
		_el(_el(tax, "cac:TaxScheme"), "cbc:ID", "VAT")
	if p.get("name"):
		_el(_el(party, "cac:PartyLegalEntity"), "cbc:RegistrationName", p["name"])


def build_invoice(data):
	"""Return (root, totals). `root` has the Signature element and a QR placeholder, but is not signed yet."""
	cur = data.get("currency") or "SAR"
	standard = data["kind"] == "standard"
	type_code = data.get("type_code", "388")

	# ---- amounts ----
	lines, groups = [], {}
	sum_ext = Decimal("0")
	for i, ln in enumerate(data["lines"], start=1):
		qty, price = D(ln["qty"]), D(ln["price"])
		ext = q2(qty * price)
		rate = D(ln.get("vat_rate", 15))
		category = ln.get("category", "S")
		vat = q2(ext * rate / 100)
		code, reason = ln.get("exemption_code"), ln.get("exemption_reason")
		lines.append({"id": i, "name": ln["name"], "qty": qty, "unit": ln.get("unit", "PCE"), "price": price,
		              "ext": ext, "rate": rate, "category": category, "vat": vat, "total": ext + vat})
		key = (category, rate, code, reason)
		groups[key] = groups.get(key, Decimal("0")) + ext
		sum_ext += ext

	discount = q2(data.get("discount", 0))
	if discount and groups:
		first = next(iter(groups))
		groups[first] -= discount
	tax_by_group = {k: q2(v * k[1] / 100) for k, v in groups.items()}
	tax_total = sum(tax_by_group.values(), Decimal("0"))
	tax_exclusive = sum_ext - discount
	tax_inclusive = tax_exclusive + tax_total
	totals = {
		"line_extension": q2(sum_ext), "tax_exclusive": q2(tax_exclusive), "tax_total": q2(tax_total),
		"tax_inclusive": q2(tax_inclusive), "allowance": discount, "payable": q2(tax_inclusive),
	}

	# ---- document ----
	root = etree.Element("{%s}Invoice" % NS_INVOICE, nsmap=NSMAP)
	_el(root, "cbc:ProfileID", "reporting:1.0")
	_el(root, "cbc:ID", data["id"])
	_el(root, "cbc:UUID", data["uuid"])
	_el(root, "cbc:IssueDate", data["issue_date"])
	_el(root, "cbc:IssueTime", data["issue_time"])
	_el(root, "cbc:InvoiceTypeCode", type_code, name=("01" if standard else "02") + "00000")
	_el(root, "cbc:DocumentCurrencyCode", cur)
	_el(root, "cbc:TaxCurrencyCode", "SAR")

	if type_code in ("381", "383"):
		ref = _el(_el(root, "cac:BillingReference"), "cac:InvoiceDocumentReference")
		_el(ref, "cbc:ID", data["billing_ref"])

	icv = _el(root, "cac:AdditionalDocumentReference")
	_el(icv, "cbc:ID", "ICV")
	_el(icv, "cbc:UUID", data["icv"])
	pih = _el(root, "cac:AdditionalDocumentReference")
	_el(pih, "cbc:ID", "PIH")
	_el(_el(pih, "cac:Attachment"), "cbc:EmbeddedDocumentBinaryObject", data["pih"], mimeCode="text/plain")
	qr = _el(root, "cac:AdditionalDocumentReference")
	_el(qr, "cbc:ID", "QR")
	_el(_el(qr, "cac:Attachment"), "cbc:EmbeddedDocumentBinaryObject", "QR", mimeCode="text/plain")

	sig = _el(root, "cac:Signature")
	_el(sig, "cbc:ID", "urn:oasis:names:specification:ubl:signature:Invoice")
	_el(sig, "cbc:SignatureMethod", "urn:oasis:names:specification:ubl:dsig:enveloped:xades")

	_party(root, "cac:AccountingSupplierParty", data["seller"], scheme_id="CRN")
	_party(root, "cac:AccountingCustomerParty", data.get("buyer") or {})

	if standard:
		delivery = _el(root, "cac:Delivery")
		_el(delivery, "cbc:ActualDeliveryDate", data.get("delivery_date") or data["issue_date"])
		_el(delivery, "cbc:LatestDeliveryDate", data.get("delivery_date") or data["issue_date"])

	pay = _el(root, "cac:PaymentMeans")
	_el(pay, "cbc:PaymentMeansCode", data.get("payment_code", "10"))
	if type_code in ("381", "383"):
		_el(pay, "cbc:InstructionNote", data.get("reason") or "Adjustment")

	if discount:
		allowance = _el(root, "cac:AllowanceCharge")
		_el(allowance, "cbc:ChargeIndicator", "false")
		_el(allowance, "cbc:AllowanceChargeReason", "discount")
		_money(allowance, "cbc:Amount", discount, cur)
		first = next(iter(groups))
		_tax_category(allowance, "cac:TaxCategory", first[0], first[1], with_scheme_attrs=True, code=first[2], reason=first[3])

	tt1 = _el(root, "cac:TaxTotal")
	_money(tt1, "cbc:TaxAmount", tax_total, "SAR")
	tt2 = _el(root, "cac:TaxTotal")
	_money(tt2, "cbc:TaxAmount", tax_total, "SAR")
	for gkey, taxable in groups.items():
		category, rate, code, reason = gkey
		sub = _el(tt2, "cac:TaxSubtotal")
		_money(sub, "cbc:TaxableAmount", taxable, "SAR")
		_money(sub, "cbc:TaxAmount", tax_by_group[gkey], "SAR")
		_tax_category(sub, "cac:TaxCategory", category, rate, with_scheme_attrs=True, code=code, reason=reason)

	lmt = _el(root, "cac:LegalMonetaryTotal")
	_money(lmt, "cbc:LineExtensionAmount", totals["line_extension"], cur)
	_money(lmt, "cbc:TaxExclusiveAmount", totals["tax_exclusive"], cur)
	_money(lmt, "cbc:TaxInclusiveAmount", totals["tax_inclusive"], cur)
	_money(lmt, "cbc:AllowanceTotalAmount", discount, cur)
	_money(lmt, "cbc:PrepaidAmount", 0, cur)
	_money(lmt, "cbc:PayableAmount", totals["payable"], cur)

	for ln in lines:
		il = _el(root, "cac:InvoiceLine")
		_el(il, "cbc:ID", ln["id"])
		_el(il, "cbc:InvoicedQuantity", format(ln["qty"].quantize(Decimal("0.000001")), "f"), unitCode=ln["unit"])
		_money(il, "cbc:LineExtensionAmount", ln["ext"], cur)
		lt = _el(il, "cac:TaxTotal")
		_money(lt, "cbc:TaxAmount", ln["vat"], cur)
		_money(lt, "cbc:RoundingAmount", ln["total"], cur)
		item = _el(il, "cac:Item")
		_el(item, "cbc:Name", ln["name"])
		_tax_category(item, "cac:ClassifiedTaxCategory", ln["category"], ln["rate"])
		price = _el(il, "cac:Price")
		_el(price, "cbc:PriceAmount", fp(ln["price"]), currencyID=cur)

	return root, totals
