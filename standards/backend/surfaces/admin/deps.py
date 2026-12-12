"""Bu yüzeye özel bağımlılıklar (FastAPI Depends). Teknik parça çekirdekten gelir (security), feature kuralı burada
servisle uygulanır. admin'in kimliği api'den ayrıdır (SSO, rol): caller burada ayrıca yazılır, rol kapısı eklenir. Ör.:
    def require_role(role: str):
        async def gate(actor: Actor = Depends(caller)) -> Actor:
            if role not in actor.roles:
                raise AppError("admin_forbidden")   # STATUS: 403
            return actor
        return gate
"""
