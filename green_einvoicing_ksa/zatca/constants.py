import base64
import hashlib

# True: an onboarded company signs and sends its invoices to ZATCA (Phase 2).
SUBMISSION_READY = True

# Previous Invoice Hash of the very first invoice: base64(sha256-hex("0"))
PIH_FIRST = base64.b64encode(hashlib.sha256(b"0").hexdigest().encode()).decode()
