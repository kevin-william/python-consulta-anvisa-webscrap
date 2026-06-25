"""Exceções customizadas para o cliente ANVISA."""

from typing import Optional


class ANVISAError(Exception):
    """Exceção genérica para erros da API ANVISA."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code

    def __repr__(self) -> str:
        if self.status_code is not None:
            return f"{self.__class__.__name__}(message={self.args[0]!r}, status_code={self.status_code})"
        return f"{self.__class__.__name__}(message={self.args[0]!r})"


class CloudflareBlockedError(ANVISAError):
    """Exceção quando o request é bloqueado pelo Cloudflare (HTTP 403)."""

    def __init__(self, message: str = "Requisição bloqueada pelo Cloudflare"):
        super().__init__(message, status_code=403)


class CookieExpiredError(ANVISAError):
    """Exceção quando o cookie cf_clearance expirou (HTTP 401)."""

    def __init__(
        self,
        message: str = "Cookie cf_clearance expirado. Atualize o cookie no navegador.",
    ):
        super().__init__(message, status_code=401)


class APIResponseError(ANVISAError):
    """Exceção para erros de resposta da API."""

    def __init__(
        self,
        message: str,
        status_code: int,
        response_body: Optional[str] = None,
    ):
        super().__init__(message, status_code)
        self.response_body = response_body


class InvalidJSONError(APIResponseError):
    """Exceção quando a resposta da API não é um JSON válido."""

    def __init__(
        self,
        response_body: str = "",
        message: str = "Resposta não é JSON válido",
    ):
        super().__init__(message, status_code=200, response_body=response_body)


class ConnectionError(ANVISAError):
    """Exceção para erros de rede (timeout, conexão recusada, DNS, etc.)."""

    def __init__(self, message: str = "Erro de conexão com a API ANVISA"):
        super().__init__(message, status_code=None)
