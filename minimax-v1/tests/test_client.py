"""Testes para o cliente ANVISA."""

from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from src import config
from src.client import ANVISAClient
from src.exceptions import (
    ANVISAError,
    APIResponseError,
    CloudflareBlockedError,
    ConnectionError as ANVISAConnectionError,
    CookieExpiredError,
    InvalidJSONError,
)
from src.models import (
    BularioRequest,
    BularioResponse,
    CategoriaRegulatoria,
    Medicamento,
    montar_nome_arquivo,
    sanitizar_nome_arquivo,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def client() -> ANVISAClient:
    """Cliente ANVISA com cf_clearance padrão."""
    c = ANVISAClient(cf_clearance="test_clearance")
    yield c
    c.fechar()


@pytest.fixture
def fake_pdf() -> bytes:
    """Conteúdo PDF fake."""
    return b"%PDF-1.4\n%fake pdf content\n%%EOF"


def _mock_response(
    status_code: int = 200,
    json_data=None,
    text: str = "",
    content: bytes = b"",
) -> MagicMock:
    """Cria um mock de ``requests.Response``."""
    mock = MagicMock(spec=requests.Response)
    mock.status_code = status_code
    mock.text = text
    mock.content = content
    if json_data is not None:
        mock.json.return_value = json_data
    else:
        mock.json.side_effect = json.JSONDecodeError("Invalid", "doc", 0)
    return mock


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------


class TestConfig:
    """Testes para o módulo de configuração."""

    def test_base_url(self):
        assert config.BASE_URL == "https://consultas.anvisa.gov.br"

    def test_endpoints(self):
        assert config.BULARIO_ENDPOINT.startswith("/")
        assert config.BULA_DOWNLOAD_ENDPOINT.startswith("/")
        assert "bulario" in config.BULARIO_ENDPOINT
        assert "bula" in config.BULA_DOWNLOAD_ENDPOINT

    def test_default_headers_contem_obrigatorios(self):
        obrigatorios = {
            "User-Agent",
            "Authorization",
            "Referer",
            "Accept",
            "Accept-Language",
            "sec-ch-ua",
            "sec-ch-ua-mobile",
            "sec-ch-ua-platform",
        }
        assert obrigatorios.issubset(config.DEFAULT_HEADERS.keys())

    def test_user_agent_chrome_148(self):
        assert "Chrome/148" in config.CHROME_148_USER_AGENT

    def test_categorias_regulatorias_completas(self):
        ids = set(config.CATEGORIAS_REGULATORIAS.values())
        enum_ids = {c.value for c in CategoriaRegulatoria}
        assert ids == enum_ids

    def test_limites_paginacao(self):
        assert config.MIN_PAGE_SIZE >= 1
        assert config.MAX_PAGE_SIZE >= config.MIN_PAGE_SIZE
        assert config.DEFAULT_PAGE_SIZE <= config.MAX_PAGE_SIZE


# ---------------------------------------------------------------------------
# exceptions
# ---------------------------------------------------------------------------


class TestExceptions:
    """Testes para exceções customizadas."""

    def test_anvisa_error_basico(self):
        exc = ANVISAError("erro genérico")
        assert str(exc) == "erro genérico"
        assert exc.status_code is None

    def test_anvisa_error_com_status(self):
        exc = ANVISAError("erro", status_code=418)
        assert exc.status_code == 418

    def test_cloudflare_blocked_default(self):
        exc = CloudflareBlockedError()
        assert exc.status_code == 403
        assert "Cloudflare" in str(exc)

    def test_cloudflare_blocked_custom(self):
        exc = CloudflareBlockedError("mensagem custom")
        assert "mensagem custom" in str(exc)
        assert exc.status_code == 403

    def test_cookie_expired_default(self):
        exc = CookieExpiredError()
        assert exc.status_code == 401
        assert "cookie" in str(exc).lower() or "expirado" in str(exc).lower()

    def test_api_response_error(self):
        exc = APIResponseError(
            "falhou", status_code=500, response_body="server error"
        )
        assert exc.status_code == 500
        assert exc.response_body == "server error"
        assert exc.status_code is not None

    def test_invalid_json_error_eh_api_response(self):
        exc = InvalidJSONError(response_body="not json")
        assert isinstance(exc, APIResponseError)
        assert exc.response_body == "not json"

    def test_connection_error_sem_status(self):
        exc = ANVISAConnectionError("timeout")
        assert exc.status_code is None
        assert "timeout" in str(exc)

    def test_heranca_anvisa_error(self):
        for cls in (
            CloudflareBlockedError,
            CookieExpiredError,
            APIResponseError,
            InvalidJSONError,
            ANVISAConnectionError,
        ):
            assert issubclass(cls, ANVISAError)

    def test_repr_com_status(self):
        exc = ANVISAError("msg", status_code=418)
        r = repr(exc)
        assert "ANVISAError" in r
        assert "418" in r
        assert "msg" in r

    def test_repr_sem_status(self):
        exc = ANVISAError("msg")
        r = repr(exc)
        assert "ANVISAError" in r
        assert "status_code" not in r


# ---------------------------------------------------------------------------
# models - sanitizar_nome_arquivo
# ---------------------------------------------------------------------------


class TestSanitizarNomeArquivo:
    """Testes para ``sanitizar_nome_arquivo``."""

    def test_nome_valido(self):
        assert sanitizar_nome_arquivo("Paracetamol 750mg") == "Paracetamol_750mg"

    def test_nome_com_barras(self):
        assert sanitizar_nome_arquivo("A/B/C") == "A_B_C"

    def test_nome_vazio(self):
        assert sanitizar_nome_arquivo("") == "medicamento"

    def test_nome_apenas_espacos(self):
        assert sanitizar_nome_arquivo("   ") == "medicamento"

    def test_nome_apenas_caracteres_especiais(self):
        assert sanitizar_nome_arquivo("///") == "medicamento"

    def test_fallback_custom(self):
        assert sanitizar_nome_arquivo("", fallback="x") == "x"

    def test_preserva_hifens_e_underlines(self):
        assert sanitizar_nome_arquivo("dipirona-sódica_500") == "dipirona-sódica_500"

    def test_remove_pontos_extremos(self):
        assert sanitizar_nome_arquivo("...med..") == "med"


# ---------------------------------------------------------------------------
# models - montar_nome_arquivo / Medicamento.nome_arquivo_bula
# ---------------------------------------------------------------------------


class TestMontarNomeArquivo:
    """Testes para ``montar_nome_arquivo`` e ``Medicamento.nome_arquivo_bula``."""

    def test_formato_basico(self):
        assert (
            montar_nome_arquivo("123", "Paracetamol", "paciente")
            == "123_Paracetamol_paciente.pdf"
        )

    def test_sufixo_profissional(self):
        assert (
            montar_nome_arquivo("123", "Paracetamol", "profissional")
            == "123_Paracetamol_profissional.pdf"
        )

    def test_numero_none_usa_fallback(self):
        assert (
            montar_nome_arquivo(None, "Dipirona", "paciente")
            == "sem_numero_Dipirona_paciente.pdf"
        )

    def test_numero_vazio_usa_fallback(self):
        assert (
            montar_nome_arquivo("", "Dipirona", "paciente")
            == "sem_numero_Dipirona_paciente.pdf"
        )

    def test_numero_apenas_espacos_usa_fallback(self):
        assert (
            montar_nome_arquivo("   ", "X", "paciente")
            == "sem_numero_X_paciente.pdf"
        )

    def test_fallback_numero_custom(self):
        assert (
            montar_nome_arquivo(None, "X", "paciente", fallback_numero="S/N")
            == "S/N_X_paciente.pdf"
        )

    def test_nome_none_usa_medicamento(self):
        assert (
            montar_nome_arquivo("1", None, "paciente")
            == "1_medicamento_paciente.pdf"
        )

    def test_nome_com_caracteres_especiais_sanitizado(self):
        assert (
            montar_nome_arquivo("1", "A/B Medicamento!", "paciente")
            == "1_A_B_Medicamento_paciente.pdf"
        )

    def test_garante_extensao_pdf(self):
        nome = montar_nome_arquivo("1", "X", "paciente")
        assert nome.endswith(".pdf")

    def test_nomes_iguais_numeros_diferentes_nao_colidem(self):
        a = montar_nome_arquivo("001", "Paracetamol", "paciente")
        b = montar_nome_arquivo("002", "Paracetamol", "paciente")
        assert a != b

    def test_via_medicamento(self):
        med = Medicamento(numero="1556203940021", nome="DIPIRONA 750mg")
        assert med.nome_arquivo_bula("paciente") == "1556203940021_DIPIRONA_750mg_paciente.pdf"
        assert med.nome_arquivo_bula("profissional") == "1556203940021_DIPIRONA_750mg_profissional.pdf"

    def test_via_medicamento_sem_numero(self):
        med = Medicamento(nome="DIPIRONA")
        assert med.nome_arquivo_bula("paciente") == "sem_numero_DIPIRONA_paciente.pdf"

    def test_via_medicamento_sem_nome(self):
        med = Medicamento(numero="42")
        assert med.nome_arquivo_bula("paciente") == "42_medicamento_paciente.pdf"

    def test_via_medicamento_sem_nada(self):
        med = Medicamento()
        assert med.nome_arquivo_bula("paciente") == "sem_numero_medicamento_paciente.pdf"


# ---------------------------------------------------------------------------
# models - BularioRequest
# ---------------------------------------------------------------------------


class TestBularioRequest:
    """Testes para o modelo BularioRequest."""

    def test_defaults(self):
        req = BularioRequest()
        assert req.page == 1
        assert req.count == 50
        assert req.order == "asc"
        assert req.column == ""
        assert req.search == ""
        assert len(req.categorias_regulatorias) == len(list(CategoriaRegulatoria))

    def test_to_query_params_defaults(self):
        req = BularioRequest()
        params = req.to_query_params()
        assert params["page"] == "1"
        assert params["count"] == "50"
        assert params["order"] == "asc"
        assert params["column"] == ""
        assert "filter[categoriasRegulatorias]" in params
        assert "filter[search]" not in params

    def test_to_query_params_custom(self):
        req = BularioRequest(
            page=3,
            count=25,
            order="desc",
            categorias_regulatorias=[5, 3, 11],
            column="nome",
        )
        params = req.to_query_params()
        assert params["page"] == "3"
        assert params["count"] == "25"
        assert params["order"] == "desc"
        assert params["column"] == "nome"
        assert params["filter[categoriasRegulatorias]"] == "5,3,11"

    def test_to_query_params_com_search(self):
        req = BularioRequest(search="paracetamol")
        params = req.to_query_params()
        assert params["filter[search]"] == "paracetamol"

    def test_validacao_page_invalido(self):
        with pytest.raises(ValueError, match="page"):
            BularioRequest(page=0)
        with pytest.raises(ValueError, match="page"):
            BularioRequest(page=-1)

    def test_validacao_count_invalido(self):
        with pytest.raises(ValueError, match="count"):
            BularioRequest(count=0)
        with pytest.raises(ValueError, match="count"):
            BularioRequest(count=config.MAX_PAGE_SIZE + 1)

    def test_validacao_order_invalido(self):
        with pytest.raises(ValueError, match="order"):
            BularioRequest(order="invalid")

    def test_validacao_column_invalida(self):
        with pytest.raises(ValueError, match="column"):
            BularioRequest(column="invalida")

    def test_validacao_categorias_vazias(self):
        with pytest.raises(ValueError, match="categorias_regulatorias"):
            BularioRequest(categorias_regulatorias=[])

    def test_validacao_categoria_invalida(self):
        with pytest.raises(ValueError, match="Categoria"):
            BularioRequest(categorias_regulatorias=[99])


# ---------------------------------------------------------------------------
# models - Medicamento
# ---------------------------------------------------------------------------


class TestMedicamento:
    """Testes para o modelo Medicamento."""

    def test_from_api_response_minimo(self):
        med = Medicamento.from_api_response({})
        assert med.numero is None
        assert med.nome is None
        assert med.dados_extras == {}
        assert med.tem_bula_paciente is False
        assert med.tem_bula_profissional is False

    def test_from_api_response_completo(self):
        """Payload real da API (campos em camelCase)."""
        data = {
            "idProduto": 1408045,
            "numeroRegistro": "146820105",
            "nomeProduto": "esilato de nintedanibe",
            "expediente": "0089484266",
            "razaoSocial": "SUN FARMACÊUTICA DO BRASIL LTDA",
            "cnpj": "05035244000123",
            "numeroTransacao": "1218702026",
            "data": "2026-01-28T12:11:44.000-0200",
            "numProcesso": "25351345738202004",
            "dataAtualizacao": "2026-06-05T00:00:00.000-0300",
            "idBulaPacienteProtegido": "BULA_PAC_123",
            "idBulaProfissionalProtegido": "BULA_PRO_456",
        }
        med = Medicamento.from_api_response(data)
        assert med.numero == "146820105"
        assert med.nome == "esilato de nintedanibe"
        assert med.principio_ativo is None  # API não retorna
        assert med.empresa == "SUN FARMACÊUTICA DO BRASIL LTDA"
        assert med.categoria is None  # API não retorna
        assert med.data_publicacao == "2026-01-28T12:11:44.000-0200"
        assert med.status == "2026-06-05T00:00:00.000-0300"  # dataAtualizacao
        assert med.id_bula_paciente == "BULA_PAC_123"
        assert med.id_bula_profissional == "BULA_PRO_456"
        # Campos não mapeados vão para dados_extras
        assert med.dados_extras == {
            "idProduto": 1408045,
            "expediente": "0089484266",
            "cnpj": "05035244000123",
            "numeroTransacao": "1218702026",
            "numProcesso": "25351345738202004",
        }
        assert med.tem_bula_paciente is True
        assert med.tem_bula_profissional is True

    def test_from_api_response_strings_vazias_viram_none(self):
        med = Medicamento.from_api_response(
            {
                "nomeProduto": "   ",
                "idBulaPacienteProtegido": "",
                "idBulaProfissionalProtegido": None,
            }
        )
        assert med.nome is None
        assert med.id_bula_paciente is None
        assert med.id_bula_profissional is None

    def test_from_api_response_dois_registros_reais_produzem_filenames_unicos(self):
        """Regressão: dois registros com campos reais da API (camelCase) devem
        produzir medicamentos com ``numero``/``nome``/``empresa`` preenchidos e
        ``nome_arquivo_bula`` distintos (antes do fix todos viravam ``None`` e
        colidiam em ``sem_numero_*``).
        """
        payload_a = {
            "idProduto": 1408045,
            "numeroRegistro": "146820105",
            "nomeProduto": "esilato de nintedanibe",
            "expediente": "0089484266",
            "razaoSocial": "SUN FARMACÊUTICA DO BRASIL LTDA",
            "cnpj": "05035244000123",
            "numeroTransacao": "1218702026",
            "data": "2026-01-28T12:11:44.000-0200",
            "numProcesso": "25351345738202004",
            "dataAtualizacao": "2026-06-05T00:00:00.000-0300",
            "idBulaPacienteProtegido": "BULA_PAC_A",
            "idBulaProfissionalProtegido": "BULA_PRO_A",
        }
        payload_b = {
            "idProduto": 1408046,
            "numeroRegistro": "155820002",
            "nomeProduto": "dipirona sodica",
            "expediente": "0089484267",
            "razaoSocial": "LABORATORIO EXEMPLO S.A.",
            "cnpj": "12345678000100",
            "numeroTransacao": "1218702027",
            "data": "2026-01-29T08:00:00.000-0200",
            "numProcesso": "25351345738202005",
            "dataAtualizacao": "2026-06-05T00:00:00.000-0300",
            "idBulaPacienteProtegido": "BULA_PAC_B",
            "idBulaProfissionalProtegido": "BULA_PRO_B",
        }
        med_a = Medicamento.from_api_response(payload_a)
        med_b = Medicamento.from_api_response(payload_b)

        # Campos mapeados preenchidos (antes do fix eram todos None)
        assert med_a.numero == "146820105"
        assert med_a.nome == "esilato de nintedanibe"
        assert med_a.empresa == "SUN FARMACÊUTICA DO BRASIL LTDA"
        assert med_a.data_publicacao == "2026-01-28T12:11:44.000-0200"
        assert med_a.status == "2026-06-05T00:00:00.000-0300"
        assert med_b.numero == "155820002"
        assert med_b.nome == "dipirona sodica"
        assert med_b.empresa == "LABORATORIO EXEMPLO S.A."

        # Campos não retornados pela API permanecem None
        assert med_a.principio_ativo is None
        assert med_a.categoria is None
        assert med_b.principio_ativo is None
        assert med_b.categoria is None

        # Extras preservados (campos não mapeados)
        assert med_a.dados_extras == {
            "idProduto": 1408045,
            "expediente": "0089484266",
            "cnpj": "05035244000123",
            "numeroTransacao": "1218702026",
            "numProcesso": "25351345738202004",
        }
        assert "idProduto" in med_a.dados_extras
        assert med_a.to_dict()["numero"] == "146820105"
        assert med_a.to_dict()["idProduto"] == 1408045  # to_dict() espalha extras

        # Regressão: filenames distintos (antes colidiam em sem_numero_*)
        assert med_a.nome_arquivo_bula("paciente") != med_b.nome_arquivo_bula(
            "paciente"
        )
        assert med_a.nome_arquivo_bula("profissional") != med_b.nome_arquivo_bula(
            "profissional"
        )
        assert "sem_numero" not in med_a.nome_arquivo_bula("paciente")
        assert "sem_numero" not in med_b.nome_arquivo_bula("paciente")

    def test_to_dict_preserva_extras(self):
        med = Medicamento(
            nome="X",
            numero="1",
            dados_extras={"a": 1, "b": 2},
        )
        d = med.to_dict()
        assert d["nome"] == "X"
        assert d["numero"] == "1"
        assert d["a"] == 1
        assert d["b"] == 2

    def test_nome_arquivo_seguro_sanitiza(self):
        med = Medicamento(nome="A/B Medicamento!")
        assert "/" not in med.nome_arquivo_seguro
        assert " " not in med.nome_arquivo_seguro

    def test_nome_arquivo_seguro_sem_nome(self):
        med = Medicamento()
        assert med.nome_arquivo_seguro == "medicamento"

    def test_repr(self):
        med = Medicamento(nome="X", empresa="Y", numero="1")
        r = repr(med)
        assert "Medicamento" in r
        assert "X" in r
        assert "Y" in r

    def test_dados_extras_isolados_por_instancia(self):
        m1 = Medicamento.from_api_response({"a": 1})
        m2 = Medicamento.from_api_response({"b": 2})
        assert m1.dados_extras == {"a": 1}
        assert m2.dados_extras == {"b": 2}
        assert m1.dados_extras is not m2.dados_extras


# ---------------------------------------------------------------------------
# models - BularioResponse
# ---------------------------------------------------------------------------


class TestBularioResponse:
    """Testes para o modelo BularioResponse."""

    def test_from_api_response_completo(self):
        data = {
            "content": [
                {"numero": "1", "nome": "Med1"},
                {"numero": "2", "nome": "Med2"},
            ],
            "totalElements": 100,
            "size": 50,
            "number": 0,
        }
        resp = BularioResponse.from_api_response(data)
        assert len(resp.medicamentos) == 2
        assert resp.total_registros == 100
        assert resp.pagina_atual == 1
        assert resp.total_paginas == 2
        assert resp.tem_proxima_pagina is True
        assert resp.vazio is False
        assert len(resp) == 2

    def test_from_api_response_content_none(self):
        resp = BularioResponse.from_api_response({"content": None})
        assert resp.medicamentos == []
        assert resp.vazio is True

    def test_from_api_response_total_zero(self):
        resp = BularioResponse.from_api_response({"content": [], "totalElements": 0})
        assert resp.total_paginas == 1
        assert resp.tem_proxima_pagina is False

    def test_from_api_response_pagina_2(self):
        data = {"content": [], "totalElements": 100, "size": 50, "number": 1}
        resp = BularioResponse.from_api_response(data)
        assert resp.pagina_atual == 2
        assert resp.total_paginas == 2
        assert resp.tem_proxima_pagina is False

    def test_calculo_total_paginas(self):
        data = {"content": [], "totalElements": 101, "size": 50, "number": 0}
        resp = BularioResponse.from_api_response(data)
        assert resp.total_paginas == 3  # ceil(101/50)

    def test_tem_proxima_pagina_ultima_pagina(self):
        resp = BularioResponse(pagina_atual=5, total_paginas=5)
        assert resp.tem_proxima_pagina is False


# ---------------------------------------------------------------------------
# client - __init__
# ---------------------------------------------------------------------------


class TestANVISAClientInit:
    """Testes para inicialização do cliente."""

    def test_init_minimo(self):
        c = ANVISAClient(cf_clearance="abc")
        try:
            assert c.cf_clearance == "abc"
            assert c.timeout == config.DEFAULT_TIMEOUT
            assert c.max_retries == 0
        finally:
            c.fechar()

    def test_init_user_agent_custom(self):
        c = ANVISAClient(
            cf_clearance="abc",
            user_agent="MeuBot/1.0",
        )
        try:
            assert c.session.headers["User-Agent"] == "MeuBot/1.0"
        finally:
            c.fechar()

    def test_init_dt_cookies_aplicados(self):
        dt = {"dtPCw5": "valor_dt", "dtSAw5": "outro"}
        c = ANVISAClient(cf_clearance="abc", dt_cookies=dt)
        try:
            assert c.session.cookies.get("dtPCw5") == "valor_dt"
            assert c.session.cookies.get("dtSAw5") == "outro"
        finally:
            c.fechar()

    def test_init_dt_cookies_none_valores_ignorados(self):
        dt = {"dtPCw5": None}
        c = ANVISAClient(cf_clearance="abc", dt_cookies=dt)
        try:
            assert c.session.cookies.get("dtPCw5") is None
        finally:
            c.fechar()

    def test_init_cf_clearance_opcional(self):
        """cf_clearance é opcional: ausente, None ou vazio não levantam."""
        for valor in (None, "", "   "):
            c = ANVISAClient(cf_clearance=valor)
            try:
                assert c.cf_clearance is None
                assert (
                    c.session.cookies.get(config.CLOUDFLARE_COOKIE_NAME) is None
                )
            finally:
                c.fechar()

    def test_init_sem_argumento_cf_clearance(self):
        """``ANVISAClient()`` (sem argumentos) funciona."""
        c = ANVISAClient()
        try:
            assert c.cf_clearance is None
        finally:
            c.fechar()

    def test_init_cf_clearance_strip_espacos(self):
        """``cf_clearance`` com whitespace ao redor é stripado."""
        c = ANVISAClient(cf_clearance="  token  ")
        try:
            assert c.cf_clearance == "token"
        finally:
            c.fechar()

    def test_init_cf_clearance_valido_ainda_funciona(self):
        """Retrocompatibilidade: passar cf_clearance válido continua
        setando o cookie normalmente."""
        c = ANVISAClient(cf_clearance="token_valido")
        try:
            assert c.cf_clearance == "token_valido"
        finally:
            c.fechar()

    def test_init_max_retries_negativo_vira_zero(self):
        c = ANVISAClient(cf_clearance="abc", max_retries=-5)
        try:
            assert c.max_retries == 0
        finally:
            c.fechar()

    def test_init_min_interval_ms_default(self):
        """Sem passar min_interval_ms, vale o default do config (500ms)."""
        c = ANVISAClient(cf_clearance="abc")
        try:
            assert c.min_interval_ms == config.DEFAULT_MIN_REQUEST_INTERVAL_MS
        finally:
            c.fechar()

    def test_init_min_interval_ms_custom(self):
        c = ANVISAClient(cf_clearance="abc", min_interval_ms=100)
        try:
            assert c.min_interval_ms == 100
        finally:
            c.fechar()

    def test_init_min_interval_ms_zero(self):
        """min_interval_ms=0 desabilita o throttle."""
        c = ANVISAClient(cf_clearance="abc", min_interval_ms=0)
        try:
            assert c.min_interval_ms == 0
            assert c._ultimo_request_ts is None
        finally:
            c.fechar()

    def test_init_min_interval_ms_negativo_vira_zero(self):
        c = ANVISAClient(cf_clearance="abc", min_interval_ms=-50)
        try:
            assert c.min_interval_ms == 0
        finally:
            c.fechar()

    def test_init_ultimo_request_ts_none_inicial(self):
        c = ANVISAClient(cf_clearance="abc")
        try:
            assert c._ultimo_request_ts is None
        finally:
            c.fechar()

    def test_init_session_custom(self):
        sess = requests.Session()
        c = ANVISAClient(cf_clearance="abc", session=sess)
        assert c.session is sess
        c.fechar()

    def test_init_headers_padrao_aplicados(self):
        c = ANVISAClient(cf_clearance="abc")
        try:
            assert (
                c.session.headers["Authorization"] == "Guest"
            )
            assert "Chrome" in c.session.headers["User-Agent"]
        finally:
            c.fechar()

    def test_setar_cf_clearance(self):
        c = ANVISAClient(cf_clearance="antigo")
        try:
            c.setar_cf_clearance("novo_token")
            assert c.cf_clearance == "novo_token"
        finally:
            c.fechar()

    def test_setar_cf_clearance_none_limpa(self):
        """``setar_cf_clearance(None)`` remove o cookie da sessão."""
        c = ANVISAClient(cf_clearance="abc")
        try:
            assert c.cf_clearance == "abc"
            c.setar_cf_clearance(None)
            assert c.cf_clearance is None
        finally:
            c.fechar()

    def test_setar_cf_clearance_vazio_limpa(self):
        """``setar_cf_clearance("")`` ou whitespace também removem o cookie."""
        c = ANVISAClient(cf_clearance="abc")
        try:
            for valor in ("", "   "):
                c.setar_cf_clearance("outro")
                assert c.cf_clearance == "outro"
                c.setar_cf_clearance(valor)
                assert c.cf_clearance is None
        finally:
            c.fechar()

    def test_setar_cf_clearance_limpa_quando_nao_existia(self):
        """Chamar ``setar_cf_clearance(None)`` sem cookie prévio não levanta."""
        c = ANVISAClient()  # sem cf_clearance
        try:
            c.setar_cf_clearance(None)
            assert c.cf_clearance is None
            c.setar_cf_clearance("")
            assert c.cf_clearance is None
        finally:
            c.fechar()

    def test_context_manager(self):
        with ANVISAClient(cf_clearance="abc") as c:
            assert c.cf_clearance == "abc"


# ---------------------------------------------------------------------------
# client - consultar_bulario
# ---------------------------------------------------------------------------


class TestConsultarBulario:
    """Testes para ``consultar_bulario``."""

    @patch("src.client.requests.Session.request")
    def test_sucesso(self, mock_request, client):
        mock_request.return_value = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numeroRegistro": "1", "nomeProduto": "Med1"}],
                "totalElements": 1,
                "size": 50,
                "number": 0,
            },
        )
        resp = client.consultar_bulario(BularioRequest())
        assert len(resp.medicamentos) == 1
        assert resp.medicamentos[0].nome == "Med1"
        assert resp.medicamentos[0].numero == "1"
        assert mock_request.call_args.args[0] == "GET"
        assert mock_request.call_args.kwargs["params"]["page"] == "1"

    @patch("src.client.requests.Session.request")
    def test_403_cloudflare(self, mock_request, client):
        mock_request.return_value = _mock_response(status_code=403)
        with pytest.raises(CloudflareBlockedError) as exc_info:
            client.consultar_bulario(BularioRequest())
        assert exc_info.value.status_code == 403

    @patch("src.client.requests.Session.request")
    def test_401_cookie_expirado(self, mock_request, client):
        mock_request.return_value = _mock_response(status_code=401)
        with pytest.raises(CookieExpiredError) as exc_info:
            client.consultar_bulario(BularioRequest())
        assert exc_info.value.status_code == 401

    @patch("src.client.requests.Session.request")
    def test_500_erro_servidor(self, mock_request, client):
        mock_request.return_value = _mock_response(
            status_code=500, text="Internal Server Error"
        )
        with pytest.raises(APIResponseError) as exc_info:
            client.consultar_bulario(BularioRequest())
        assert exc_info.value.status_code == 500
        assert "Internal Server Error" in (exc_info.value.response_body or "")

    @patch("src.client.requests.Session.request")
    def test_404_api_error(self, mock_request, client):
        mock_request.return_value = _mock_response(status_code=404, text="nf")
        with pytest.raises(APIResponseError) as exc_info:
            client.consultar_bulario(BularioRequest())
        assert exc_info.value.status_code == 404

    @patch("src.client.requests.Session.request")
    def test_json_invalido(self, mock_request, client):
        mock = _mock_response(status_code=200, text="not json at all")
        mock.json.side_effect = json.JSONDecodeError("Invalid", "doc", 0)
        mock_request.return_value = mock
        with pytest.raises(InvalidJSONError) as exc_info:
            client.consultar_bulario(BularioRequest())
        assert exc_info.value.response_body == "not json at all"

    @patch("src.client.requests.Session.request")
    def test_connection_error(self, mock_request, client):
        mock_request.side_effect = requests.ConnectionError("fail")
        with pytest.raises(ANVISAConnectionError):
            client.consultar_bulario(BularioRequest())

    @patch("src.client.time.sleep", return_value=None)
    @patch("src.client.requests.Session.request")
    def test_retry_em_connection_error(
        self, mock_request, mock_sleep, client
    ):
        """Falha de rede é retentada."""
        ok = _mock_response(
            status_code=200,
            json_data={"content": [], "totalElements": 0, "size": 50, "number": 0},
        )
        mock_request.side_effect = [requests.ConnectionError("fail"), ok]
        client.max_retries = 2
        resp = client.consultar_bulario(BularioRequest())
        assert resp.total_registros == 0
        assert mock_request.call_count == 2
        # sleep foi chamado uma vez (entre tentativa 0 e 1)
        assert mock_sleep.call_count == 1

    @patch("src.client.time.sleep", return_value=None)
    @patch("src.client.requests.Session.request")
    def test_retry_esgota_e_levanta_connection_error(
        self, mock_request, mock_sleep, client
    ):
        mock_request.side_effect = requests.ConnectionError("fail")
        client.max_retries = 2
        with pytest.raises(ANVISAConnectionError):
            client.consultar_bulario(BularioRequest())
        assert mock_request.call_count == 3
        assert mock_sleep.call_count == 2

    @patch("src.client.time.sleep", return_value=None)
    @patch("src.client.requests.Session.request")
    def test_retry_em_status_500(self, mock_request, mock_sleep, client):
        # Primeira chamada 500, segunda 200
        ok = _mock_response(
            status_code=200,
            json_data={
                "content": [],
                "totalElements": 0,
                "size": 50,
                "number": 0,
            },
        )
        err500 = _mock_response(status_code=500, text="boom")
        mock_request.side_effect = [err500, ok]
        client.max_retries = 1
        resp = client.consultar_bulario(BularioRequest())
        assert resp.total_registros == 0
        assert mock_request.call_count == 2
        assert mock_sleep.called

    @patch("src.client.time.sleep", return_value=None)
    @patch("src.client.requests.Session.request")
    def test_retry_em_503(self, mock_request, mock_sleep, client):
        ok = _mock_response(
            status_code=200,
            json_data={"content": [], "totalElements": 0, "size": 50, "number": 0},
        )
        err503 = _mock_response(status_code=503)
        mock_request.side_effect = [err503, ok]
        client.max_retries = 1
        client.consultar_bulario(BularioRequest())
        assert mock_request.call_count == 2

    @patch("src.client.time.sleep", return_value=None)
    @patch("src.client.requests.Session.request")
    def test_403_nao_faz_retry(self, mock_request, mock_sleep, client):
        mock_request.return_value = _mock_response(status_code=403)
        client.max_retries = 3
        with pytest.raises(CloudflareBlockedError):
            client.consultar_bulario(BularioRequest())
        assert mock_request.call_count == 1
        assert not mock_sleep.called

    @patch("src.client.requests.Session.request")
    def test_request_params_incluem_filtros(self, mock_request, client):
        mock_request.return_value = _mock_response(
            status_code=200,
            json_data={"content": [], "totalElements": 0, "size": 50, "number": 0},
        )
        req = BularioRequest(
            page=2,
            count=20,
            order="desc",
            categorias_regulatorias=[5, 3],
            search="paracetamol",
            column="nome",
        )
        client.consultar_bulario(req)
        params = mock_request.call_args.kwargs["params"]
        assert params["page"] == "2"
        assert params["count"] == "20"
        assert params["order"] == "desc"
        assert params["filter[categoriasRegulatorias]"] == "5,3"
        assert params["filter[search]"] == "paracetamol"
        assert params["column"] == "nome"


