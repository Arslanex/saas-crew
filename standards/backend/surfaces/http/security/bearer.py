"""Authorization başlığından taşıyıcı jetonu okur; jetonu doğrulamak yüzeyin işidir (deps.py)."""


def bearer(header: str | None) -> str | None:
    """'Bearer <jeton>' -> jeton; başlık yoksa ya da biçim farklıysa None."""
    scheme, _, token = (header or "").strip().partition(" ")
    return (token.strip() or None) if scheme.lower() == "bearer" else None
