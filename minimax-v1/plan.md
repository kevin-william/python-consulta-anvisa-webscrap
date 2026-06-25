# Plano Completo: Consulta ANVISA Bulario + Download Bulas

## Visão Geral

Projeto Python para consultar a API do bulário da ANVISA e baixar bulas (PDFs).
Protegido por **Cloudflare** + **Dynatrace**. Cookies obtidos manualmente do navegador.

---

## Estrutura do Projeto

```
python-consulta-anvisa-webscrap/
├── src/
│   ├── __init__.py          # vazio
│   ├── config.py            # URLs, headers, constantes
│   ├── exceptions.py        # Exceções customizadas
│   ├── models.py            # Dataclasses (Medicamento, BularioRequest, etc.)
│   └── client.py            # ANVISAClient - classe principal
├── tests/
│   ├── __init__.py          # vazio
│   └── test_client.py       # 18 testes unitários
├── requirements.txt         # dependências
├── main.py                  # exemplo de uso
├── plan.md                  # este arquivo
└── readme.md                # documentação
```

---

## Arquivo 1: requirements.txt

```
requests>=2.31.0
pydantic>=2.0.0
```

---

## Arquivo 2: src/__init__.py

```python
# vazio
```

---

## Arquivo 3: src/config.py

```python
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
```

---

## Arquivo 4: src/exceptions.py

```python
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
```

---

## Arquivo 5: src/models.py

```python
"""Modelos de dados para a API de consulta ANVISA."""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional


class CategoriaRegulatoria(IntEnum):
    """Categorias regulatorias de produtos na ANVISA."""

    COSMETICOS = 1
    DEVICES = 2
    GENERICOS = 3
    HOMEOPATICOS = 4
    MEDICAMENTOS = 5
    NAO_MEDICAMENTOS = 6
    PRODUTOS_NATURAIS = 7
    RADIACAO = 8
    PRODUTOS_COMBINADOS = 10
    BIOLOGICOS = 11
    INSUMOS = 12


@dataclass
class BularioRequest:
    """Parâmetros para consulta ao bulário da ANVISA."""

    page: int = 1
    count: int = 50
    order: str = "asc"
    categorias_regulatorias: List[int] = field(
        default_factory=lambda: [
            CategoriaRegulatoria.BIOLOGICOS,
            CategoriaRegulatoria.COSMETICOS,
            CategoriaRegulatoria.DEVICES,
            CategoriaRegulatoria.GENERICOS,
            CategoriaRegulatoria.HOMEOPATICOS,
            CategoriaRegulatoria.INSUMOS,
            CategoriaRegulatoria.MEDICAMENTOS,
            CategoriaRegulatoria.NAO_MEDICAMENTOS,
            CategoriaRegulatoria.PRODUTOS_COMBINADOS,
            CategoriaRegulatoria.PRODUTOS_NATURAIS,
            CategoriaRegulatoria.RADIACAO,
        ]
    )
    column: str = ""

    def to_query_params(self) -> Dict[str, str]:
        """Converte os parâmetros para query string format."""
        params = {
            "column": self.column,
            "count": str(self.count),
            "filter[categoriasRegulatorias]": ",".join(
                str(c) for c in self.categorias_regulatorias
            ),
            "order": self.order,
            "page": str(self.page),
        }
        return params


@dataclass
class Medicamento:
    """Modelo para um medicamento retornado pela API."""

    numero: str | None = None
    nome: str | None = None
    principio_ativo: str | None = None
    empresa: str | None = None
    categoria: str | None = None
    data_publicacao: str | None = None
    status: str | None = None
    id_bula_paciente: str | None = None
    id_bula_profissional: str | None = None
    dados_extras: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> "Medicamento":
        """Cria uma instância a partir dos dados da API."""
        campos_conhecidos = {
            "numero", "nome", "principioAtivo", "empresa",
            "categoria", "dataPublicacao", "status",
            "idBulaPacienteProtegido", "idBulaProfissionalProtegido",
        }
        return cls(
            numero=str(data.get("numero", "")),
            nome=data.get("nome", ""),
            principio_ativo=data.get("principioAtivo", ""),
            empresa=data.get("empresa", ""),
            categoria=data.get("categoria", ""),
            data_publicacao=data.get("dataPublicacao", ""),
            status=data.get("status", ""),
            id_bula_paciente=str(data.get("idBulaPacienteProtegido", "")) or None,
            id_bula_profissional=str(data.get("idBulaProfissionalProtegido", "")) or None,
            dados_extras={k: v for k, v in data.items() if k not in campos_conhecidos},
        )

    @property
    def tem_bula_paciente(self) -> bool:
        """Verifica se há bula do paciente disponível."""
        return self.id_bula_paciente is not None

    @property
    def tem_bula_profissional(self) -> bool:
        """Verifica se há bula do profissional disponível."""
        return self.id_bula_profissional is not None


@dataclass
class BularioResponse:
    """Resposta da API de consulta ao bulário."""

    medicamentos: List[Medicamento] = field(default_factory=list)
    total_registros: int = 0
    pagina_atual: int = 1
    total_paginas: int = 1
    dados_brutos: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> "BularioResponse":
        """Cria uma instância a partir da resposta da API."""
        medicamentos_raw = data.get("content", [])
        medicamentos = [
            Medicamento.from_api_response(m) for m in medicamentos_raw
        ]

        total_elements = data.get("totalElements", 0)
        page_size = data.get("size", 50)
        total_pages = (total_elements + page_size - 1) // page_size if page_size > 0 else 1

        return cls(
            medicamentos=medicamentos,
            total_registros=total_elements,
            pagina_atual=data.get("number", 0) + 1,
            total_paginas=total_pages,
            dados_brutos=data,
        )

    @property
    def tem_proxima_pagina(self) -> bool:
        """Verifica se há próxima página disponível."""
        return self.pagina_atual < self.total_paginas
```

