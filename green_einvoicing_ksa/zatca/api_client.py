"""Thin client for the ZATCA Fatoora gateway (onboarding calls only, for now)."""
import base64

import requests
from cryptography import x509

GATEWAY = "https://gw-fatoora.zatca.gov.sa/e-invoicing"
BASES = {
	"Sandbox": f"{GATEWAY}/developer-portal",
	"Simulation": f"{GATEWAY}/simulation",
	"Production": f"{GATEWAY}/core",
}
TIMEOUT = 30
INVOICE_TIMEOUT = 90  # reporting/clearance can be slow; it runs in the background


class ZatcaError(Exception):
	"""`details` carries the full request/response text for the Error Log."""

	def __init__(self, message, details="", temporary=False, rate_limited=False, retry_after=None):
		super().__init__(message)
		self.retry_after = retry_after  # seconds, from the Retry-After header when ZATCA sends one
		self.details = details
		self.temporary = temporary  # worth retrying later
		self.rate_limited = rate_limited  # HTTP 429, does not count as a failed attempt


def _error_text(resp):
	try:
		data = resp.json()
	except ValueError:
		content_type = resp.headers.get("content-type", "")
		return f"HTTP {resp.status_code}: {resp.text[:500]} (content-type: {content_type or 'none'})"

	parts = []
	errors = data.get("errors") if isinstance(data, dict) else None
	if isinstance(errors, list):
		for err in errors:
			if isinstance(err, dict):
				text = f"{err.get('code', '')}: {err.get('message', '')}".strip(": ")
				parts.append(text)
			else:
				parts.append(str(err))
	elif errors:
		parts.append(str(errors))
	if isinstance(data, dict):
		for key in ("message", "dispositionMessage", "error"):
			if data.get(key):
				parts.append(str(data[key]))
	return "; ".join(p for p in parts if p) or f"HTTP {resp.status_code}"


RATE_LIMIT_MESSAGE = (
	"ZATCA's gateway (Cloudflare) is rate limiting this server's IP address (HTTP 429). "
	"Nothing is wrong with the invoice. It will be sent again automatically after a pause."
)


def _retry_after(resp):
	"""Seconds to wait: the larger of the Retry-After header and the body's retry_after (Cloudflare)."""
	waits = []
	try:
		waits.append(int(resp.headers.get("Retry-After", "")))
	except ValueError:
		pass
	try:
		data = resp.json()
		if isinstance(data, dict) and data.get("retry_after"):
			waits.append(int(data["retry_after"]))
	except (ValueError, TypeError):
		pass
	return max(waits) if waits else None


def _raise_if_rate_limited(resp, url, headers):
	if resp.status_code == 429:
		raise ZatcaError(
			RATE_LIMIT_MESSAGE, _describe(url, headers, {"csr": ""}, resp),
			temporary=True, rate_limited=True, retry_after=_retry_after(resp),
		)


def _describe(url, headers, body, resp):
	shown = {k: ("***" if k.lower() == "otp" else v) for k, v in headers.items()}
	return (
		f"POST {url}\nRequest headers: {shown}\nCSR (base64) length: {len(body.get('csr', ''))}\n"
		f"Response: HTTP {resp.status_code}\nResponse headers: {dict(resp.headers)}\n"
		f"Response body: {resp.text[:2000]}"
	)


def request_compliance_csid(environment, csr_pem, otp):
	"""POST /compliance. Returns the gateway's JSON (requestID, binarySecurityToken, secret)."""
	url = f"{BASES[environment]}/compliance"
	headers = {
		"Accept": "application/json",
		"Accept-Language": "en",
		"Accept-Version": "V2",
		"Content-Type": "application/json",
		"OTP": str(otp),
	}
	body = {"csr": base64.b64encode(csr_pem.encode("ascii")).decode("ascii")}

	try:
		resp = requests.post(url, json=body, headers=headers, timeout=TIMEOUT)
	except requests.RequestException as e:
		raise ZatcaError(f"Could not reach ZATCA ({environment}): {e}") from e

	_raise_if_rate_limited(resp, url, headers)
	if resp.status_code != 200:
		raise ZatcaError(_error_text(resp), _describe(url, headers, body, resp))

	data = resp.json()
	if not (data.get("binarySecurityToken") and data.get("secret")):
		raise ZatcaError(f"ZATCA did not return a certificate: {_error_text(resp)}")
	return data


def token_to_pem(binary_security_token):
	"""The gateway returns base64(base64 certificate body). Convert to a PEM certificate."""
	body = base64.b64decode(binary_security_token).decode("ascii").strip()
	lines = [body[i : i + 64] for i in range(0, len(body), 64)]
	return "-----BEGIN CERTIFICATE-----\n" + "\n".join(lines) + "\n-----END CERTIFICATE-----\n"


def certificate_expiry(pem):
	cert = x509.load_pem_x509_certificate(pem.encode("ascii"))
	expiry = getattr(cert, "not_valid_after_utc", None) or cert.not_valid_after
	return expiry.replace(tzinfo=None)


