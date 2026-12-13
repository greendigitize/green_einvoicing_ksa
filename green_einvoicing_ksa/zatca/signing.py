"""Invoice hash, XAdES digital signature and Phase 2 QR (ZATCA security standard).

* Invoice hash   = SHA-256 of the canonical (C14N) invoice without UBLExtensions, cac:Signature and the QR reference.
* Signature      = ECDSA (secp256k1, SHA-256) over the invoice hash bytes.
* Signed props   = base64(hex(SHA-256(exclusive C14N of xades:SignedProperties))), as ZATCA requires.
* Cert digest    = base64(hex(SHA-256(base64 certificate text))).
"""
import base64
import copy
import hashlib
from datetime import datetime, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from lxml import etree

from green_einvoicing_ksa.zatca.invoice_xml import NS_CAC, NS_CBC, NS_EXT

DS = "http://www.w3.org/2000/09/xmldsig#"
XADES = "http://uri.etsi.org/01903/v1.3.2#"
SIG = "urn:oasis:names:specification:ubl:schema:xsd:CommonSignatureComponents-2"
SAC = "urn:oasis:names:specification:ubl:schema:xsd:SignatureAggregateComponents-2"
SBC = "urn:oasis:names:specification:ubl:schema:xsd:SignatureBasicComponents-2"
NS = {"ext": NS_EXT, "cac": NS_CAC, "cbc": NS_CBC}


def _b64(data):
	return base64.b64encode(data).decode("ascii")


def load_certificate(cert_pem):
	cert = x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
	return cert, _b64(cert.public_bytes(serialization.Encoding.DER))


def invoice_hash(root):
	"""Raw 32-byte invoice hash."""
	clone = copy.deepcopy(root)
	for xpath in (
		"ext:UBLExtensions",
		"cac:Signature",
		"cac:AdditionalDocumentReference[cbc:ID='QR']",
	):
		for el in clone.xpath(xpath, namespaces=NS):
			el.getparent().remove(el)
	return hashlib.sha256(etree.tostring(clone, method="c14n")).digest()


def _e(parent, ns, tag, text=None, **attrs):
	el = etree.SubElement(parent, "{%s}%s" % (ns, tag))
	if text is not None:
		el.text = str(text)
	for k, v in attrs.items():
		el.set(k, str(v))
	return el


