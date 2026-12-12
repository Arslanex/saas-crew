"""Bu yüzeye özel bağımlılıklar (FastAPI Depends). Teknik parça çekirdekten gelir (security: jeton, imza), feature
kuralı burada servisle uygulanır. Ör.:
    def actor(request: Request, c: Container = Depends(container)) -> Actor:
        return c.<feature>.session(bearer(request.headers.get("authorization")))
"""
