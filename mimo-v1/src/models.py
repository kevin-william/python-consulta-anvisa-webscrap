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