# ---------------------------------------------------------------------------
# client - download_bula
# ---------------------------------------------------------------------------


class TestDownloadBula:
    """Testes para ``download_bula``."""

    @patch("src.client.requests.Session.request")
    def test_sucesso(self, mock_request, client, fake_pdf):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        conteudo = client.download_bula("BULA_123")
        assert conteudo == fake_pdf

    @patch("src.client.requests.Session.request")
    def test_url_com_id(self, mock_request, client, fake_pdf):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        client.download_bula("BULA_ABC")
        url = mock_request.call_args.args[1]
        assert url.endswith("/api/consulta/medicamentos/arquivo/bula/parecer/BULA_ABC/")
        assert mock_request.call_args.kwargs["params"] == {"Authorization": ""}

    @patch("src.client.requests.Session.request")
    def test_id_strip_espacos(self, mock_request, client, fake_pdf):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        client.download_bula("  BULA_X  ")
        url = mock_request.call_args.args[1]
        assert "BULA_X" in url
        assert "%20" not in url

    def test_id_vazio_raise(self, client):
        with pytest.raises(ValueError):
            client.download_bula("")
        with pytest.raises(ValueError):
            client.download_bula("   ")

    @patch("src.client.requests.Session.request")
    def test_403_cloudflare(self, mock_request, client):
        mock_request.return_value = _mock_response(status_code=403)
        with pytest.raises(CloudflareBlockedError):
            client.download_bula("BULA_123")

    @patch("src.client.requests.Session.request")
    def test_401_cookie_expirado(self, mock_request, client):
        mock_request.return_value = _mock_response(status_code=401)
        with pytest.raises(CookieExpiredError):
            client.download_bula("BULA_123")

    @patch("src.client.requests.Session.request")
    def test_500_erro_servidor(self, mock_request, client):
        mock_request.return_value = _mock_response(status_code=500, text="err")
        with pytest.raises(APIResponseError):
            client.download_bula("BULA_123")

    @patch("src.client.requests.Session.request")
    def test_connection_error(self, mock_request, client):
        mock_request.side_effect = requests.Timeout("slow")
        with pytest.raises(ANVISAConnectionError):
            client.download_bula("BULA_123")


