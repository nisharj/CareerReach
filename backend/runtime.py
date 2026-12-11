import hashlib
import hmac
from importlib.metadata import version

HOST = "127.0.0.1"


def app_version() -> str:
    return version("careerreach")


def instance_proof(secret: str, challenge: str) -> str:
    return hmac.new(secret.encode("ascii"), challenge.encode("ascii"), hashlib.sha256).hexdigest()


def browser_grant(secret: str) -> str:
    return instance_proof(secret, "careerreach-browser-bootstrap-v1")
