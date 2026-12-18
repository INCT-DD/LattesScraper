import re
from urllib.parse import urlsplit


BASE_URL = "https://busca-cv-lattes.cnpq.br/curriculo/"


def extract_lattes_id(url: str) -> str:
    """Extract and validate a 16-digit Lattes identifier."""

    if not isinstance(url, str) or not url.strip():
        raise ValueError("Lattes URL cannot be empty.")

    parsed = urlsplit(url.strip())

    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Unsupported URL scheme.")

    host = parsed.netloc.lower()

    if host == "lattes.cnpq.br":
        pattern = r"/([0-9]{16})/?"

    elif host == "busca-cv-lattes.cnpq.br":
        pattern = r"/curriculo/([0-9]{16})/?"

    else:
        raise ValueError("Invalid Lattes domain.")

    match = re.fullmatch(pattern, parsed.path)

    if not match:
        raise ValueError("Invalid Lattes identifier.")

    return match.group(1)


def normalize_lattes_url(url: str) -> str:
    """Return the canonical public curriculum URL."""

    return f"{BASE_URL}{extract_lattes_id(url)}"
