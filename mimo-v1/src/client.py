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
