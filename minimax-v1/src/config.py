"""Configurações para a API de consulta ANVISA."""

from typing import Dict

BASE_URL: str = "https://consultas.anvisa.gov.br"
BULARIO_ENDPOINT: str = "/api/consulta/bulario"
BULA_DOWNLOAD_ENDPOINT: str = "/api/consulta/medicamentos/arquivo/bula/parecer"

CHROME_148_USER_AGENT: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/148.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS: Dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7,es;q=0.6",
    "Authorization": "Guest",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "If-Modified-Since": "Mon, 26 Jul 1997 05:00:00 GMT",
    "Pragma": "no-cache",
    "Referer": f"{BASE_URL}/",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "User-Agent": CHROME_148_USER_AGENT,
    "sec-ch-ua": '"Chromium";v="148", "Google Chrome";v="148", "Not/A)Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}

CATEGORIAS_REGULATORIAS: Dict[str, int] = {
    "biologicos": 11,
    "cosmeticos": 1,
    "devices": 2,
    "genericos": 3,
    "homeopaticos": 4,
    "insumos": 12,
    "medicamentos": 5,
    "nao_medicamentos": 6,
    "produtos_combinados": 10,
    "produtos_naturais": 7,
    "radiacao": 8,
}

DEFAULT_TIMEOUT: int = 30
DEFAULT_PAGE_SIZE: int = 50
DEFAULT_ORDER: str = "asc"
DEFAULT_PAGE: int = 1

MAX_PAGE_SIZE: int = 100
MIN_PAGE_SIZE: int = 1
MAX_RETRIES: int = 5
RETRY_BACKOFF_FACTOR: float = 0.5
RETRY_STATUS_CODES: tuple = (429, 500, 502, 503, 504)
DEFAULT_MIN_REQUEST_INTERVAL_MS: int = 500

CLOUDFLARE_COOKIE_NAME: str = "cf_clearance"
COOKIE_DOMAIN: str = ".anvisa.gov.br"
