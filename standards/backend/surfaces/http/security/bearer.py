"""Authorization başlığından taşıyıcı jetonu okur; jetonu doğrulamak yüzeyin işidir (deps.py, kimlik servisi)."""


def bearer(header: str | None) -> str | None:
    """'Bearer <jeton>' -> jeton; başlık yoksa, şema farklıysa ya da jeton boşluk içeriyorsa None."""
    scheme, _, token = (header or "").strip().partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token or any(ch.isspace() for ch in token):
        return None
    return token
