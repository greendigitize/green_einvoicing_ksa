"""CSR generation for the ZATCA onboarding (secp256k1, ZATCA extensions)."""
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ObjectIdentifier

try:  # private helper, used only to force UTF8String for values such as "1-A|2-B|3-uuid"
	from cryptography.x509.name import _ASN1Type
except ImportError:  # pragma: no cover
	_ASN1Type = None

OID_TEMPLATE_NAME = ObjectIdentifier("1.3.6.1.4.1.311.20.2")
OID_REGISTERED_ADDRESS = ObjectIdentifier("2.5.4.26")

TEMPLATE_NAMES = {
	"Sandbox": "TSTZATCA-Code-Signing",
	"Simulation": "PREZATCA-Code-Signing",
	"Production": "ZATCA-Code-Signing",
}

SOLUTION_NAME = "GreenEInvoicingKSA"


def _attr(oid, value):
	if _ASN1Type is not None:
		try:
			return x509.NameAttribute(oid, value, _type=_ASN1Type.UTF8String)
		except Exception:
			pass
	return x509.NameAttribute(oid, value)


def _printable_string_der(value):
	data = value.encode("ascii")
	if len(data) > 127:
		raise ValueError("template name too long")
	return bytes([0x13, len(data)]) + data


def generate_csr(
	*,
	environment,
	vat_number,
	organization,
	branch,
	egs_name,
	industry,
	invoice_types,
	address,
	model="ERPNext",
):
	"""Return (private_key_pem, csr_pem, egs_uuid)."""
	key = ec.generate_private_key(ec.SECP256K1())
	egs_uuid = str(uuid.uuid4())

	subject = x509.Name(
		[
			x509.NameAttribute(NameOID.COUNTRY_NAME, "SA"),
			_attr(NameOID.ORGANIZATIONAL_UNIT_NAME, branch),
			_attr(NameOID.ORGANIZATION_NAME, organization),
			_attr(NameOID.COMMON_NAME, egs_name),
		]
	)

	alt_name = x509.Name(
		[
			# ZATCA's "SN" is OpenSSL's short name for *surname* (2.5.4.4), not serialNumber (2.5.4.5)
			_attr(NameOID.SURNAME, f"1-{SOLUTION_NAME}|2-{model}|3-{egs_uuid}"),
			_attr(NameOID.USER_ID, vat_number),
			_attr(NameOID.TITLE, invoice_types),
			_attr(OID_REGISTERED_ADDRESS, address),
			_attr(NameOID.BUSINESS_CATEGORY, industry),
		]
	)

	csr = (
		x509.CertificateSigningRequestBuilder()
		.subject_name(subject)
		.add_extension(
			x509.UnrecognizedExtension(OID_TEMPLATE_NAME, _printable_string_der(TEMPLATE_NAMES[environment])),
			critical=False,
		)
		.add_extension(x509.SubjectAlternativeName([x509.DirectoryName(alt_name)]), critical=False)
		.sign(key, hashes.SHA256())
	)

	private_pem = key.private_bytes(
		serialization.Encoding.PEM,
		serialization.PrivateFormat.TraditionalOpenSSL,
		serialization.NoEncryption(),
	).decode("ascii")
	csr_pem = csr.public_bytes(serialization.Encoding.PEM).decode("ascii")
	return private_pem, csr_pem, egs_uuid
