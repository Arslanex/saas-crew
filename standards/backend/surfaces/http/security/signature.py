"""Gelen isteğin HMAC imzası (webhook sağlayıcıları): gövde ham baytlarla, sabit zamanlı karşılaştırmayla doğrulanır.
Yalnız onaltılık (hex) imza; base64 ya da zaman damgalı biçim (t=...,v1=...) sağlayıcı dosyasında ayrıştırılır,
karşılaştırma yine buradan yapılır. Tekrar oynatma (replay) penceresi webhooks yüzeyinin ara katmanıdır."""
import hmac

ALGORITHMS = {"sha256", "sha512", "sha1"}


def valid_hmac(secret: bytes, body: bytes, signature: str | None, algorithm: str = "sha256") -> bool:
    """İmza onaltılık ve isteğe bağlı '<algoritma>=' önekli olabilir (ör. 'sha256=ab12...')."""
    if algorithm not in ALGORITHMS:
        raise ValueError(f"desteklenmeyen algoritma: {algorithm}")
    if not secret or not signature:
        return False
    given = signature.strip().lower().removeprefix(f"{algorithm}=")
    if not given.isascii():   # compare_digest ASCII dışı dizgede hata verir
        return False
    return hmac.compare_digest(hmac.new(secret, body, algorithm).hexdigest(), given)