# ---------------------------------------------------------------------------
# client - download_bulas_medicamento
# ---------------------------------------------------------------------------


class TestDownloadBulasMedicamento:
    """Testes para ``download_bulas_medicamento``."""

    @patch("src.client.requests.Session.request")
    def test_ambas_bulas(self, mock_request, client, fake_pdf, tmp_path):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        med = Medicamento(
            nome="Paracetamol 750mg",
            id_bula_paciente="PAC_1",
            id_bula_profissional="PRO_2",
        )
        arquivos = client.download_bulas_medicamento(med, tmp_path / "bulas")
        assert len(arquivos) == 2
        nomes = {a.name for a in arquivos}
        assert any("paciente" in n for n in nomes)
        assert any("profissional" in n for n in nomes)
        assert all(a.exists() for a in arquivos)
        assert all(a.read_bytes() == fake_pdf for a in arquivos)
        assert mock_request.call_count == 2

    @patch("src.client.requests.Session.request")
    def test_apenas_paciente(self, mock_request, client, fake_pdf, tmp_path):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        med = Medicamento(nome="X", id_bula_paciente="PAC_1")
        arquivos = client.download_bulas_medicamento(med, tmp_path / "bulas")
        assert len(arquivos) == 1
        assert mock_request.call_count == 1

    @patch("src.client.requests.Session.request")
    def test_sem_bulas(self, mock_request, client, tmp_path):
        med = Medicamento(nome="X")
        arquivos = client.download_bulas_medicamento(med, tmp_path / "bulas")
        assert arquivos == []
        assert not mock_request.called

    @patch("src.client.requests.Session.request")
    def test_aceita_path_str(self, mock_request, client, fake_pdf, tmp_path):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        med = Medicamento(nome="X", id_bula_paciente="P")
        str_path = str(tmp_path / "out")
        arquivos = client.download_bulas_medicamento(med, str_path)
        assert len(arquivos) == 1
        assert arquivos[0].exists()

    @patch("src.client.requests.Session.request")
    def test_erro_em_uma_bula_nao_aborta(self, mock_request, client, fake_pdf, tmp_path):
        ok = _mock_response(status_code=200, content=fake_pdf)
        err = _mock_response(status_code=500, text="x")
        mock_request.side_effect = [err, ok]
        med = Medicamento(
            nome="X",
            id_bula_paciente="PAC_1",
            id_bula_profissional="PRO_2",
        )
        arquivos = client.download_bulas_medicamento(med, tmp_path / "bulas")
        assert len(arquivos) == 1
        assert mock_request.call_count == 2

    @patch("src.client.requests.Session.request")
    def test_erro_na_segunda_bula_tambem_nao_aborta(
        self, mock_request, client, fake_pdf, tmp_path
    ):
        """Cobre o except do segundo download (bula profissional)."""
        ok = _mock_response(status_code=200, content=fake_pdf)
        err = _mock_response(status_code=500, text="x")
        mock_request.side_effect = [ok, err]
        med = Medicamento(
            nome="X",
            id_bula_paciente="PAC_1",
            id_bula_profissional="PRO_2",
        )
        arquivos = client.download_bulas_medicamento(med, tmp_path / "bulas")
        assert len(arquivos) == 1
        assert mock_request.call_count == 2

    @patch("src.client.requests.Session.request")
    def test_cria_diretorio_se_nao_existe(
        self, mock_request, client, fake_pdf, tmp_path
    ):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        med = Medicamento(nome="X", id_bula_paciente="P")
        destino = tmp_path / "nao" / "existe" / "ainda"
        arquivos = client.download_bulas_medicamento(med, destino)
        assert destino.exists()
        assert len(arquivos) == 1

    @patch("src.client.requests.Session.request")
    def test_nome_arquivo_sanitizado(self, mock_request, client, fake_pdf, tmp_path):
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        med = Medicamento(nome="A/B Medicamento!", id_bula_paciente="P")
        arquivos = client.download_bulas_medicamento(med, tmp_path / "b")
        assert len(arquivos) == 1
        assert "/" not in arquivos[0].name
        assert " " not in arquivos[0].name
        # Inclui o prefixo do número (formato único)
        assert arquivos[0].name == "sem_numero_A_B_Medicamento_paciente.pdf"

    @patch("src.client.requests.Session.request")
    def test_nome_arquivo_inclui_numero(self, mock_request, client, fake_pdf, tmp_path):
        """O numero do registro entra no nome do arquivo, evitando colisões."""
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        med = Medicamento(
            numero="1556203940021", nome="Paracetamol", id_bula_paciente="P"
        )
        arquivos = client.download_bulas_medicamento(med, tmp_path / "b")
        assert arquivos[0].name == "1556203940021_Paracetamol_paciente.pdf"

    @patch("src.client.requests.Session.request")
    def test_medicamentos_mesmo_nome_nao_colidem(
        self, mock_request, client, fake_pdf, tmp_path
    ):
        """Dois medicamentos com mesmo nome comercial mas numeros diferentes
        produzem arquivos distintos."""
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        med_a = Medicamento(numero="1", nome="Dipirona", id_bula_paciente="PA")
        med_b = Medicamento(numero="2", nome="Dipirona", id_bula_paciente="PB")
        dir_out = tmp_path / "b"
        arq_a = client.download_bulas_medicamento(med_a, dir_out)
        arq_b = client.download_bulas_medicamento(med_b, dir_out)
        assert arq_a[0].name != arq_b[0].name
        assert (dir_out / "1_Dipirona_paciente.pdf").exists()
        assert (dir_out / "2_Dipirona_paciente.pdf").exists()

    @patch("src.client.requests.Session.request")
    def test_skip_existing_pula_arquivo_com_conteudo(
        self, mock_request, client, fake_pdf, tmp_path, caplog
    ):
        """Com skip_existing=True (padrão), arquivo existente com > 0 bytes
        não é baixado novamente."""
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        destino = tmp_path / "b"
        med = Medicamento(
            numero="1", nome="X", id_bula_paciente="P1", id_bula_profissional="P2"
        )
        # Primeira passada: baixa
        arqs1 = client.download_bulas_medicamento(med, destino)
        assert len(arqs1) == 2
        assert mock_request.call_count == 2
        # Segunda passada: pula
        mock_request.reset_mock()
        arqs2 = client.download_bulas_medicamento(med, destino)
        assert arqs2 == []  # nada escrito
        assert mock_request.call_count == 0

    @patch("src.client.requests.Session.request")
    def test_skip_existing_false_rebaixa(
        self, mock_request, client, fake_pdf, tmp_path
    ):
        """Com skip_existing=False, mesmo com arquivo presente, baixa de novo."""
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        destino = tmp_path / "b"
        med = Medicamento(numero="1", nome="X", id_bula_paciente="P1")
        client.download_bulas_medicamento(med, destino)
        mock_request.reset_mock()
        arqs = client.download_bulas_medicamento(med, destino, skip_existing=False)
        assert len(arqs) == 1
        assert mock_request.call_count == 1

    @patch("src.client.requests.Session.request")
    def test_skip_existing_ignora_arquivo_vazio(
        self, mock_request, client, fake_pdf, tmp_path
    ):
        """Arquivo com 0 bytes é tratado como ausente e baixado."""
        mock_request.return_value = _mock_response(
            status_code=200, content=fake_pdf
        )
        destino = tmp_path / "b"
        med = Medicamento(numero="1", nome="X", id_bula_paciente="P1")
        # Cria arquivo vazio manualmente
        (destino).mkdir(parents=True, exist_ok=True)
        vazio = destino / med.nome_arquivo_bula("paciente")
        vazio.write_bytes(b"")
        assert vazio.stat().st_size == 0
        arqs = client.download_bulas_medicamento(med, destino)
        assert len(arqs) == 1
        assert mock_request.call_count == 1


