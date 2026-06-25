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