---

## Arquivo 6: src/client.py

```python
"""Cliente para a API de consulta ANVISA."""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from .config import (
    BULARIO_ENDPOINT,
    BASE_URL,
    BULA_DOWNLOAD_ENDPOINT,
    DEFAULT_HEADERS,
    DEFAULT_ORDER,
    DEFAULT_PAGE_SIZE,
    DEFAULT_TIMEOUT,
)
from .exceptions import (
    ANVISAError,
    APIResponseError,
    CloudflareBlockedError,
    CookieExpiredError,
)
from .models import BularioRequest, BularioResponse, Medicamento

logger = logging.getLogger(__name__)


class ANVISAClient:
    """Cliente para consultar o bulário da ANVISA."""

    def __init__(
        self,
        cf_clearance: str,
        dt_cookies: Optional[Dict[str, str]] = None,
        user_agent: Optional[str] = None,
        timeout: int = DEFAULT_TIMEOUT,
    ):
        """
        Inicializa o cliente ANVISA.

        Args:
            cf_clearance: Cookie cf_clearance do Cloudflare
            dt_cookies: Cookies do Dynatrace (dtPC, dtSA, etc.)
            user_agent: User-Agent customizado
            timeout: Timeout das requisições em segundos
        """
        self.session = requests.Session()
        self.timeout = timeout

        # Headers
        self.session.headers.update(DEFAULT_HEADERS)
        if user_agent:
            self.session.headers["User-Agent"] = user_agent

        # Cookies Cloudflare
        self.session.cookies.set("cf_clearance", cf_clearance, domain=".anvisa.gov.br")

        # Cookies Dynatrace
        if dt_cookies:
            for name, value in dt_cookies.items():
                self.session.cookies.set(name, value, domain=".anvisa.gov.br")

        logger.info("Cliente ANVISA inicializado")

    def consultar_bulario(self, request: BularioRequest) -> BularioResponse:
        """
        Consulta o bulário da ANVISA.

        Args:
            request: Parâmetros da consulta

        Returns:
            Resposta com a lista de medicamentos

        Raises:
            CloudflareBlockedError: Se bloqueado pelo Cloudflare
            CookieExpiredError: Se o cookie expirou
            APIResponseError: Se houver erro na API
        """
        url = f"{BASE_URL}{BULARIO_ENDPOINT}"
        params = request.to_query_params()

        logger.info(f"Consultando bulário: página {request.page}")

        try:
            response = self.session.get(
                url,
                params=params,
                timeout=self.timeout,
            )
        except requests.RequestException as e:
            raise ANVISAError(f"Erro de conexão: {e}")

        # Tratar erros HTTP
        if response.status_code == 403:
            raise CloudflareBlockedError()
        elif response.status_code == 401:
            raise CookieExpiredError()
        elif response.status_code != 200:
            raise APIResponseError(
                message=f"Erro HTTP {response.status_code}",
                status_code=response.status_code,
                response_body=response.text[:500],
            )

        # Parsear resposta
        try:
            data = response.json()
        except json.JSONDecodeError:
            raise APIResponseError(
                message="Resposta não é JSON válido",
                status_code=response.status_code,
                response_body=response.text[:500],
            )

        logger.info(f"Resposta recebida com sucesso")
        return BularioResponse.from_api_response(data)

    def download_bula(self, id_bula: str) -> bytes:
        """
        Faz o download de uma bula (PDF) pelo ID.

        Args:
            id_bula: ID da bula (idBulaPacienteProtegido ou idBulaProfissionalProtegido)

        Returns:
            Conteúdo do arquivo PDF em bytes

        Raises:
            CloudflareBlockedError: Se bloqueado pelo Cloudflare
            CookieExpiredError: Se o cookie expirou
            APIResponseError: Se houver erro na API
        """
        url = f"{BASE_URL}{BULA_DOWNLOAD_ENDPOINT}/{id_bula}/"

        logger.info(f"Baixando bula: {id_bula}")

        try:
            response = self.session.get(
                url,
                params={"Authorization": ""},
                timeout=self.timeout,
            )
        except requests.RequestException as e:
            raise ANVISAError(f"Erro de conexão: {e}")

        # Tratar erros HTTP
        if response.status_code == 403:
            raise CloudflareBlockedError()
        elif response.status_code == 401:
            raise CookieExpiredError()
        elif response.status_code != 200:
            raise APIResponseError(
                message=f"Erro HTTP {response.status_code}",
                status_code=response.status_code,
                response_body=response.text[:500],
            )

        logger.info(f"Bula {id_bula} baixada: {len(response.content)} bytes")
        return response.content

    def download_bulas_medicamento(
        self,
        medicamento: Medicamento,
        diretorio: str | Path,
    ) -> List[Path]:
        """
        Baixa todas as bulas de um medicamento.

        Args:
            medicamento: Objeto medicamento com IDs de bula
            diretorio: Diretório para salvar os PDFs

        Returns:
            Lista de caminhos dos arquivos baixados
        """
        diretorio = Path(diretorio)
        diretorio.mkdir(parents=True, exist_ok=True)

        arquivos: List[Path] = []
        nome_seguro = (medicamento.nome or "medicamento").replace(" ", "_").replace("/", "_")

        if medicamento.tem_bula_paciente:
            try:
                conteudo = self.download_bula(medicamento.id_bula_paciente)
                arquivo = diretorio / f"{nome_seguro}_paciente.pdf"
                arquivo.write_bytes(conteudo)
                arquivos.append(arquivo)
                logger.info(f"Bula paciente salva: {arquivo}")
            except ANVISAError as e:
                logger.warning(f"Erro ao baixar bula paciente: {e}")

        if medicamento.tem_bula_profissional:
            try:
                conteudo = self.download_bula(medicamento.id_bula_profissional)
                arquivo = diretorio / f"{nome_seguro}_profissional.pdf"
                arquivo.write_bytes(conteudo)
                arquivos.append(arquivo)
                logger.info(f"Bula profissional salva: {arquivo}")
            except ANVISAError as e:
                logger.warning(f"Erro ao baixar bula profissional: {e}")

        return arquivos

    def listar_todas_paginas(
        self,
        request: Optional[BularioRequest] = None,
        max_paginas: Optional[int] = None,
    ) -> List[Medicamento]:
        """
        Lista todas as páginas de medicamentos.

        Args:
            request: Parâmetros da consulta (opcional)
            max_paginas: Número máximo de páginas a buscar (None = todas)

        Returns:
            Lista completa de medicamentos
        """
        if request is None:
            request = BularioRequest()

        todos_medicamentos: List[Medicamento] = []
        pagina = 1

        while True:
            request.page = pagina
            resposta = self.consultar_bulario(request)
            todos_medicamentos.extend(resposta.medicamentos)

            logger.info(
                f"Página {pagina}/{resposta.total_paginas}: "
                f"{len(resposta.medicamentos)} medicamentos"
            )

            if not resposta.tem_proxima_pagina:
                break

            if max_paginas and pagina >= max_paginas:
                logger.info(f"Limite de {max_paginas} páginas atingido")
                break

            pagina += 1

        logger.info(f"Total: {len(todos_medicamentos)} medicamentos")
        return todos_medicamentos

    def salvar_json(
        self,
        medicamentos: List[Medicamento],
        caminho: str | Path,
    ) -> None:
        """
        Salva a lista de medicamentos em arquivo JSON.

        Args:
            medicamentos: Lista de medicamentos
            caminho: Caminho do arquivo de saída
        """
        caminho = Path(caminho)
        caminho.parent.mkdir(parents=True, exist_ok=True)

        dados = [
            {
                "numero": m.numero,
                "nome": m.nome,
                "principio_ativo": m.principio_ativo,
                "empresa": m.empresa,
                "categoria": m.categoria,
                "data_publicacao": m.data_publicacao,
                "status": m.status,
                "id_bula_paciente": m.id_bula_paciente,
                "id_bula_profissional": m.id_bula_profissional,
                **m.dados_extras,
            }
            for m in medicamentos
        ]

        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)

        logger.info(f"Dados salvos em {caminho}: {len(dados)} registros")

    def fechar(self) -> None:
        """Fecha a sessão HTTP."""
        self.session.close()
        logger.info("Sessão fechada")

    def __enter__(self) -> "ANVISAClient":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.fechar()
```

