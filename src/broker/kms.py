"""Environment CMK wiring (srd.md section 11.2; R-025; OD-6, OD-23).

One data CMK per environment (not per tenant) plus one asymmetric signing CMK.
Key ids come from the environment; no key literal in source. TLS is required on
every client endpoint.
"""

import os

DATA_KEY_ENV = "GROUNDGATE_DATA_KEY_ID"
SIGN_KEY_ENV = "GROUNDGATE_SIGN_KEY_ID"


class TlsRequired(Exception):
    pass


def data_key_id() -> str:
    return os.environ.get(DATA_KEY_ENV, "alias/groundgate-data-dev")


def sign_key_id() -> str:
    return os.environ.get(SIGN_KEY_ENV, "alias/groundgate-sign-dev")


def require_tls(endpoint: str) -> str:
    if endpoint.startswith("https://"):
        return endpoint
    if endpoint.startswith(("http://localhost", "http://127.0.0.1")):
        return endpoint  # local emulation only (DynamoDB Local, test fixtures)
    raise TlsRequired(f"endpoint must use TLS: {endpoint}")


# Key usage separation (OD-23): the asymmetric sign key can Sign/Verify only;
# it can never Encrypt. The data key Encrypt/Decrypts but never signs.
KEY_ALLOWED_OPS = {
    "data": {"Encrypt", "Decrypt", "GenerateDataKey"},
    "sign": {"Sign", "Verify"},
}