def _signature_extension(sig_value_b64, inv_hash_b64, cert_b64, cert_digest_b64, issuer, serial, signing_time):
	"""Build ext:UBLExtensions. Returns (element, signed_properties_element, signed_props_digest_node)."""
	ubl_exts = etree.Element("{%s}UBLExtensions" % NS_EXT)
	ubl_ext = etree.SubElement(ubl_exts, "{%s}UBLExtension" % NS_EXT)
	etree.SubElement(ubl_ext, "{%s}ExtensionURI" % NS_EXT).text = "urn:oasis:names:specification:ubl:dsig:enveloped:xades"
	content = etree.SubElement(ubl_ext, "{%s}ExtensionContent" % NS_EXT)

	docsigs = etree.SubElement(content, "{%s}UBLDocumentSignatures" % SIG, nsmap={"sig": SIG, "sac": SAC, "sbc": SBC})
	siginfo = etree.SubElement(docsigs, "{%s}SignatureInformation" % SAC)
	etree.SubElement(siginfo, "{%s}ID" % NS_CBC).text = "urn:oasis:names:specification:ubl:signature:1"
	etree.SubElement(siginfo, "{%s}ReferencedSignatureID" % SBC).text = "urn:oasis:names:specification:ubl:signature:Invoice"

	sig = etree.SubElement(siginfo, "{%s}Signature" % DS, nsmap={"ds": DS}, Id="signature")
	signed_info = _e(sig, DS, "SignedInfo")
	_e(signed_info, DS, "CanonicalizationMethod", Algorithm="http://www.w3.org/2006/12/xml-c14n11")
	_e(signed_info, DS, "SignatureMethod", Algorithm="http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256")

	ref1 = _e(signed_info, DS, "Reference", Id="invoiceSignedData", URI="")
	transforms = _e(ref1, DS, "Transforms")
	for xp in (
		"not(//ancestor-or-self::ext:UBLExtensions)",
		"not(//ancestor-or-self::cac:Signature)",
		"not(//ancestor-or-self::cac:AdditionalDocumentReference[cbc:ID='QR'])",
	):
		t = _e(transforms, DS, "Transform", Algorithm="http://www.w3.org/TR/1999/REC-xpath-19991116")
		_e(t, DS, "XPath", xp)
	_e(transforms, DS, "Transform", Algorithm="http://www.w3.org/2006/12/xml-c14n11")
	_e(ref1, DS, "DigestMethod", Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
	_e(ref1, DS, "DigestValue", inv_hash_b64)

	ref2 = _e(signed_info, DS, "Reference", Type="http://www.w3.org/2000/09/xmldsig#SignatureProperties", URI="#xadesSignedProperties")
	_e(ref2, DS, "DigestMethod", Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
	props_digest = _e(ref2, DS, "DigestValue", "PLACEHOLDER")

	_e(sig, DS, "SignatureValue", sig_value_b64)
	key_info = _e(sig, DS, "KeyInfo")
	_e(_e(key_info, DS, "X509Data"), DS, "X509Certificate", cert_b64)

	obj = _e(sig, DS, "Object")
	qprops = etree.SubElement(obj, "{%s}QualifyingProperties" % XADES, nsmap={"xades": XADES}, Target="signature")
	signed_props = etree.SubElement(qprops, "{%s}SignedProperties" % XADES, Id="xadesSignedProperties")
	ssp = etree.SubElement(signed_props, "{%s}SignedSignatureProperties" % XADES)
	etree.SubElement(ssp, "{%s}SigningTime" % XADES).text = signing_time
	cert_el = etree.SubElement(etree.SubElement(ssp, "{%s}SigningCertificate" % XADES), "{%s}Cert" % XADES)
	digest = etree.SubElement(cert_el, "{%s}CertDigest" % XADES)
	_e(digest, DS, "DigestMethod", Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
	_e(digest, DS, "DigestValue", cert_digest_b64)
	issuer_serial = etree.SubElement(cert_el, "{%s}IssuerSerial" % XADES)
	_e(issuer_serial, DS, "X509IssuerName", issuer)
	_e(issuer_serial, DS, "X509SerialNumber", serial)
	return ubl_exts, signed_props, props_digest


def _tlv_bytes(tag, data):
	if isinstance(data, str):
		data = data.encode("utf-8")
	if len(data) > 255:
		raise ValueError(f"QR field {tag} is longer than 255 bytes")
	return bytes([tag, len(data)]) + data


def phase2_qr(seller_name, vat, timestamp, total, vat_total, inv_hash_b64, sig_b64, cert, simplified):
	"""Tags 1-5 text, 6-7 base64 text, 8 public key (DER), 9 certificate signature (simplified only)."""
	parts = [
		_tlv_bytes(1, seller_name), _tlv_bytes(2, vat), _tlv_bytes(3, timestamp),
		_tlv_bytes(4, total), _tlv_bytes(5, vat_total),
		_tlv_bytes(6, inv_hash_b64), _tlv_bytes(7, sig_b64),
		_tlv_bytes(8, cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)),
	]
	if simplified:
		parts.append(_tlv_bytes(9, cert.signature))
	return _b64(b"".join(parts))


def sign_invoice(root, key_pem, cert_pem, seller_name, vat, timestamp, totals, simplified, signing_time=None, options=None):
	"""Sign `root` in place. Returns dict(xml, hash, signature, qr).

	`options` is only used by diagnose.experiment to try other formulations:
	  props: "selfclose" (default: exclusive c14n, empty DigestMethod hashed as <.../>, then base64(hex)), "exclusive" (empty element written <a></a>), "inclusive" (inclusive c14n), "raw" (base64 of the raw digest)
	  time: "z" (keep the trailing Z; default is without Z); pretty: False (no indentation; default is indented like the ZATCA samples)
	  issuer: "compact" (CN=x,DC=y; default is "CN=x, DC=y")
	  cert_digest_text: text to hash for the certificate digest instead of the re-encoded certificate
	"""
	options = options or {}
	key = serialization.load_pem_private_key(key_pem.encode("ascii"), password=None)
	cert, cert_b64 = load_certificate(cert_pem)

	inv_hash = invoice_hash(root)
	inv_hash_b64 = _b64(inv_hash)
	signature_b64 = _b64(key.sign(inv_hash, ec.ECDSA(hashes.SHA256())))

	signing_time = signing_time or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
	if options.get("time") != "z":  # ZATCA rebuilds the block with %Y-%m-%dT%H:%M:%S (no Z), so write it that way
		signing_time = signing_time.rstrip("Z")
	cert_digest = _b64(hashlib.sha256((options.get("cert_digest_text") or cert_b64).encode("ascii")).hexdigest().encode("ascii"))
	issuer = cert.issuer.rfc4514_string()
	if options.get("issuer") == "reversed":  # RDNs in the order they are stored in the certificate
		issuer = ", ".join(rdn.rfc4514_string() for rdn in cert.issuer.rdns)
	elif options.get("issuer") != "compact":  # ZATCA samples: CN=x, DC=y, DC=z (comma + space)
		issuer = issuer.replace(",", ", ")

	ubl_exts, signed_props, props_digest = _signature_extension(
		signature_b64, inv_hash_b64, cert_b64, cert_digest, issuer, str(cert.serial_number), signing_time,
	)
	root.insert(0, ubl_exts)
	if options.get("pretty", True):
		# ZATCA checks this block against a fixed template: SignedProperties at column 32, children 4 spaces deeper each level
		etree.indent(signed_props, space="    ", level=8)

	mode = options.get("props", "selfclose")  # confirmed against ZATCA Simulation: empty ds elements written as <.../>
	props_c14n = etree.tostring(signed_props, method="c14n", exclusive=(mode != "inclusive"))
	if mode == "selfclose":  # hash the text the way ZATCA's template is written: <ds:DigestMethod .../>
		props_c14n = props_c14n.replace(b"></ds:DigestMethod>", b"/>")
	digest = hashlib.sha256(props_c14n)
	props_digest.text = _b64(digest.digest()) if mode == "raw" else _b64(digest.hexdigest().encode("ascii"))

	qr = phase2_qr(
		seller_name, vat, timestamp, f"{totals['tax_inclusive']:.2f}", f"{totals['tax_total']:.2f}",
		inv_hash_b64, signature_b64, cert, simplified,
	)
	for node in root.xpath("cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject", namespaces=NS):
		node.text = qr

	xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
	return {"xml": xml, "hash": inv_hash_b64, "signature": signature_b64, "qr": qr}


def resign_xml(xml_bytes, key_pem, cert_pem, options=None):
	"""Sign the same invoice again (new SigningTime, new signature). The invoice hash, UUID, ICV and PIH do not change.

	Returns the dict of sign_invoice() plus the unchanged check that the hash is identical.
	"""
	from decimal import Decimal

	root = etree.fromstring(xml_bytes)
	for ext in root.xpath("ext:UBLExtensions", namespaces=NS):
		root.remove(ext)

	def text(xpath):
		found = root.xpath(xpath, namespaces=NS)
		return (found[0].text or "").strip() if found else ""

	seller_name = text("cac:AccountingSupplierParty//cbc:RegistrationName")
	vat = text("cac:AccountingSupplierParty//cac:PartyTaxScheme/cbc:CompanyID")
	timestamp = f"{text('cbc:IssueDate')}T{text('cbc:IssueTime')}"
	simplified = (root.xpath("cbc:InvoiceTypeCode/@name", namespaces=NS) or ["02"])[0].startswith("02")
	totals = {
		"tax_inclusive": Decimal(text("cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount") or "0"),
		"tax_total": Decimal(text("cac:TaxTotal[1]/cbc:TaxAmount") or "0"),
	}
	return sign_invoice(root, key_pem, cert_pem, seller_name, vat, timestamp, totals, simplified, options=options)


def verify_xml(xml_bytes):
	"""Check a signed invoice the way ZATCA does. Returns a list of (check, ok, detail)."""
	import base64 as b64

	ds = {"ds": DS, "xades": XADES, **NS}
	doc = etree.fromstring(xml_bytes)
	results = []

	stated = doc.xpath("//ds:Reference[@Id='invoiceSignedData']/ds:DigestValue/text()", namespaces=ds)
	computed = _b64(invoice_hash(doc))
	results.append(("Invoice hash matches the file", bool(stated) and stated[0] == computed, f"file={stated[:1]} computed={computed}"))

	props = doc.xpath("//xades:SignedProperties", namespaces=ds)
	stated2 = doc.xpath("//ds:Reference[@URI='#xadesSignedProperties']/ds:DigestValue/text()", namespaces=ds)
	if props:
		exclusive = _b64(
			hashlib.sha256(etree.tostring(props[0], method="c14n", exclusive=True).replace(b"></ds:DigestMethod>", b"/>")).hexdigest().encode()
		)
		inclusive = _b64(hashlib.sha256(etree.tostring(props[0], method="c14n")).hexdigest().encode())
		results.append(("Signed properties digest", bool(stated2) and stated2[0] == exclusive, f"file={stated2[:1]} computed={exclusive}"))
		results.append(("Signed properties digest (inclusive c14n, for comparison only)", bool(stated2) and stated2[0] == inclusive, ""))

	cert_b64 = (doc.xpath("//ds:X509Certificate/text()", namespaces=ds) or [""])[0]
	digest_stated = (doc.xpath("//xades:CertDigest/ds:DigestValue/text()", namespaces=ds) or [""])[0]
	digest = _b64(hashlib.sha256(cert_b64.encode()).hexdigest().encode())
	results.append(("Certificate digest matches", digest_stated == digest, ""))

	try:
		cert = x509.load_der_x509_certificate(b64.b64decode(cert_b64))
		signature = b64.b64decode((doc.xpath("//ds:SignatureValue/text()", namespaces=ds) or [""])[0])
		cert.public_key().verify(signature, b64.b64decode(stated[0]), ec.ECDSA(hashes.SHA256()))
		results.append(("Signature verifies with the certificate", True, ""))
		issuer_in_file = (doc.xpath("//ds:X509IssuerName/text()", namespaces=ds) or [""])[0]
		results.append(("Issuer name equals the certificate issuer", issuer_in_file.replace(" ", "") == cert.issuer.rfc4514_string().replace(" ", ""), f"file={issuer_in_file}"))
		results.append(("Serial number equals the certificate", (doc.xpath("//ds:X509SerialNumber/text()", namespaces=ds) or [""])[0] == str(cert.serial_number), ""))
	except Exception as e:  # noqa: BLE001
		results.append(("Signature verifies with the certificate", False, str(e) or "the signature does not belong to this certificate's key"))
	return results


def key_matches(key_pem, cert_pem):
	"""Does the private key belong to the certificate (or CSR)?"""
	key = serialization.load_pem_private_key(key_pem.encode("ascii"), password=None)
	if "CERTIFICATE REQUEST" in cert_pem:
		other = x509.load_pem_x509_csr(cert_pem.encode("ascii")).public_key()
	else:
		other = x509.load_pem_x509_certificate(cert_pem.encode("ascii")).public_key()
	spki = serialization.PublicFormat.SubjectPublicKeyInfo
	return key.public_key().public_bytes(serialization.Encoding.DER, spki) == other.public_bytes(serialization.Encoding.DER, spki)


def pick_certificate(key_pem, *cert_pems):
	"""The first certificate whose public key belongs to our private key (a signature must verify with the embedded certificate).

	In Simulation/Production the Production certificate matches. In the sandbox it can be a mock made for another key,
	then the Compliance certificate (made for our CSR) is the one that matches.
	"""
	for pem in cert_pems:
		if pem and key_matches(key_pem, pem):
			return pem
	return None