---

## Arquivo 7: main.py

```python
"""Exemplo de uso do cliente ANVISA."""

import logging
from datetime import datetime

from src.client import ANVISAClient
from src.models import BularioRequest, CategoriaRegulatoria

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)


def main():
    # ============================================================
    # COLE SEU cf_clearance AQUI (obtido do navegador)
    # ============================================================
    CF_CLEARANCE = "SEU_CF_CLEARANCE_AQUI"

    # Cookies Dynatrace (opcionais, mas recomendados)
    DT_COOKIES = {
        "dtPCw5fdz9p6": "10$426108550_588h37vMHKNTJMFWIMFHVTMTUUCSQUTDUNIHDHO-0e0",
        "dtSaw5fdz9p6": "-",
        "dtCookiew5fdz9p6": "v_4_srv_10_sn_03FA86C3EA81D6E2AB33F5E9B4A464F0_perc_100000_ol_0_mul_1_app-3Ad081cf9c0b484862_1_app-3A70d59aa21861f7ba_1",
        "rxVisitorw5fdz9p6": "1780626108551N4VL53E3NVI7GESM2ULT90IPKC4E14GG",
        "_cfuvid": "k4erHUVK_2nHXQUV07tvN1IKtrc5gp1i89hQYNz3Hx4-1780626146.06371-1.0.1.1-5t.tES4h4FQHXsKKpPIEsGTis1axOjYwdhpl2ovqZ9E",
        "rxvtw5fdz9p6": "1780628010997|1780626108552",
    }

    # Criar request com categorias específicas
    request = BularioRequest(
        page=1,
        count=50,
        order="asc",
        categorias_regulatorias=[
            CategoriaRegulatoria.MEDICAMENTOS,
            CategoriaRegulatoria.GENERICOS,
        ],
    )

    # Usar o cliente com context manager
    with ANVISAClient(
        cf_clearance=CF_CLEARANCE,
        dt_cookies=DT_COOKIES,
    ) as client:
        try:
            # Consultar primeira página
            resposta = client.consultar_bulario(request)

            print(f"Total de registros: {resposta.total_registros}")
            print(f"Página atual: {resposta.pagina_atual}")
            print(f"Total de páginas: {resposta.total_paginas}")
            print(f"Medicamentos nesta página: {len(resposta.medicamentos)}")
            print("-" * 80)

            # Listar medicamentos com seus IDs de bula
            for i, med in enumerate(resposta.medicamentos[:10], 1):
                print(f"{i}. {med.nome}")
                print(f"   Empresa: {med.empresa}")
                print(f"   Bula Paciente: {'Sim' if med.tem_bula_paciente else 'Não'}")
                print(f"   Bula Profissional: {'Sim' if med.tem_bula_profissional else 'Não'}")
                print()

            # Salvar dados em JSON
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            arquivo_json = f"data/bulario_{timestamp}.json"
            client.salvar_json(resposta.medicamentos, arquivo_json)
            print(f"\nDados salvos em: {arquivo_json}")

            # ============================================================
            # Exemplo: Baixar bulas do primeiro medicamento que tem bula
            # ============================================================
            print("\n--- Download de Bulas ---")
            for med in resposta.medicamentos:
                if med.tem_bula_paciente or med.tem_bula_profissional:
                    print(f"\nBaixando bulas de: {med.nome}")
                    arquivos = client.download_bulas_medicamento(med, "bula_pdfs")
                    for arquivo in arquivos:
                        print(f"  Salvo: {arquivo}")
                    break

        except Exception as e:
            print(f"Erro: {e}")


if __name__ == "__main__":
    main()
```