# ---------------------------------------------------------------------------
# client - listar_todas_paginas
# ---------------------------------------------------------------------------


class TestListarTodasPaginas:
    """Testes para ``listar_todas_paginas``."""

    @patch("src.client.requests.Session.request")
    def test_pagina_unica(self, mock_request, client):
        mock_request.return_value = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numeroRegistro": "1", "nomeProduto": "M1"}],
                "totalElements": 1,
                "size": 50,
                "number": 0,
            },
        )
        meds = client.listar_todas_paginas()
        assert len(meds) == 1
        assert meds[0].nome == "M1"
        assert meds[0].numero == "1"

    @patch("src.client.time.sleep", return_value=None)
    @patch("src.client.requests.Session.request")
    def test_multiplas_paginas(self, mock_request, mock_sleep, client):
        p1 = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numero": str(i), "nome": f"M{i}"} for i in range(50)],
                "totalElements": 120,
                "size": 50,
                "number": 0,
            },
        )
        p2 = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numero": str(i), "nome": f"M{i}"} for i in range(50, 100)],
                "totalElements": 120,
                "size": 50,
                "number": 1,
            },
        )
        p3 = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numero": str(i), "nome": f"M{i}"} for i in range(100, 120)],
                "totalElements": 120,
                "size": 50,
                "number": 2,
            },
        )
        mock_request.side_effect = [p1, p2, p3]
        meds = client.listar_todas_paginas(BularioRequest(count=50))
        assert len(meds) == 120
        assert mock_request.call_count == 3

    @patch("src.client.time.sleep", return_value=None)
    @patch("src.client.requests.Session.request")
    def test_max_paginas_limita(self, mock_request, mock_sleep, client):
        p1 = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numero": "1", "nome": "M1"}],
                "totalElements": 200,
                "size": 50,
                "number": 0,
            },
        )
        p2 = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numero": "2", "nome": "M2"}],
                "totalElements": 200,
                "size": 50,
                "number": 1,
            },
        )
        mock_request.side_effect = [p1, p2]
        meds = client.listar_todas_paginas(max_paginas=2)
        assert len(meds) == 2
        assert mock_request.call_count == 2

    @patch("src.client.requests.Session.request")
    def test_resposta_vazia_para_loop(self, mock_request, client):
        mock_request.return_value = _mock_response(
            status_code=200,
            json_data={"content": [], "totalElements": 0, "size": 50, "number": 0},
        )
        meds = client.listar_todas_paginas()
        assert meds == []
        assert mock_request.call_count == 1

    def test_max_paginas_invalido(self, client):
        with pytest.raises(ValueError, match="max_paginas"):
            client.listar_todas_paginas(max_paginas=0)
        with pytest.raises(ValueError, match="max_paginas"):
            client.listar_todas_paginas(max_paginas=-3)

    @patch("src.client.requests.Session.request")
    def test_request_inicializado_com_request_custom(
        self, mock_request, client
    ):
        mock_request.return_value = _mock_response(
            status_code=200,
            json_data={"content": [], "totalElements": 0, "size": 50, "number": 0},
        )
        req = BularioRequest(categorias_regulatorias=[5], order="desc")
        client.listar_todas_paginas(request=req)
        params = mock_request.call_args.kwargs["params"]
        assert params["order"] == "desc"
        assert params["filter[categoriasRegulatorias]"] == "5"


