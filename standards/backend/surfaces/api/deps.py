"""Bu yüzeye özel bağımlılıklar (FastAPI Depends). Teknik parça çekirdekten gelir (security), feature kuralı burada
servisle uygulanır. Ör.:
    from app.interface.http.security.bearer import bearer

    async def caller(request: Request, c: Container = Depends(container)) -> Actor:
        who = await c.identity.authenticate(bearer(request.headers.get("authorization")))
        return Actor(id=who.id, tenant_id=who.tenant_id, roles=frozenset(who.roles))
bearer jeton yoksa None döner; kimlik servisi None'ı "kimliksiz" hata koduna çevirir (STATUS: 401).
"""