---

## Arquivo 8: tests/__init__.py

```python
# vazio
```

---

## Arquivo 9: tests/test_client.py

```python
"""Testes para o cliente ANVISA."""

import json
from unittest.mock import MagicMock, patch

import pytest

from src.client import ANVISAClient
from src.exceptions import (
    ANVISAError,
    APIResponseError,
    CloudflareBlockedError,
    CookieExpiredError,
)
from src.models import BularioRequest, BularioResponse, CategoriaRegulatoria, Medicamento


class TestBularioRequest:
    """Testes para o modelo BularioRequest."""

    def test_to_query_params_default(self):
        request = BularioRequest()
        params = request.to_query_params()

        assert params["page"] == "1"
        assert params["count"] == "50"
        assert params["order"] == "asc"
        assert "filter[categoriasRegulatorias]" in params

    def test_to_query_params_custom(self):
        request = BularioRequest(
            page=2,
            count=100,
            order="desc",
            categorias_regulatorias=[5, 3],
        )
        params = request.to_query_params()

        assert params["page"] == "2"
        assert params["count"] == "100"
        assert params["order"] == "desc"
        assert params["filter[categoriasRegulatorias]"] == "5,3"


class TestMedicamento:
    """Testes para o modelo Medicamento."""

    def test_from_api_response(self):
        data = {
            "numero": "12345",
            "nome": "Paracetamol",
            "principioAtivo": "Paracetamol",
            "empresa": "Laboratório XYZ",
            "categoria": "Medicamento",
            "dataPublicacao": "2024-01-01",
            "status": "Ativo",
            "campo_extra": "valor",
        }

        med = Medicamento.from_api_response(data)

        assert med.numero == "12345"
        assert med.nome == "Paracetamol"
        assert med.principio_ativo == "Paracetamol"
        assert med.empresa == "Laboratório XYZ"
        assert med.categoria == "Medicamento"
        assert med.data_publicacao == "2024-01-01"
        assert med.status == "Ativo"
        assert med.dados_extras == {"campo_extra": "valor"}

    def test_from_api_response_com_bulas(self):
        data = {
            "numero": "12345",
            "nome": "Paracetamol",
            "idBulaPacienteProtegido": "BULA_PAC_123",
            "idBulaProfissionalProtegido": "BULA_PRO_456",
        }

        med = Medicamento.from_api_response(data)

        assert med.id_bula_paciente == "BULA_PAC_123"
        assert med.id_bula_profissional == "BULA_PRO_456"
        assert med.tem_bula_paciente is True
        assert med.tem_bula_profissional is True

    def test_from_api_response_sem_bulas(self):
        data = {
            "numero": "12345",
            "nome": "Paracetamol",
        }

        med = Medicamento.from_api_response(data)

        assert med.id_bula_paciente is None
        assert med.id_bula_profissional is None
        assert med.tem_bula_paciente is False
        assert med.tem_bula_profissional is False


class TestBularioResponse:
    """Testes para o modelo BularioResponse."""

    def test_from_api_response(self):
        data = {
            "content": [
                {"numero": "1", "nome": "Med1"},
                {"numero": "2", "nome": "Med2"},
            ],
            "totalElements": 100,
            "size": 50,
            "number": 0,
        }

        response = BularioResponse.from_api_response(data)

        assert len(response.medicamentos) == 2
        assert response.total_registros == 100
        assert response.pagina_atual == 1
        assert response.total_paginas == 2
        assert response.tem_proxima_pagina is True

    def test_tem_proxima_pagina_ultima(self):
        response = BularioResponse(
            pagina_atual=5,
            total_paginas=5,
        )
        assert response.tem_proxima_pagina is False


class TestANVISAClient:
    """Testes para o cliente ANVISA."""

    def test_init(self):
        client = ANVISAClient(cf_clearance="test_clearance")

        assert client.session.cookies.get("cf_clearance") == "test_clearance"
        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_consultar_bulario_sucesso(self, mock_get):
        # Mock da resposta
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "content": [{"numero": "1", "nome": "Teste"}],
            "totalElements": 1,
            "size": 50,
            "number": 0,
        }
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")
        request = BularioRequest()
        response = client.consultar_bulario(request)

        assert len(response.medicamentos) == 1
        assert response.medicamentos[0].nome == "Teste"
        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_consultar_bulario_cloudflare_blocked(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")

        with pytest.raises(CloudflareBlockedError):
            client.consultar_bulario(BularioRequest())

        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_consultar_bulario_cookie_expired(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")

        with pytest.raises(CookieExpiredError):
            client.consultar_bulario(BularioRequest())

        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_consultar_bulario_erro_servidor(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")

        with pytest.raises(APIResponseError) as exc_info:
            client.consultar_bulario(BularioRequest())

        assert exc_info.value.status_code == 500
        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_consultar_bulario_json_invalido(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.side_effect = json.JSONDecodeError("Invalid JSON", "", 0)
        mock_response.text = "not json"
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")

        with pytest.raises(APIResponseError):
            client.consultar_bulario(BularioRequest())

        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_salvar_json(self, mock_get, tmp_path):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "content": [{"numero": "1", "nome": "Teste", "extra": "campo"}],
            "totalElements": 1,
            "size": 50,
            "number": 0,
        }
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")
        response = client.consultar_bulario(BularioRequest())

        arquivo = tmp_path / "test_output.json"
        client.salvar_json(response.medicamentos, arquivo)

        with open(arquivo, "r", encoding="utf-8") as f:
            dados = json.load(f)

        assert len(dados) == 1
        assert dados[0]["nome"] == "Teste"
        assert dados[0]["extra"] == "campo"
        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_download_bula_sucesso(self, mock_get):
        # Mock da resposta com conteúdo PDF fake
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b"%PDF-1.4 fake pdf content"
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")
        conteudo = client.download_bula("BULA_PAC_123")

        assert conteudo == b"%PDF-1.4 fake pdf content"
        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_download_bula_cloudflare_blocked(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")

        with pytest.raises(CloudflareBlockedError):
            client.download_bula("BULA_PAC_123")

        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_download_bulas_medicamento(self, mock_get, tmp_path):
        # Mock da resposta com conteúdo PDF fake
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b"%PDF-1.4 fake pdf content"
        mock_get.return_value = mock_response

        client = ANVISAClient(cf_clearance="test")

        med = Medicamento(
            nome="Paracetamol",
            id_bula_paciente="BULA_PAC_123",
            id_bula_profissional="BULA_PRO_456",
        )

        arquivos = client.download_bulas_medicamento(med, tmp_path / "bulas")

        assert len(arquivos) == 2
        assert all(arquivo.exists() for arquivo in arquivos)
        client.fechar()

    @patch("src.client.requests.Session.get")
    def test_download_bulas_medicamento_sem_bulas(self, mock_get):
        client = ANVISAClient(cf_clearance="test")

        med = Medicamento(
            nome="Paracetamol",
            id_bula_paciente=None,
            id_bula_profissional=None,
        )

        arquivos = client.download_bulas_medicamento(med, "/tmp/bulas")

        assert len(arquivos) == 0
        client.fechar()
```