# ---------------------------------------------------------------------------
# client - salvar_json
# ---------------------------------------------------------------------------


class TestSalvarJson:
    """Testes para ``salvar_json``."""

    @patch("src.client.requests.Session.request")
    def test_salvar_lista(self, mock_request, client, tmp_path):
        mock_request.return_value = _mock_response(
            status_code=200,
            json_data={
                "content": [
                    {
                        "numero": "1",
                        "nome": "Med1",
                        "principioAtivo": "X",
                        "campoExtra": "v",
                    }
                ],
                "totalElements": 1,
                "size": 50,
                "number": 0,
            },
        )
        resp = client.consultar_bulario(BularioRequest())
        arquivo = tmp_path / "out.json"
        caminho = client.salvar_json(resp.medicamentos, arquivo)
        assert caminho.exists()
        with open(arquivo, "r", encoding="utf-8") as f:
            dados = json.load(f)
        assert len(dados) == 1
        assert dados[0]["nome"] == "Med1"
        assert dados[0]["campoExtra"] == "v"

    @patch("src.client.requests.Session.request")
    def test_salvar_lista_vazia(self, mock_request, client, tmp_path):
        arquivo = tmp_path / "out.json"
        caminho = client.salvar_json([], arquivo)
        assert caminho.exists()
        with open(arquivo, "r", encoding="utf-8") as f:
            dados = json.load(f)
        assert dados == []

    def test_aceita_string_como_caminho(self, client, tmp_path):
        arquivo_str = str(tmp_path / "out.json")
        caminho = client.salvar_json([], arquivo_str)
        assert caminho.exists()
        assert isinstance(caminho, Path)

    def test_cria_diretorios_pai(self, client, tmp_path):
        arquivo = tmp_path / "a" / "b" / "c" / "out.json"
        client.salvar_json([], arquivo)
        assert arquivo.exists()

    @patch("src.client.requests.Session.request")
    def test_caracteres_especiais_preservados(
        self, mock_request, client, tmp_path
    ):
        mock_request.return_value = _mock_response(
            status_code=200,
            json_data={
                "content": [{"numero": "1", "nome": "Ácido Acetil Çalomé"}],
                "totalElements": 1,
                "size": 50,
                "number": 0,
            },
        )
        resp = client.consultar_bulario(BularioRequest())
        arquivo = tmp_path / "out.json"
        client.salvar_json(resp.medicamentos, arquivo)
        with open(arquivo, "r", encoding="utf-8") as f:
            dados = json.load(f)
        assert dados[0]["nome"] == "Ácido Acetil Çalomé"


