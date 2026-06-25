"""Exceções customizadas para o cliente ANVISA."""


class ANVISAError(Exception):
    """Exceção genérica para erros da API ANVISA."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class CloudflareBlockedError(ANVISAError):
    """Exceção quando o request é bloqueado pelo Cloudflare."""

    def __init__(self, message: str = "Requisição bloqueada pelo Cloudflare"):
        super().__init__(message, status_code=403)


class CookieExpiredError(ANVISAError):
    """Exceção quando o cookie cf_clearance expirou."""

    def __init__(self, message: str = "Cookie cf_clearance expirado. Atualize o cookie."):
        super().__init__(message, status_code=401)


class APIResponseError(ANVISAError):
    """Exceção para erros de resposta da API."""

    def __init__(self, message: str, status_code: int, response_body: str | None = None):
        super().__init__(message, status_code)
        self.response_body = response_body
