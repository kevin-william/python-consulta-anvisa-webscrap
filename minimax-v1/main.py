"""Exemplo de uso do cliente ANVISA.

Uso:
    python main.py
    python main.py --cf-clearance SEU_TOKEN
    python main.py --cookies "cf_clearance=...; dtPC...=...; ..."
    python main.py --help

Observação: o cookie ``cf_clearance`` é **opcional**. A API responde
normalmente apenas com o cookie visitor ``_cfuvid`` e os tokens do
Dynatrace (``dtPC``, ``dtSA``, ``x-dtpc``). Mantenha o ``cf_clearance``
à mão caso a API comece a exigi-lo em algum cenário específico.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, TextIO

from src.client import ANVISAClient
from src import config as src_config
from src.exceptions import ANVISAError
from src.models import BularioRequest, CategoriaRegulatoria, Medicamento

CATEGORIAS_ALVO = [
    CategoriaRegulatoria.GENERICOS,
    CategoriaRegulatoria.MEDICAMENTOS,
    CategoriaRegulatoria.PRODUTOS_NATURAIS,
    CategoriaRegulatoria.PRODUTOS_COMBINADOS,
    CategoriaRegulatoria.BIOLOGICOS,
]

LOGGER_NAME = "anvisa"


def configurar_logging(
    verbose: bool,
    log_file: Optional[Path] = None,
) -> None:
    """Configura logging nomeado.

    Console: INFO (ou DEBUG com ``-v``).
    Arquivo (se informado): DEBUG sempre.
    """
    root = logging.getLogger()
    root.handlers.clear()

    nivel_console = logging.DEBUG if verbose else logging.INFO
    fmt_console = "%(asctime)s [%(levelname)s] %(message)s"
    fmt_arquivo = (
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(nivel_console)
    console_handler.setFormatter(logging.Formatter(fmt_console, datefmt="%H:%M:%S"))
    root.addHandler(console_handler)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(logging.Formatter(fmt_arquivo))
        root.addHandler(file_handler)
        logging.getLogger(LOGGER_NAME).info(
            "Log em arquivo: %s (nível DEBUG)", log_file
        )

    root.setLevel(logging.DEBUG)


def parse_cookie_string(cookie_str: str) -> Dict[str, str]:
    """Faz o parse de uma string de cookies no formato ``nome=valor; nome2=valor2``.

    Ignora entradas vazias e preserva os valores intactos (sem decodificar
    percent-encoding, pois o ``requests`` aplica isso automaticamente ao enviar
    o header ``Cookie``).
    """
    cookies: Dict[str, str] = {}
    if not cookie_str:
        return cookies
    for parte in cookie_str.split(";"):
        parte = parte.strip()
        if not parte or "=" not in parte:
            continue
        nome, _, valor = parte.partition("=")
        nome = nome.strip()
        valor = valor.strip()
        if nome and valor:
            cookies[nome] = valor
    return cookies


def parse_args() -> argparse.Namespace:
    """Parse argumentos de linha de comando."""
    parser = argparse.ArgumentParser(
        description="Consulta o bulário da ANVISA e baixa bulas em PDF."
    )
    parser.add_argument(
        "--cf-clearance",
        default=os.environ.get("ANVISA_CF_CLEARANCE"),
        help=(
            "Cookie cf_clearance do Cloudflare (opcional). "
            "Pode usar ANVISA_CF_CLEARANCE no ambiente. "
            "Na maioria dos casos a API responde sem este cookie."
        ),
    )
    parser.add_argument(
        "--cookies",
        default=os.environ.get("ANVISA_COOKIES"),
        help=(
            "String completa de cookies no formato "
            "'cf_clearance=...; dtPC...=...; rxVisitor...=...; ...' "
            "(opcional). Pode usar ANVISA_COOKIES no ambiente. "
            "O cf_clearance dentro da string também é opcional. "
            "Se informado, sobrescreve --cf-clearance e ANVISA_DT_*."
        ),
    )
    parser.add_argument(
        "--page",
        type=int,
        default=1,
        help="Número da página inicial (default: 1). Incompatível com --use-json.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=100,
        help="Quantidade de itens por página (1-100, default: 100). Incompatível com --use-json.",
    )
    parser.add_argument(
        "--max-paginas",
        type=int,
        default=None,
        help=(
            "Número máximo de páginas a percorrer. "
            "Padrão: None (percorre todas as páginas da API)."
        ),
    )
    parser.add_argument(
        "--out-dir",
        default="bula_pdfs",
        help="Diretório de saída para os PDFs (default: bula_pdfs).",
    )
    parser.add_argument(
        "--json",
        default=None,
        help="Caminho para salvar o JSON de medicamentos (default: data/bulario_TIMESTAMP.json).",
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help=(
            "Caminho do arquivo de log detalhado. "
            "Padrão: data/run_<timestamp>.log."
        ),
    )
    parser.add_argument(
        "--jsonl-log",
        default=None,
        help=(
            "Caminho do arquivo JSONL com 1 registro por bula processada. "
            "Padrão: data/downloads_<timestamp>.jsonl. "
            "Use --no-jsonl-log para desabilitar."
        ),
    )
    parser.add_argument(
        "--no-jsonl-log",
        action="store_true",
        default=False,
        help="Desabilita o log JSONL (sobrescreve --jsonl-log).",
    )
    parser.add_argument(
        "--search",
        default="",
        help="Filtro de busca (ex: 'paracetamol').",
    )
    parser.add_argument(
        "--order",
        choices=("asc", "desc"),
        default="asc",
        help="Ordenação (default: asc).",
    )
    parser.add_argument(
        "--download-bulas",
        action="store_true",
        default=True,
        help="Baixar as bulas dos medicamentos encontrados (padrão: habilitado).",
    )
    parser.add_argument(
        "--no-download-bulas",
        dest="download_bulas",
        action="store_false",
        help="Desabilita o download das bulas.",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        default=True,
        help=(
            "Pular bulas cujo PDF já existe com tamanho > 0 (padrão: habilitado). "
            "Permite retomar o download após queda/CF expirado."
        ),
    )
    parser.add_argument(
        "--no-skip-existing",
        dest="skip_existing",
        action="store_false",
        help="Re-baixar todos os PDFs, sobrescrevendo os existentes.",
    )
    parser.add_argument(
        "--rate-limit-ms",
        type=int,
        default=None,
        help=(
            "Intervalo mínimo entre requests HTTP em ms. "
            f"Default: {src_config.DEFAULT_MIN_REQUEST_INTERVAL_MS}. "
            "Use 0 para desabilitar. Ajuda a evitar HTTP 429 da ANVISA."
        ),
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=None,
        help=(
            "Número de retries em erros recuperáveis (429, 500, 502, 503, 504). "
            f"Default: {src_config.MAX_RETRIES}. Use 0 para desabilitar."
        ),
    )
    parser.add_argument(
        "--backoff-factor",
        type=float,
        default=None,
        help=(
            "Fator de backoff exponencial entre retries. "
            f"Default: {src_config.RETRY_BACKOFF_FACTOR}."
        ),
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Modo verboso (logging DEBUG no console).",
    )
    parser.add_argument(
        "--use-json",
        default=None,
        metavar="PATH",
        help=(
            "Usar um arquivo JSON pré-existente (salvo por --json) em vez de "
            "consultar a API. Útil para retomar downloads após falha sem "
            "re-consumir as 40 páginas do Bulário. Incompatível com --page, "
            "--count, --max-paginas, --search e --order."
        ),
    )
    parser.add_argument(
        "--show-missing",
        action="store_true",
        default=False,
        help=(
            "Listar medicamentos cujos PDFs (paciente/profissional) ainda "
            "não existem em --out-dir. Não faz requests HTTP. Útil para "
            "verificar o que falta baixar antes de retomar."
        ),
    )
    args = parser.parse_args()

    if args.use_json is not None:
        flags_conflitantes: Dict[str, object] = {}
        if args.page != 1:
            flags_conflitantes["--page"] = args.page
        if args.count != 100:
            flags_conflitantes["--count"] = args.count
        if args.max_paginas is not None:
            flags_conflitantes["--max-paginas"] = args.max_paginas
        if args.search:
            flags_conflitantes["--search"] = args.search
        if args.order != "asc":
            flags_conflitantes["--order"] = args.order
        if flags_conflitantes:
            nomes = ", ".join(sorted(flags_conflitantes))
            parser.error(
                f"--use-json é mutuamente exclusivo com: {nomes}"
            )
        if not Path(args.use_json).is_file():
            parser.error(f"--use-json: arquivo não encontrado: {args.use_json}")

    return args


def carregar_dt_cookies() -> dict:
    """Carrega cookies do Dynatrace de variáveis de ambiente.

    Espera variáveis no formato ``ANVISA_DT_<NOME>=<VALOR>``.
    """
    cookies: dict = {}
    prefixo = "ANVISA_DT_"
    for chave, valor in os.environ.items():
        if chave.startswith(prefixo):
            nome = chave[len(prefixo):]
            cookies[nome] = valor
    return cookies


def montar_cookies(args: argparse.Namespace) -> tuple[Optional[str], Dict[str, str]]:
    """Monta o par ``(cf_clearance, dt_cookies)`` a partir dos argumentos.

    Ordem de precedência:
        1. ``--cookies`` (string completa) — ``cf_clearance`` dentro da
           string é opcional
        2. ``--cf-clearance`` + ``ANVISA_DT_*``
        3. ``ANVISA_CF_CLEARANCE`` + ``ANVISA_DT_*``
        4. Nenhum cookie — retorna ``(None, {})``; o cliente ANVISA
           funciona sem ``cf_clearance`` na maioria dos cenários

    Returns:
        Tupla ``(cf_clearance, dt_cookies)``. ``cf_clearance`` pode ser
        ``None`` se não foi fornecido.
    """
    if args.cookies:
        todos = parse_cookie_string(args.cookies)
        cf = todos.pop("cf_clearance", None)
        if cf is not None:
            cf = cf.strip() or None
        return cf, todos

    if args.cf_clearance:
        return args.cf_clearance.strip() or None, carregar_dt_cookies()

    return None, carregar_dt_cookies()


def deduplicar_por_numero(
    medicamentos: Iterable[Medicamento],
) -> tuple[List[Medicamento], int]:
    """Remove medicamentos duplicados por ``numero``.

    Preserva a primeira ocorrência de cada ``numero`` único.
    Medicamentos sem ``numero`` são sempre preservados (não deduplicáveis).
    """
    vistos: set[str] = set()
    unicos: List[Medicamento] = []
    duplicados = 0
    for med in medicamentos:
        chave = (med.numero or "").strip()
        if chave and chave in vistos:
            duplicados += 1
            continue
        if chave:
            vistos.add(chave)
        unicos.append(med)
    return unicos, duplicados


def formatar_duracao(segundos: float) -> str:
    """Formata segundos em ``HH:MM:SS``."""
    s = int(segundos)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def listar_medicamentos_faltantes(
    medicamentos: Iterable[Medicamento],
    out_dir: Path,
) -> List[tuple[Medicamento, List[str]]]:
    """Lista medicamentos com pelo menos um PDF ausente em ``out_dir``.

    Retorna lista de tuplas ``(medicamento, tipos_faltantes)`` onde
    ``tipos_faltantes`` é uma lista (possivelmente vazia — nesse caso
    o medicamento está completo e não aparece) contendo
    ``"paciente"`` e/ou ``"profissional"``.

    Considera um PDF "presente" quando o arquivo existe e tem tamanho > 0.
    """
    faltantes: List[tuple[Medicamento, List[str]]] = []
    for med in medicamentos:
        tipos: List[str] = []
        if med.tem_bula_paciente:
            path = out_dir / med.nome_arquivo_bula("paciente")
            if not (path.exists() and path.stat().st_size > 0):
                tipos.append("paciente")
        if med.tem_bula_profissional:
            path = out_dir / med.nome_arquivo_bula("profissional")
            if not (path.exists() and path.stat().st_size > 0):
                tipos.append("profissional")
        if tipos:
            faltantes.append((med, tipos))
    return faltantes


class DownloadLogger:
    """Acumula estatísticas e escreve o log JSONL por bula processada."""

    def __init__(self, caminho: Optional[Path]) -> None:
        self.caminho = caminho
        self._fp: Optional[TextIO] = None
        self.contador_requisicoes = 0
        self.contador_bytes = 0
        self.salvos = 0
        self.pulados = 0
        self.falhas = 0
        if caminho is not None:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            self._fp = open(caminho, "a", encoding="utf-8")

    def close(self) -> None:
        if self._fp is not None:
            self._fp.close()
            self._fp = None

    def registrar_requisicao(self, status_code: int, tamanho: int) -> None:
        self.contador_requisicoes += 1
        if 200 <= status_code < 300 and tamanho > 0:
            self.contador_bytes += tamanho

    def registrar_resultado(
        self,
        *,
        medicamento: Medicamento,
        tipo: str,
        id_bula: Optional[str],
        status: str,
        bytes_: int,
        path: Optional[Path],
        latencia_ms: Optional[float] = None,
        erro: Optional[str] = None,
    ) -> None:
        if status == "salvo":
            self.salvos += 1
        elif status == "existe":
            self.pulados += 1
        elif status == "falha":
            self.falhas += 1

        if self._fp is None:
            return
        registro = {
            "ts": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "numero": medicamento.numero,
            "nome": medicamento.nome,
            "categoria": medicamento.categoria,
            "id_bula": id_bula,
            "tipo": tipo,
            "status": status,
            "bytes": bytes_,
            "path": str(path) if path else None,
        }
        if latencia_ms is not None:
            registro["latency_ms"] = round(latencia_ms, 1)
        if erro is not None:
            registro["erro"] = erro
        self._fp.write(json.dumps(registro, ensure_ascii=False) + "\n")
        self._fp.flush()


def main() -> int:
    args = parse_args()

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    log_file = (
        Path(args.log_file)
        if args.log_file
        else Path("data") / f"run_{timestamp}.log"
    )
    if args.no_jsonl_log:
        jsonl_path: Optional[Path] = None
    elif args.jsonl_log:
        jsonl_path = Path(args.jsonl_log)
    else:
        jsonl_path = Path("data") / f"downloads_{timestamp}.jsonl"

    configurar_logging(args.verbose, log_file=log_file)
    log = logging.getLogger(LOGGER_NAME)

    cf_clearance, dt_cookies = montar_cookies(args)
    if cf_clearance is None:
        log.info(
            "Nenhum cf_clearance informado — rodando sem (a API normalmente "
            "aceita request apenas com _cfuvid e os tokens do Dynatrace)."
        )
    else:
        log.info("cf_clearance informado: %s...", cf_clearance[:20])

    request = BularioRequest(
        page=args.page,
        count=args.count,
        order=args.order,
        categorias_regulatorias=CATEGORIAS_ALVO,
        search=args.search,
    )

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if jsonl_path is not None:
        log.info("Log JSONL: %s", jsonl_path)

    download_log = DownloadLogger(jsonl_path)

    inicio = time.monotonic()
    total_paginas_api: object = 0
    total_registros_api: object = 0
    origem_dados = "API"

    try:
        rate_limit_ms = (
            args.rate_limit_ms
            if args.rate_limit_ms is not None
            else src_config.DEFAULT_MIN_REQUEST_INTERVAL_MS
        )
        max_retries = (
            args.max_retries
            if args.max_retries is not None
            else src_config.MAX_RETRIES
        )
        backoff_factor = (
            args.backoff_factor
            if args.backoff_factor is not None
            else src_config.RETRY_BACKOFF_FACTOR
        )
        with ANVISAClient(
            cf_clearance=cf_clearance,
            dt_cookies=dt_cookies,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            min_interval_ms=rate_limit_ms,
        ) as client:
            # Carrega medicamentos (de JSON ou da API)
            if args.use_json is not None:
                json_origem = Path(args.use_json)
                log.info(
                    "Carregando medicamentos de %s (sem consultar a API)...",
                    json_origem,
                )
                medicamentos_brutos = ANVISAClient.carregar_json(json_origem)
                total_paginas_api = "N/A"
                total_registros_api = len(medicamentos_brutos)
                origem_dados = f"JSON ({json_origem})"
            else:
                log.info(
                    "Iniciando coleta | categorias=%s | count=%d | max_paginas=%s | "
                    "skip_existing=%s | rate_limit_ms=%d | max_retries=%d | "
                    "backoff_factor=%s",
                    [c.value for c in CATEGORIAS_ALVO],
                    args.count,
                    args.max_paginas,
                    args.skip_existing,
                    rate_limit_ms,
                    max_retries,
                    backoff_factor,
                )

                # Coleta paginada completa
                log.info("Coletando medicamentos (paginação completa)...")
                medicamentos_brutos = client.listar_todas_paginas(
                    request=request,
                    max_paginas=args.max_paginas,
                )

                # Também pegamos totais da primeira página para o resumo
                resposta_pagina = client.consultar_bulario(request)
                total_paginas_api = resposta_pagina.total_paginas
                total_registros_api = resposta_pagina.total_registros

                log.info(
                    "Coleta finalizada | registros brutos=%d | total API=%d | "
                    "páginas API=%d",
                    len(medicamentos_brutos),
                    total_registros_api,
                    total_paginas_api,
                )

            # Dedup
            medicamentos, dedup_removidos = deduplicar_por_numero(medicamentos_brutos)
            if dedup_removidos:
                log.info(
                    "Deduplicação por 'numero': %d duplicado(s) removido(s) "
                    "(restaram %d únicos)",
                    dedup_removidos,
                    len(medicamentos),
                )

            com_bula = sum(
                1 for m in medicamentos
                if m.tem_bula_paciente or m.tem_bula_profissional
            )
            estimativa_pdfs = sum(
                (1 if m.tem_bula_paciente else 0)
                + (1 if m.tem_bula_profissional else 0)
                for m in medicamentos
            )
            log.info(
                "Resumo | únicos=%d | com bula=%d | PDFs estimados=%d",
                len(medicamentos),
                com_bula,
                estimativa_pdfs,
            )

            # --show-missing: lista PDFs faltantes e sai (sem fazer requests)
            if args.show_missing:
                faltantes = listar_medicamentos_faltantes(medicamentos, out_dir)
                if not faltantes:
                    log.info("Nenhum PDF faltante em %s", out_dir)
                else:
                    total_pdfs_faltantes = sum(len(t) for _, t in faltantes)
                    log.info(
                        "%d medicamento(s) com %d PDF(s) faltante(s) em %s:",
                        len(faltantes),
                        total_pdfs_faltantes,
                        out_dir,
                    )
                    for med, tipos in faltantes:
                        log.info(
                            "  [%s] %s — faltando: %s",
                            med.numero or "sem_numero",
                            med.nome or "(sem nome)",
                            ", ".join(tipos),
                        )
                return 0

            # Salva JSON agregado
            if args.json:
                json_path = args.json
            else:
                json_path = f"data/bulario_{timestamp}.json"
            client.salvar_json(medicamentos, json_path)
            log.info("JSON de medicamentos salvo em: %s", json_path)

            # Download
            if not args.download_bulas:
                log.info("Download de bulas desabilitado (--no-download-bulas).")
                return 0

            log.info("Iniciando download de bulas...")
            total = len(medicamentos)
            for idx, med in enumerate(medicamentos, 1):
                if not (med.tem_bula_paciente or med.tem_bula_profissional):
                    continue

                # Calcula ETA com base no progresso atual
                elapsed = time.monotonic() - inicio
                if idx > 1:
                    media_por_item = elapsed / (idx - 1)
                    eta = max(0.0, media_por_item * (total - idx + 1))
                    eta_str = f" | ETA {formatar_duracao(eta)}"
                else:
                    eta_str = ""

                pct = (idx / total) * 100 if total else 0.0
                log.info(
                    "[%d/%d] (%.1f%%) %s [%s] (cat=%s)%s",
                    idx,
                    total,
                    pct,
                    med.nome or "(sem nome)",
                    med.numero or "sem_numero",
                    med.categoria or "?",
                    eta_str,
                )

                # Baixa paciente
                if med.tem_bula_paciente:
                    path = out_dir / med.nome_arquivo_bula("paciente")
                    if args.skip_existing and path.exists() and path.stat().st_size > 0:
                        download_log.registrar_resultado(
                            medicamento=med,
                            tipo="paciente",
                            id_bula=med.id_bula_paciente,
                            status="existe",
                            bytes_=path.stat().st_size,
                            path=path,
                        )
                        log.info(
                            "  └── paciente: EXISTE (%s) -> pulado",
                            ANVISAClient._formatar_bytes(path.stat().st_size),  # noqa: SLF001
                        )
                    else:
                        t0 = time.monotonic()
                        try:
                            conteudo = client.download_bula(med.id_bula_paciente)  # type: ignore[arg-type]
                            path.write_bytes(conteudo)
                            latencia = (time.monotonic() - t0) * 1000
                            download_log.registrar_requisicao(200, len(conteudo))
                            download_log.registrar_resultado(
                                medicamento=med,
                                tipo="paciente",
                                id_bula=med.id_bula_paciente,
                                status="salvo",
                                bytes_=len(conteudo),
                                path=path,
                                latencia_ms=latencia,
                            )
                            log.info(
                                "  └── paciente: SALVO (%s em %.0fms) -> %s",
                                ANVISAClient._formatar_bytes(len(conteudo)),
                                latencia,
                                path.name,
                            )
                        except ANVISAError as exc:
                            download_log.registrar_requisicao(
                                getattr(exc, "status_code", 0) or 0, 0
                            )
                            download_log.registrar_resultado(
                                medicamento=med,
                                tipo="paciente",
                                id_bula=med.id_bula_paciente,
                                status="falha",
                                bytes_=0,
                                path=None,
                                erro=str(exc),
                            )
                            log.warning(
                                "  └── paciente: FALHA (%s) - %s",
                                med.id_bula_paciente,
                                exc,
                            )

                # Baixa profissional
                if med.tem_bula_profissional:
                    path = out_dir / med.nome_arquivo_bula("profissional")
                    if args.skip_existing and path.exists() and path.stat().st_size > 0:
                        download_log.registrar_resultado(
                            medicamento=med,
                            tipo="profissional",
                            id_bula=med.id_bula_profissional,
                            status="existe",
                            bytes_=path.stat().st_size,
                            path=path,
                        )
                        log.info(
                            "  └── profissional: EXISTE (%s) -> pulado",
                            ANVISAClient._formatar_bytes(path.stat().st_size),  # noqa: SLF001
                        )
                    else:
                        t0 = time.monotonic()
                        try:
                            conteudo = client.download_bula(med.id_bula_profissional)  # type: ignore[arg-type]
                            path.write_bytes(conteudo)
                            latencia = (time.monotonic() - t0) * 1000
                            download_log.registrar_requisicao(200, len(conteudo))
                            download_log.registrar_resultado(
                                medicamento=med,
                                tipo="profissional",
                                id_bula=med.id_bula_profissional,
                                status="salvo",
                                bytes_=len(conteudo),
                                path=path,
                                latencia_ms=latencia,
                            )
                            log.info(
                                "  └── profissional: SALVO (%s em %.0fms) -> %s",
                                ANVISAClient._formatar_bytes(len(conteudo)),
                                latencia,
                                path.name,
                            )
                        except ANVISAError as exc:
                            download_log.registrar_requisicao(
                                getattr(exc, "status_code", 0) or 0, 0
                            )
                            download_log.registrar_resultado(
                                medicamento=med,
                                tipo="profissional",
                                id_bula=med.id_bula_profissional,
                                status="falha",
                                bytes_=0,
                                path=None,
                                erro=str(exc),
                            )
                            log.warning(
                                "  └── profissional: FALHA (%s) - %s",
                                med.id_bula_profissional,
                                exc,
                            )

    except ANVISAError as exc:
        log.error("Erro ANVISA: %s", exc)
        return 1
    except KeyboardInterrupt:
        log.warning("Interrompido pelo usuário.")
        return 130
    finally:
        fim = time.monotonic()
        duracao = fim - inicio
        log.info("=" * 60)
        log.info("RESUMO")
        log.info("=" * 60)
        log.info("Início:                  %s", datetime.fromtimestamp(fim - duracao).isoformat(timespec="seconds"))
        log.info("Fim:                     %s", datetime.fromtimestamp(fim).isoformat(timespec="seconds"))
        log.info("Duração total:           %s", formatar_duracao(duracao))
        log.info("Categorias consultadas:  %s", [c.value for c in CATEGORIAS_ALVO])
        log.info("Origem dos dados:        %s", origem_dados)
        if isinstance(total_paginas_api, int):
            log.info("Total API (1ª página):   %d registros / %d páginas",
                     total_registros_api, total_paginas_api)
        else:
            log.info("Registros carregados:    %d", total_registros_api)
        log.info("Bulas baixadas:          %d", download_log.salvos)
        log.info("Bulas puladas (existe):  %d", download_log.pulados)
        log.info("Bulas com falha:         %d", download_log.falhas)
        log.info("Bytes baixados:          %s",
                 ANVISAClient._formatar_bytes(download_log.contador_bytes))
        log.info("Requisições HTTP:        %d", download_log.contador_requisicoes)
        log.info("Rate limit (ms):         %d", rate_limit_ms)
        log.info("Max retries:             %d", max_retries)
        log.info("Backoff factor:          %s", backoff_factor)
        if log_file is not None:
            log.info("Log detalhado:           %s", log_file)
        if jsonl_path is not None:
            log.info("Log JSONL:               %s", jsonl_path)
        download_log.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