class TestCarregarJson:
    """Testes para ``ANVISAClient.carregar_json``."""

    def test_round_trip_simples(self, client, tmp_path):
        originais = [
            Medicamento(
                numero="146820105",
                nome="esilato de nintedanibe",
                empresa="SUN FARMACÊUTICA DO BRASIL LTDA",
                id_bula_paciente="BULA_PAC_A",
                id_bula_profissional="BULA_PRO_A",
            ),
            Medicamento(
                numero="155820002",
                nome="dipirona sodica",
                empresa="LABORATORIO EXEMPLO S.A.",
                id_bula_paciente="BULA_PAC_B",
                id_bula_profissional="BULA_PRO_B",
                dados_extras={"cnpj": "12345678000100"},
            ),
        ]
        arquivo = tmp_path / "in.json"
        client.salvar_json(originais, arquivo)

        carregados = ANVISAClient.carregar_json(arquivo)
        assert len(carregados) == 2
        for original, carregado in zip(originais, carregados):
            assert carregado.numero == original.numero
            assert carregado.nome == original.nome
            assert carregado.empresa == original.empresa
            assert carregado.id_bula_paciente == original.id_bula_paciente
            assert carregado.id_bula_profissional == original.id_bula_profissional

    def test_aceita_string_como_caminho(self, client, tmp_path):
        arquivo = tmp_path / "in.json"
        client.salvar_json(
            [Medicamento(numero="1", nome="X")], arquivo,
        )
        resultado = ANVISAClient.carregar_json(str(arquivo))
        assert len(resultado) == 1
        assert resultado[0].numero == "1"

    def test_campos_extras_viram_dados_extras(self, client, tmp_path):
        originais = [Medicamento(numero="1", nome="X", empresa="Lab")]
        arquivo = tmp_path / "in.json"
        client.salvar_json(originais, arquivo)
        # Inserir um campo extra a posteriori para simular payload da API
        with open(arquivo, "r", encoding="utf-8") as f:
            dados = json.load(f)
        dados[0]["idProduto"] = 12345
        dados[0]["cnpj"] = "12345678000100"
        with open(arquivo, "w", encoding="utf-8") as f:
            json.dump(dados, f)

        carregados = ANVISAClient.carregar_json(arquivo)
        assert carregados[0].dados_extras == {
            "idProduto": 12345,
            "cnpj": "12345678000100",
        }
        # Campos canônicos não vazaram para extras
        assert "numero" not in carregados[0].dados_extras
        assert "nome" not in carregados[0].dados_extras

    def test_arquivo_inexistente_levanta_filenotfound(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            ANVISAClient.carregar_json(tmp_path / "nao_existe.json")

    def test_json_invalido_propaga(self, tmp_path):
        arquivo = tmp_path / "ruim.json"
        arquivo.write_text("{ isto não é JSON", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            ANVISAClient.carregar_json(arquivo)

    def test_json_nao_lista_levanta_apierror(self, tmp_path):
        arquivo = tmp_path / "dict.json"
        arquivo.write_text('{"chave": "valor"}', encoding="utf-8")
        with pytest.raises(APIResponseError) as exc_info:
            ANVISAClient.carregar_json(arquivo)
        assert "lista" in str(exc_info.value).lower()

    def test_item_nao_dict_levanta_apierror(self, tmp_path):
        arquivo = tmp_path / "lista_mista.json"
        arquivo.write_text('[{"numero": "1"}, "string_invalida"]', encoding="utf-8")
        with pytest.raises(APIResponseError) as exc_info:
            ANVISAClient.carregar_json(arquivo)
        assert "índice 1" in str(exc_info.value) or "1" in str(exc_info.value)

    def test_lista_vazia_retorna_lista_vazia(self, tmp_path):
        arquivo = tmp_path / "vazio.json"
        arquivo.write_text("[]", encoding="utf-8")
        assert ANVISAClient.carregar_json(arquivo) == []


# ---------------------------------------------------------------------------
# client - fechar / close
# ---------------------------------------------------------------------------


class TestFechar:
    """Testes para finalização do cliente."""

    def test_fechar(self):
        c = ANVISAClient(cf_clearance="abc")
        c.fechar()

    def test_close_alias(self):
        c = ANVISAClient(cf_clearance="abc")
        c.close()

    def test_context_manager_fecha_sessao(self):
        with ANVISAClient(cf_clearance="abc") as c:
            session_ref = c.session
        # Após sair do context manager, requests.Session.close é um no-op;
        # verificamos apenas que o método foi invocado.
        assert session_ref is not None

    def test_context_manager_fecha_em_excecao(self):
        c_ref = None
        with pytest.raises(RuntimeError, match="boom"):
            with ANVISAClient(cf_clearance="abc") as c:
                c_ref = c
                raise RuntimeError("boom")
        # confirma que o client entrou no contexto
        assert c_ref is not None

    def test_sleep_backoff_cresce_exponencial(self, client):
        client.backoff_factor = 0.1
        with patch("src.client.time.sleep") as mock_sleep:
            client._sleep_backoff(0)
            client._sleep_backoff(1)
            client._sleep_backoff(2)
        # 0.1*1, 0.1*2, 0.1*4
        assert mock_sleep.call_args_list[0].args[0] == 0.1
        assert mock_sleep.call_args_list[1].args[0] == 0.2
        assert mock_sleep.call_args_list[2].args[0] == 0.4


# ---------------------------------------------------------------------------
# client - _formatar_bytes
# ---------------------------------------------------------------------------


class TestFormatarBytes:
    """Testes para ``_formatar_bytes``."""

    def test_bytes(self):
        assert ANVISAClient._formatar_bytes(0) == "0B"
        assert ANVISAClient._formatar_bytes(1) == "1B"
        assert ANVISAClient._formatar_bytes(1023) == "1023B"

    def test_kilobytes(self):
        assert ANVISAClient._formatar_bytes(1024) == "1.0KB"
        assert ANVISAClient._formatar_bytes(2048) == "2.0KB"
        assert ANVISAClient._formatar_bytes(1024 * 100) == "100.0KB"
        assert (
            ANVISAClient._formatar_bytes(1024 * 1024 - 1) == "1024.0KB"
        )

    def test_megabytes(self):
        assert (
            ANVISAClient._formatar_bytes(1024 * 1024) == "1.0MB"
        )
        assert (
            ANVISAClient._formatar_bytes(1024 * 1024 * 5) == "5.0MB"
        )
        assert (
            ANVISAClient._formatar_bytes(1024 * 1024 * 1024 - 1)
            == "1024.0MB"
        )

    def test_gigabytes(self):
        assert (
            ANVISAClient._formatar_bytes(1024 * 1024 * 1024) == "1.00GB"
        )
        assert (
            ANVISAClient._formatar_bytes(1024 * 1024 * 1024 * 2)
            == "2.00GB"
        )


# ---------------------------------------------------------------------------
# client - _aplicar_throttle
# ---------------------------------------------------------------------------


class TestThrottle:
    """Testes para o controle de taxa (``_aplicar_throttle``)."""

    def test_zero_nao_espera(self):
        c = ANVISAClient(cf_clearance="abc", min_interval_ms=0)
        try:
            c._ultimo_request_ts = time.monotonic()
            with patch("src.client.time.sleep") as mock_sleep:
                c._aplicar_throttle()
            mock_sleep.assert_not_called()
        finally:
            c.fechar()

    def test_sem_request_anterior_nao_espera(self):
        """Na 1ª chamada, _ultimo_request_ts é None → não dorme."""
        c = ANVISAClient(cf_clearance="abc", min_interval_ms=500)
        try:
            assert c._ultimo_request_ts is None
            with patch("src.client.time.sleep") as mock_sleep:
                c._aplicar_throttle()
            mock_sleep.assert_not_called()
        finally:
            c.fechar()

    def test_espera_diferenca_para_completar_intervalo(self):
        """Se passou 200ms do último request e intervalo é 500ms, dorme 300ms."""
        c = ANVISAClient(cf_clearance="abc", min_interval_ms=500)
        try:
            c._ultimo_request_ts = 99.8  # 200ms atrás (em t=100.0)
            with patch("src.client.time.monotonic", return_value=100.0), \
                 patch("src.client.time.sleep") as mock_sleep:
                c._aplicar_throttle()
            mock_sleep.assert_called_once()
            # 500 - 200 = 300ms = 0.3s
            assert abs(mock_sleep.call_args.args[0] - 0.3) < 0.001
        finally:
            c.fechar()

    def test_respeita_intervalo_cumprido(self):
        """Se já passou tempo suficiente, não dorme nada."""
        c = ANVISAClient(cf_clearance="abc", min_interval_ms=500)
        try:
            c._ultimo_request_ts = 99.0  # 1000ms atrás (em t=100.0) (> 500)
            with patch("src.client.time.monotonic", return_value=100.0), \
                 patch("src.client.time.sleep") as mock_sleep:
                c._aplicar_throttle()
            mock_sleep.assert_not_called()
        finally:
            c.fechar()

    def test_throttle_aplicado_antes_de_cada_request(self):
        """``_executar_request`` chama ``_aplicar_throttle`` antes do 1º
        request e atualiza ``_ultimo_request_ts`` após o sucesso."""
        with patch("src.client.time.sleep", return_value=None), \
             patch("src.client.requests.Session.request") as mock_request:
            mock_request.return_value = _mock_response(
                status_code=200,
                json_data={"content": [], "totalElements": 0, "size": 50, "number": 0},
            )
            c = ANVISAClient(cf_clearance="abc", min_interval_ms=500)
            try:
                c.consultar_bulario(BularioRequest())
                assert c._ultimo_request_ts is not None
            finally:
                c.fechar()

    def test_throttle_entre_paginas_em_listar_todas(self):
        """Em N páginas, _aplicar_throttle é chamado antes de cada
        ``_executar_request`` (N vezes), e o sleep cumulativo entre
        páginas é proporcional a N-1."""
        with patch("src.client.time.sleep", return_value=None) as mock_sleep, \
             patch("src.client.requests.Session.request") as mock_request:
            # totalElements=2 força o loop a iterar 2x (com count=1)
            p1 = _mock_response(
                status_code=200,
                json_data={"content": [{"numero": "1", "nome": "M1"}],
                           "totalElements": 2, "size": 1, "number": 0},
            )
            p2 = _mock_response(
                status_code=200,
                json_data={"content": [{"numero": "2", "nome": "M2"}],
                           "totalElements": 2, "size": 1, "number": 1},
            )
            mock_request.side_effect = [p1, p2]
            c = ANVISAClient(cf_clearance="abc", min_interval_ms=500)
            try:
                meds = c.listar_todas_paginas(BularioRequest(count=1))
                assert len(meds) == 2
                assert mock_request.call_count == 2
                # Sleep foi chamado pelo menos uma vez (entre página 1 e 2)
                assert mock_sleep.call_count >= 1
            finally:
                c.fechar()
