"""Cliente para a API de consulta ANVISA."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import requests

from .config import (
    BASE_URL,
    BULA_DOWNLOAD_ENDPOINT,
    BULARIO_ENDPOINT,
    CLOUDFLARE_COOKIE_NAME,
    COOKIE_DOMAIN,
    DEFAULT_HEADERS,
    DEFAULT_MIN_REQUEST_INTERVAL_MS,
    DEFAULT_PAGE_SIZE,
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    RETRY_BACKOFF_FACTOR,
    RETRY_STATUS_CODES,
)
from .exceptions import (
    ANVISAError,
    APIResponseError,
    CloudflareBlockedError,
    ConnectionError as ANVISAConnectionError,
    CookieExpiredError,
    InvalidJSONError,
)
from .models import BularioRequest, BularioResponse, Medicamento

logger = logging.getLogger(__name__)

PathLike = Union[str, Path]


def _to_path(caminho: PathLike) -> Path:
    """Converte str|Path para Path."""
    return caminho if isinstance(caminho, Path) else Path(caminho)


_MEDICAMENTO_CAMPOS = frozenset(
    {
        "numero",
        "nome",
        "principio_ativo",
        "empresa",
        "categoria",
        "data_publicacao",
        "status",
        "id_bula_paciente",
        "id_bula_profissional",
    }
)


class ANVISAClient:
    """Cliente para consultar o bulário da ANVISA.

    A API é protegida por Cloudflare e Dynatrace. Na prática o request
    funciona apenas com o cookie visitor ``_cfuvid`` e os tokens do
    Dynatrace (``dtPC``, ``dtSA``, ``x-dtpc``). O cookie ``cf_clearance``
    é **opcional** — pode ser útil em alguns cenários (alto volume, IP
    recém-bloqueado), mas não é obrigatório para a grande maioria dos
    casos.
    """

    def __init__(
        self,
        cf_clearance: Optional[str] = None,
        dt_cookies: Optional[Dict[str, str]] = None,
        user_agent: Optional[str] = None,
        timeout: int = DEFAULT_TIMEOUT,
        max_retries: int = 0,
        backoff_factor: float = RETRY_BACKOFF_FACTOR,
        min_interval_ms: int = DEFAULT_MIN_REQUEST_INTERVAL_MS,
        session: Optional[requests.Session] = None,
    ):
        """Inicializa o cliente ANVISA.

        Args:
            cf_clearance: Cookie ``cf_clearance`` do Cloudflare (opcional).
                Se ``None`` ou vazio, nenhum cookie ``cf_clearance`` é
                definido na sessão.
            dt_cookies: Cookies adicionais do Dynatrace (``dtPC``, ``dtSA``, etc.).
            user_agent: User-Agent customizado (opcional).
            timeout: Timeout das requisições em segundos.
            max_retries: Número de retries em caso de erros recuperáveis.
                ``0`` (padrão) desabilita o retry.
            backoff_factor: Fator de backoff exponencial entre retries.
            min_interval_ms: Intervalo mínimo entre requests HTTP, em
                milissegundos. ``0`` desabilita o throttle. Útil para
                evitar HTTP 429 (rate limit) da ANVISA em coletas longas.
            session: Sessão ``requests`` customizada (útil para testes).
        """
        self.session: requests.Session = session or requests.Session()
        self.timeout = timeout
        self.max_retries = max(0, int(max_retries))
        self.backoff_factor = backoff_factor
        self.min_interval_ms = max(0, int(min_interval_ms))
        self._ultimo_request_ts: Optional[float] = None

        headers = dict(DEFAULT_HEADERS)
        if user_agent:
            headers["User-Agent"] = user_agent
        self.session.headers.update(headers)

        if cf_clearance and cf_clearance.strip():
            self.session.cookies.set(
                CLOUDFLARE_COOKIE_NAME,
                cf_clearance.strip(),
                domain=COOKIE_DOMAIN,
            )

        if dt_cookies:
            for name, value in dt_cookies.items():
                if value is not None:
                    self.session.cookies.set(name, value, domain=COOKIE_DOMAIN)

        logger.info(
            "Cliente ANVISA inicializado (max_retries=%d, timeout=%ds)",
            self.max_retries,
            self.timeout,
        )

    @property
    def cf_clearance(self) -> Optional[str]:
        """Retorna o cookie ``cf_clearance`` atual."""
        return self.session.cookies.get(CLOUDFLARE_COOKIE_NAME)

    def setar_cf_clearance(self, cf_clearance: Optional[str]) -> None:
        """Atualiza (ou remove) o cookie ``cf_clearance`` em tempo de execução.

        Args:
            cf_clearance: Novo valor do cookie. Se for ``None`` ou string
                vazia/whitespace, o cookie é **removido** da sessão.
        """
        if cf_clearance and cf_clearance.strip():
            self.session.cookies.set(
                CLOUDFLARE_COOKIE_NAME,
                cf_clearance.strip(),
                domain=COOKIE_DOMAIN,
            )
            logger.info("cf_clearance atualizado")
        else:
            self._remover_cf_clearance()

    def _remover_cf_clearance(self) -> None:
        """Remove o cookie ``cf_clearance`` da sessão, se existir."""
        try:
            self.session.cookies.clear(
                domain=COOKIE_DOMAIN,
                path="/",
                name=CLOUDFLARE_COOKIE_NAME,
            )
            logger.info("cf_clearance removido")
        except KeyError:
            logger.debug("cf_clearance já não estava definido")

    def _sleep_backoff(self, tentativa: int) -> None:
        """Espera com backoff exponencial."""
        delay = self.backoff_factor * (2**tentativa)
        time.sleep(delay)

    def _aplicar_throttle(self) -> None:
        """Garante que o intervalo mínimo entre requests foi respeitado.

        Se ``min_interval_ms > 0`` e já houve um request anterior, dorme
        o tempo restante para completar o intervalo. Atualiza
        ``_ultimo_request_ts`` para ``time.monotonic()`` após dormir.
        """
        if self.min_interval_ms <= 0:
            return
        agora = time.monotonic()
        if self._ultimo_request_ts is not None:
            elapsed_ms = (agora - self._ultimo_request_ts) * 1000.0
            restante_ms = self.min_interval_ms - elapsed_ms
            if restante_ms > 0:
                time.sleep(restante_ms / 1000.0)

    def _executar_request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        """Executa uma requisição HTTP com retry opcional.

        Loga método, URL (sem query string), status code, latência em ms,
        tamanho da resposta em bytes e número de tentativas consumidas.
        Aplica throttle (``min_interval_ms``) antes de cada chamada.
        """
        kwargs.setdefault("timeout", self.timeout)
        ultima_excecao: Optional[Exception] = None
        tentativas_totais = self.max_retries + 1
        url_log = url.split("?", 1)[0]
        inicio = time.monotonic()

        for tentativa in range(tentativas_totais):
            if tentativa == 0:
                self._aplicar_throttle()
            tentativa_inicio = time.monotonic()
            try:
                response = self.session.request(method, url, **kwargs)
            except requests.RequestException as exc:
                ultima_excecao = ANVISAConnectionError(f"Erro de conexão: {exc}")
                logger.warning(
                    "HTTP %s %s -> erro de conexão (tentativa %d/%d): %s",
                    method,
                    url_log,
                    tentativa + 1,
                    tentativas_totais,
                    exc,
                )
                if tentativa < self.max_retries:
                    self._sleep_backoff(tentativa)
                    continue
                logger.error(
                    "HTTP %s %s -> falhou após %d tentativa(s)",
                    method,
                    url_log,
                    tentativas_totais,
                )
                raise ultima_excecao from exc

            latencia_ms = (time.monotonic() - tentativa_inicio) * 1000.0
            tamanho_bytes = len(response.content or b"")

            if (
                tentativa < self.max_retries
                and response.status_code in RETRY_STATUS_CODES
            ):
                logger.warning(
                    "HTTP %s %s -> %d | %.0fms | %s (tentativa %d/%d). Retry...",
                    method,
                    url_log,
                    response.status_code,
                    latencia_ms,
                    self._formatar_bytes(tamanho_bytes),
                    tentativa + 1,
                    tentativas_totais,
                )
                self._sleep_backoff(tentativa)
                continue

            logger.info(
                "HTTP %s %s -> %d | %.0fms | %s | %d/%d tentativa(s)",
                method,
                url_log,
                response.status_code,
                latencia_ms,
                self._formatar_bytes(tamanho_bytes),
                tentativa + 1,
                tentativas_totais,
            )
            self._ultimo_request_ts = time.monotonic()
            return response

        raise ANVISAConnectionError(  # pragma: no cover
            "Loop de retry terminou sem retorno"
        )

    @staticmethod
    def _formatar_bytes(n: int) -> str:
        """Formata um número de bytes em string legível (KB/MB/GB)."""
        if n < 1024:
            return f"{n}B"
        if n < 1024 * 1024:
            return f"{n / 1024:.1f}KB"
        if n < 1024 * 1024 * 1024:
            return f"{n / (1024 * 1024):.1f}MB"
        return f"{n / (1024 * 1024 * 1024):.2f}GB"

    @staticmethod
    def _verificar_resposta(response: requests.Response, contexto: str) -> None:
        """Lança a exceção apropriada baseada no status code."""
        if response.status_code == 403:
            raise CloudflareBlockedError(
                f"Cloudflare bloqueou a requisição em {contexto}"
            )
        if response.status_code == 401:
            raise CookieExpiredError(
                f"Cookie expirado em {contexto}. Atualize o cf_clearance."
            )
        if response.status_code != 200:
            raise APIResponseError(
                message=f"Erro HTTP {response.status_code} em {contexto}",
                status_code=response.status_code,
                response_body=response.text[:500],
            )

    def consultar_bulario(self, request: BularioRequest) -> BularioResponse:
        """Consulta o bulário da ANVISA.

        Args:
            request: Parâmetros da consulta.

        Returns:
            Resposta com a lista de medicamentos.

        Raises:
            CloudflareBlockedError: Se bloqueado pelo Cloudflare.
            CookieExpiredError: Se o cookie expirou.
            APIResponseError: Se houver erro na API.
            ANVISAConnectionError: Se houver erro de rede.
        """
        url = f"{BASE_URL}{BULARIO_ENDPOINT}"
        params = request.to_query_params()

        logger.info(
            "Consultando bulário: página %d (count=%d, categorias=%s)",
            request.page,
            request.count,
            request.categorias_regulatorias,
        )

        response = self._executar_request("GET", url, params=params)
        self._verificar_resposta(response, contexto="consultar_bulario")

        try:
            data = response.json()
        except json.JSONDecodeError as exc:
            raise InvalidJSONError(response_body=response.text[:500]) from exc

        logger.info(
            "Bulário recebido: página %d, %d medicamentos, total %d",
            request.page,
            len(data.get("content", []) or []),
            data.get("totalElements", 0),
        )
        return BularioResponse.from_api_response(data)

    def download_bula(self, id_bula: str) -> bytes:
        """Faz o download de uma bula (PDF) pelo ID.

        Args:
            id_bula: ID da bula (``idBulaPacienteProtegido`` ou
                ``idBulaProfissionalProtegido``).

        Returns:
            Conteúdo do arquivo PDF em bytes.

        Raises:
            CloudflareBlockedError: Se bloqueado pelo Cloudflare.
            CookieExpiredError: Se o cookie expirou.
            APIResponseError: Se houver erro na API.
            ANVISAConnectionError: Se houver erro de rede.
        """
        if not id_bula or not id_bula.strip():
            raise ValueError("id_bula não pode ser vazio")

        id_bula = id_bula.strip()
        url = f"{BASE_URL}{BULA_DOWNLOAD_ENDPOINT}/{id_bula}/"

        logger.info("Baixando bula: %s", id_bula)

        response = self._executar_request(
            "GET",
            url,
            params={"Authorization": ""},
        )
        self._verificar_resposta(response, contexto=f"download_bula({id_bula})")

        conteudo = response.content
        logger.info("Bula %s baixada: %d bytes", id_bula, len(conteudo))
        return conteudo

    def download_bulas_medicamento(
        self,
        medicamento: Medicamento,
        diretorio: PathLike,
        *,
        skip_existing: bool = True,
    ) -> List[Path]:
        """Baixa todas as bulas de um medicamento.

        Args:
            medicamento: Objeto medicamento com IDs de bula.
            diretorio: Diretório para salvar os PDFs.
            skip_existing: Se ``True`` (padrão), pula o download de bulas cujo
                arquivo de destino já existe com tamanho > 0 bytes.

        Returns:
            Lista de caminhos dos arquivos efetivamente baixados/escritos
            nesta chamada (arquivos pulados por já existirem não entram).
        """
        dir_destino = _to_path(diretorio)
        dir_destino.mkdir(parents=True, exist_ok=True)

        arquivos: List[Path] = []

        if medicamento.tem_bula_paciente:
            arquivo = dir_destino / medicamento.nome_arquivo_bula("paciente")
            if skip_existing and arquivo.exists() and arquivo.stat().st_size > 0:
                logger.debug(
                    "Bula paciente já existe (pulando): %s", arquivo
                )
            else:
                try:
                    conteudo = self.download_bula(medicamento.id_bula_paciente)  # type: ignore[arg-type]
                    arquivo.write_bytes(conteudo)
                    arquivos.append(arquivo)
                    logger.info("Bula paciente salva: %s", arquivo)
                except ANVISAError as exc:
                    logger.warning(
                        "Erro ao baixar bula paciente (%s): %s",
                        medicamento.id_bula_paciente,
                        exc,
                    )

        if medicamento.tem_bula_profissional:
            arquivo = dir_destino / medicamento.nome_arquivo_bula("profissional")
            if skip_existing and arquivo.exists() and arquivo.stat().st_size > 0:
                logger.debug(
                    "Bula profissional já existe (pulando): %s", arquivo
                )
            else:
                try:
                    conteudo = self.download_bula(medicamento.id_bula_profissional)  # type: ignore[arg-type]
                    arquivo.write_bytes(conteudo)
                    arquivos.append(arquivo)
                    logger.info("Bula profissional salva: %s", arquivo)
                except ANVISAError as exc:
                    logger.warning(
                        "Erro ao baixar bula profissional (%s): %s",
                        medicamento.id_bula_profissional,
                        exc,
                    )

        return arquivos

    def listar_todas_paginas(
        self,
        request: Optional[BularioRequest] = None,
        max_paginas: Optional[int] = None,
    ) -> List[Medicamento]:
        """Lista todas as páginas de medicamentos.

        Args:
            request: Parâmetros da consulta (opcional).
            max_paginas: Número máximo de páginas a buscar (``None`` = todas).

        Returns:
            Lista completa de medicamentos.
        """
        if max_paginas is not None and max_paginas < 1:
            raise ValueError("max_paginas deve ser >= 1 ou None")

        if request is None:
            request = BularioRequest()

        todos_medicamentos: List[Medicamento] = []
        pagina = 1

        while True:
            request.page = pagina
            resposta = self.consultar_bulario(request)
            todos_medicamentos.extend(resposta.medicamentos)

            logger.info(
                "Página %d/%d: %d medicamentos (acumulado: %d)",
                pagina,
                resposta.total_paginas,
                len(resposta.medicamentos),
                len(todos_medicamentos),
            )

            if not resposta.tem_proxima_pagina or resposta.vazio:
                break

            if max_paginas is not None and pagina >= max_paginas:
                logger.info("Limite de %d páginas atingido", max_paginas)
                break

            pagina += 1

        logger.info("Total: %d medicamentos", len(todos_medicamentos))
        return todos_medicamentos

    def salvar_json(
        self,
        medicamentos: List[Medicamento],
        caminho: PathLike,
        indent: int = 2,
    ) -> Path:
        """Salva a lista de medicamentos em arquivo JSON.

        Args:
            medicamentos: Lista de medicamentos.
            caminho: Caminho do arquivo de saída.
            indent: Indentação do JSON.

        Returns:
            Caminho absoluto do arquivo salvo.
        """
        caminho = _to_path(caminho)
        caminho.parent.mkdir(parents=True, exist_ok=True)

        dados = [m.to_dict() for m in medicamentos]

        with open(caminho, "w", encoding="utf-8") as fp:
            json.dump(dados, fp, ensure_ascii=False, indent=indent)

        logger.info("Dados salvos em %s: %d registros", caminho, len(dados))
        return caminho.resolve()

    @staticmethod
    def carregar_json(caminho: PathLike) -> List[Medicamento]:
        """Carrega medicamentos de um arquivo JSON salvo por ``salvar_json``.

        Faz o round-trip de ``Medicamento.to_dict()``: campos canônicos são
        separados de ``dados_extras`` automaticamente.

        Args:
            caminho: Caminho do arquivo JSON produzido por ``salvar_json``.

        Returns:
            Lista de ``Medicamento`` reconstruídos.

        Raises:
            FileNotFoundError: Se o arquivo não existir.
            APIResponseError: Se o JSON não for uma lista ou contiver
                itens que não sejam dicionários.
        """
        path = _to_path(caminho)
        with path.open("r", encoding="utf-8") as fp:
            dados = json.load(fp)

        if not isinstance(dados, list):
            raise APIResponseError(
                f"Esperado lista de medicamentos em {path}, "
                f"recebi {type(dados).__name__}",
                status_code=0,
            )

        resultado: List[Medicamento] = []
        for idx, item in enumerate(dados):
            if not isinstance(item, dict):
                raise APIResponseError(
                    f"Item {idx} em {path} não é um dicionário "
                    f"(recebi {type(item).__name__})",
                    status_code=0,
                )
            extras = {k: v for k, v in item.items() if k not in _MEDICAMENTO_CAMPOS}
            kwargs = {k: item.get(k) for k in _MEDICAMENTO_CAMPOS}
            kwargs["dados_extras"] = extras
            resultado.append(Medicamento(**kwargs))

        logger.info("Carregados %d medicamentos de %s", len(resultado), path)
        return resultado

    def fechar(self) -> None:
        """Fecha a sessão HTTP."""
        self.session.close()
        logger.info("Sessão fechada")

    def close(self) -> None:
        """Alias em inglês para ``fechar``."""
        self.fechar()

    def __enter__(self) -> "ANVISAClient":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.fechar()