---

## API Reference

### Endpoints

| Endpoint | Método | Descrição |
|----------|--------|-----------|
| `/api/consulta/bulario` | GET | Lista medicamentos do bulário |
| `/api/consulta/medicamentos/arquivo/bula/parecer/{idBula}/` | GET | Baixa bula PDF |

### Parâmetros da Query (bulario)

| Parâmetro | Tipo | Descrição |
|-----------|------|-----------|
| `column` | string | Coluna para ordenação |
| `count` | int | Itens por página (default: 50) |
| `page` | int | Número da página |
| `order` | string | `asc` ou `desc` |
| `filter[categoriasRegulatorias]` | string | IDs separados por vírgula |

### Categorias Regulatorias

| Nome | ID |
|------|-----|
| Cosméticos | 1 |
| Devices | 2 |
| Genéricos | 3 |
| Homeopáticos | 4 |
| Medicamentos | 5 |
| Não Medicamentos | 6 |
| Produtos Naturais | 7 |
| Radiação | 8 |
| Produtos Combinados | 10 |
| Biológicos | 11 |
| Insumos | 12 |

---

## Como Obter Cookies

1. Acesse https://consultas.anvisa.gov.br/
2. Abra o DevTools (F12) → aba **Network**
3. Faça uma busca no site
4. Clique em qualquer request para a API
5. Na aba **Headers**, copie o cookie `cf_clearance`
6. Opcionalmente, copie os cookies Dynatrace

---

## Como Rodar

```bash
# Instalar dependências
pip install -r requirements.txt

# Rodar exemplo
python main.py

# Rodar testes
python -m pytest tests/ -v
```

---

## Status

- [x] Estrutura do projeto
- [x] config.py (URLs, headers)
- [x] exceptions.py (erros customizados)
- [x] models.py (Medicamento, BularioRequest, BularioResponse)
- [x] client.py (consultar_bulario, download_bula, download_bulas_medicamento)
- [x] main.py (exemplo de uso)
- [x] tests/test_client.py (18 testes - todos passando)
- [x] requirements.txt
- [x] readme.md