def _basic(token, secret):
	return "Basic " + base64.b64encode(f"{token}:{secret}".encode("ascii")).decode("ascii")


def _auth_headers(token, secret):
	return {
		"Accept": "application/json",
		"Accept-Language": "en",
		"Accept-Version": "V2",
		"Content-Type": "application/json",
		"Authorization": _basic(token, secret),
	}


def _messages(items):
	out = []
	for m in items or []:
		if isinstance(m, dict):
			out.append(f"{m.get('code', '')}: {m.get('message', '')}".strip(": "))
		else:
			out.append(str(m))
	return out


def check_compliance_invoice(environment, token, secret, invoice_hash, uuid_, xml_bytes):
	"""POST /compliance/invoices. Returns dict(status, errors, warnings). A rejected invoice is a result, not an exception."""
	url = f"{BASES[environment]}/compliance/invoices"
	headers = _auth_headers(token, secret)
	body = {
		"invoiceHash": invoice_hash,
		"uuid": uuid_,
		"invoice": base64.b64encode(xml_bytes).decode("ascii"),
	}
	try:
		resp = requests.post(url, json=body, headers=headers, timeout=TIMEOUT)
	except requests.RequestException as e:
		raise ZatcaError(f"Could not reach ZATCA ({environment}): {e}") from e

	_raise_if_rate_limited(resp, url, headers)
	if resp.status_code in (401, 403, 404, 500, 502, 503):
		raise ZatcaError(_error_text(resp), _describe(url, headers, {"csr": ""}, resp))

	try:
		data = resp.json()
	except ValueError:
		data = {}
	results = data.get("validationResults") or {}
	errors = _messages(results.get("errorMessages"))
	warnings = _messages(results.get("warningMessages"))
	status = results.get("status") or ("PASS" if resp.status_code == 200 else "ERROR")
	if resp.status_code not in (200, 202) and not errors:
		errors = [_error_text(resp)]
	return {"status": status, "errors": errors, "warnings": warnings, "http": resp.status_code}


def request_production_csid(environment, token, secret, compliance_request_id):
	"""POST /production/csids. Returns the gateway's JSON (requestID, binarySecurityToken, secret)."""
	url = f"{BASES[environment]}/production/csids"
	headers = _auth_headers(token, secret)
	body = {"compliance_request_id": str(compliance_request_id)}
	try:
		resp = requests.post(url, json=body, headers=headers, timeout=TIMEOUT)
	except requests.RequestException as e:
		raise ZatcaError(f"Could not reach ZATCA ({environment}): {e}") from e
	_raise_if_rate_limited(resp, url, headers)
	if resp.status_code != 200:
		raise ZatcaError(_error_text(resp), _describe(url, headers, {"csr": ""}, resp))
	data = resp.json()
	if not (data.get("binarySecurityToken") and data.get("secret")):
		raise ZatcaError(f"ZATCA did not return a production certificate: {_error_text(resp)}")
	return data


def post_invoice(environment, token, secret, mode, invoice_hash, uuid_, xml_bytes):
	"""Report (simplified) or clear (standard) one invoice with the PRODUCTION CSID.

	Returns dict(http, status, errors, warnings, cleared_xml). Raises ZatcaError for network/server/auth problems.
	"""
	path = "invoices/clearance/single" if mode == "clearance" else "invoices/reporting/single"
	url = f"{BASES[environment]}/{path}"
	headers = _auth_headers(token, secret)
	headers["Clearance-Status"] = "1" if mode == "clearance" else "0"
	body = {
		"invoiceHash": invoice_hash,
		"uuid": uuid_,
		"invoice": base64.b64encode(xml_bytes).decode("ascii"),
	}
	try:
		resp = requests.post(url, json=body, headers=headers, timeout=INVOICE_TIMEOUT)
	except requests.RequestException as e:
		raise ZatcaError(f"Could not reach ZATCA ({environment}): {e}", temporary=True) from e

	_raise_if_rate_limited(resp, url, headers)
	if resp.status_code in (500, 502, 503, 504):
		raise ZatcaError(_error_text(resp), _describe(url, headers, {"csr": ""}, resp), temporary=True)
	if resp.status_code in (401, 403, 404):
		raise ZatcaError(
			f"{_error_text(resp)} (check that the Production CSID is valid and not expired)",
			_describe(url, headers, {"csr": ""}, resp),
		)

	try:
		data = resp.json()
	except ValueError:
		data = {}
	results = data.get("validationResults") or {}
	errors = _messages(results.get("errorMessages"))
	warnings = _messages(results.get("warningMessages"))
	status = results.get("status") or ("PASS" if resp.status_code in (200, 202) else "ERROR")
	if resp.status_code not in (200, 202) and not errors:
		errors = [_error_text(resp)]

	cleared = None
	if data.get("clearedInvoice"):
		cleared = base64.b64decode(data["clearedInvoice"])
	return {
		"http": resp.status_code,
		"status": status,
		"errors": errors,
		"warnings": warnings,
		"cleared_xml": cleared,
		"reporting_status": data.get("reportingStatus"),
		"clearance_status": data.get("clearanceStatus"),
	}
