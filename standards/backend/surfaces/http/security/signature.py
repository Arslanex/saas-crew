"""Gelen isteğin HMAC imzası (webhook sağlayıcıları): gövde ham baytlarla, sabit zamanlı karşılaştırmayla doğrulanır."""
import hashlib
import hmac


def valid_hmac(secret: bytes, body: bytes, signature: str | None, algorithm: str = "sha256") -> bool:
    """İmza onaltılık (hex) ve isteğe bağlı '<algoritma>=' önekli olabilir (ör. 'sha256=ab12...')."""
    if not secret or not signature:
        return False
    given = signature.strip().removeprefix(f"{algorithm}=")
    if not given.isascii():   # compare_digest ASCII dışı dizgede hata verir
        return False
    expected = hmac.new(secret, body, getattr(hashlib, algorithm)).hexdigest()
    return hmac.compare_digest(expected, given.lower())
