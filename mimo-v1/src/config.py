"""Configurações para a API de consulta ANVISA."""

from typing import Dict

# URLs
BASE_URL = "https://consultas.anvisa.gov.br"
BULARIO_ENDPOINT = "/api/consulta/bulario"
BULA_DOWNLOAD_ENDPOINT = "/api/consulta/medicamentos/arquivo/bula/parecer"

# Headers padrão do browser Chrome 148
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
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "sec-ch-ua": '"Chromium";v="148", "Google Chrome";v="148", "Not/A)Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}

# Categorias regulatorias disponíveis
CATEGORIAS_REGULATORIAS = {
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

# Configurações de request
DEFAULT_TIMEOUT = 30  # segundos
DEFAULT_PAGE_SIZE = 50
DEFAULT_ORDER = "asc"
