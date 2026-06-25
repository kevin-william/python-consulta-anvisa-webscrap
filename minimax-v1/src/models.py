"""Modelos de dados para a API de consulta ANVISA."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional

from .config import (
    DEFAULT_ORDER,
    DEFAULT_PAGE,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    MIN_PAGE_SIZE,
)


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


COLUNAS_ORDENACAO_VALIDAS = frozenset(
    {
        "",
        "cnpj",
        "categoria",
        "dataPublicacao",
        "empresa",
        "nome",
        "numero",
        "principioAtivo",
        "status",
    }
)


@dataclass
class BularioRequest:
    """Parâmetros para consulta ao bulário da ANVISA."""

    page: int = DEFAULT_PAGE
    count: int = DEFAULT_PAGE_SIZE
    order: str = DEFAULT_ORDER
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
    search: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.page, int) or self.page < 1:
            raise ValueError(f"page deve ser >= 1, recebido: {self.page!r}")
        if (
            not isinstance(self.count, int)
            or self.count < MIN_PAGE_SIZE
            or self.count > MAX_PAGE_SIZE
        ):
            raise ValueError(
                f"count deve estar entre {MIN_PAGE_SIZE} e {MAX_PAGE_SIZE}, "
                f"recebido: {self.count!r}"
            )
        if self.order not in ("asc", "desc"):
            raise ValueError(
                f"order deve ser 'asc' ou 'desc', recebido: {self.order!r}"
            )
        if self.column not in COLUNAS_ORDENACAO_VALIDAS:
            raise ValueError(
                f"column inválida: {self.column!r}. "
                f"Valores válidos: {sorted(COLUNAS_ORDENACAO_VALIDAS)}"
            )
        if not self.categorias_regulatorias:
            raise ValueError("categorias_regulatorias não pode ser vazia")
        for cat in self.categorias_regulatorias:
            if cat not in {c.value for c in CategoriaRegulatoria}:
                raise ValueError(f"Categoria regulatória inválida: {cat!r}")

    def to_query_params(self) -> Dict[str, str]:
        """Converte os parâmetros para query string format."""
        params: Dict[str, str] = {
            "column": self.column,
            "count": str(self.count),
            "filter[categoriasRegulatorias]": ",".join(
                str(c) for c in self.categorias_regulatorias
            ),
            "order": self.order,
            "page": str(self.page),
        }
        if self.search:
            params["filter[search]"] = self.search
        return params


_NOME_SEGURO_RE = re.compile(r"[^\w\-\.]+", re.UNICODE)


def sanitizar_nome_arquivo(nome: str, fallback: str = "medicamento") -> str:
    """Sanitiza um nome para uso como nome de arquivo."""
    if not nome or not nome.strip():
        return fallback
    nome = _NOME_SEGURO_RE.sub("_", nome.strip())
    nome = nome.strip("._-")
    return nome or fallback


def montar_nome_arquivo(
    numero: Optional[str],
    nome: Optional[str],
    sufixo: str,
    fallback_numero: str = "sem_numero",
) -> str:
    """Monta um nome de arquivo único e seguro.

    Formato: ``{numero}_{nome_sanitizado}_{sufixo}.pdf``.

    Args:
        numero: Número de registro ANVISA (único por produto).
        nome: Nome comercial do medicamento.
        sufixo: Sufixo da bula (``paciente`` ou ``profissional``).
        fallback_numero: Valor usado quando ``numero`` é ``None``/vazio.

    Returns:
        Nome do arquivo (sem diretório), sempre terminando em ``.pdf``.
    """
    num = (numero or "").strip() or fallback_numero
    nome_seguro = sanitizar_nome_arquivo(nome or "")
    return f"{num}_{nome_seguro}_{sufixo}.pdf"


@dataclass
class Medicamento:
    """Modelo para um medicamento retornado pela API."""

    numero: Optional[str] = None
    nome: Optional[str] = None
    principio_ativo: Optional[str] = None
    empresa: Optional[str] = None
    categoria: Optional[str] = None
    data_publicacao: Optional[str] = None
    status: Optional[str] = None
    id_bula_paciente: Optional[str] = None
    id_bula_profissional: Optional[str] = None
    dados_extras: Dict[str, Any] = field(default_factory=dict)

    _CAMPOS_CONHECIDOS = frozenset(
        {
            "numeroRegistro",
            "nomeProduto",
            "razaoSocial",
            "data",
            "dataAtualizacao",
            "idBulaPacienteProtegido",
            "idBulaProfissionalProtegido",
        }
    )

    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> "Medicamento":
        """Cria uma instância a partir dos dados da API.

        A API do Bulário retorna os dados em camelCase. Os campos
        ``principio_ativo`` e ``categoria`` não são retornados pela
        API e permanecem como ``None`` (mantidos na dataclass por
        compatibilidade).
        """

        def _opcional_str(valor: Any) -> Optional[str]:
            if valor is None:
                return None
            texto = str(valor).strip()
            return texto or None

        return cls(
            numero=_opcional_str(data.get("numeroRegistro")),
            nome=_opcional_str(data.get("nomeProduto")),
            principio_ativo=None,
            empresa=_opcional_str(data.get("razaoSocial")),
            categoria=None,
            data_publicacao=_opcional_str(data.get("data")),
            status=_opcional_str(data.get("dataAtualizacao")),
            id_bula_paciente=_opcional_str(data.get("idBulaPacienteProtegido")),
            id_bula_profissional=_opcional_str(
                data.get("idBulaProfissionalProtegido")
            ),
            dados_extras={
                k: v for k, v in data.items() if k not in cls._CAMPOS_CONHECIDOS
            },
        )

    @property
    def tem_bula_paciente(self) -> bool:
        """Verifica se há bula do paciente disponível."""
        return self.id_bula_paciente is not None

    @property
    def tem_bula_profissional(self) -> bool:
        """Verifica se há bula do profissional disponível."""
        return self.id_bula_profissional is not None

    @property
    def nome_arquivo_seguro(self) -> str:
        """Retorna o nome do medicamento sanitizado para uso em nome de arquivo."""
        return sanitizar_nome_arquivo(self.nome or "")

    def nome_arquivo_bula(self, sufixo: str) -> str:
        """Monta nome de arquivo único para uma bula deste medicamento.

        Formato: ``{numero}_{nome}_{sufixo}.pdf``. Inclui o ``numero`` de
        registro (único por produto ANVISA) para evitar colisões quando
        existem medicamentos com o mesmo nome comercial.
        """
        return montar_nome_arquivo(self.numero, self.nome, sufixo)

    def to_dict(self) -> Dict[str, Any]:
        """Converte o medicamento para um dicionário serializável."""
        resultado: Dict[str, Any] = {
            "numero": self.numero,
            "nome": self.nome,
            "principio_ativo": self.principio_ativo,
            "empresa": self.empresa,
            "categoria": self.categoria,
            "data_publicacao": self.data_publicacao,
            "status": self.status,
            "id_bula_paciente": self.id_bula_paciente,
            "id_bula_profissional": self.id_bula_profissional,
        }
        resultado.update(self.dados_extras)
        return resultado

    def __repr__(self) -> str:
        return (
            f"Medicamento(nome={self.nome!r}, "
            f"empresa={self.empresa!r}, "
            f"numero={self.numero!r})"
        )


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
        medicamentos_raw = data.get("content", []) or []
        medicamentos = [Medicamento.from_api_response(m) for m in medicamentos_raw]

        total_elements = int(data.get("totalElements", 0) or 0)
        page_size = int(data.get("size", DEFAULT_PAGE_SIZE) or DEFAULT_PAGE_SIZE)
        if page_size > 0 and total_elements > 0:
            total_pages = math.ceil(total_elements / page_size)
        else:
            total_pages = 1

        numero_pagina_api = int(data.get("number", 0) or 0)
        return cls(
            medicamentos=medicamentos,
            total_registros=total_elements,
            pagina_atual=numero_pagina_api + 1,
            total_paginas=total_pages,
            dados_brutos=data,
        )

    @property
    def tem_proxima_pagina(self) -> bool:
        """Verifica se há próxima página disponível."""
        return self.pagina_atual < self.total_paginas

    @property
    def vazio(self) -> bool:
        """Retorna True se não há medicamentos na resposta."""
        return len(self.medicamentos) == 0

    def __len__(self) -> int:
        return len(self.medicamentos)
