"""Testes para funções auxiliares do main.py."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

import main as main_module
from main import (
    DownloadLogger,
    deduplicar_por_numero,
    formatar_duracao,
    parse_cookie_string,
)


# ---------------------------------------------------------------------------
# parse_cookie_string
# ---------------------------------------------------------------------------


class TestParseCookieString:
    """Testes para ``parse_cookie_string``."""

    def test_vazio(self):
        assert parse_cookie_string("") == {}

    def test_um_cookie(self):
        assert parse_cookie_string("a=1") == {"a": "1"}

    def test_multiplos_cookies(self):
        s = "cf_clearance=abc; dtPC=xyz; rxVisitor=123"
        assert parse_cookie_string(s) == {
            "cf_clearance": "abc",
            "dtPC": "xyz",
            "rxVisitor": "123",
        }

    def test_espacos_extras(self):
        assert parse_cookie_string("  a = 1 ;  b=2  ") == {"a": "1", "b": "2"}

    def test_valor_com_igual(self):
        # "==" deve preservar o valor inteiro após o primeiro =
        assert parse_cookie_string("a=1=2") == {"a": "1=2"}

    def test_valor_com_ponto_e_virgula_em_percent_encoding(self):
        # Strings com %7C, %2F etc devem ser preservadas
        s = "dtSA=true%7CKD%7C-1"
        assert parse_cookie_string(s) == {"dtSA": "true%7CKD%7C-1"}

    def test_entradas_invalidas_ignoradas(self):
        s = "a=1; ; ;b; c=2"
        assert parse_cookie_string(s) == {"a": "1", "c": "2"}

    def test_valor_vazio_ignorado(self):
        assert parse_cookie_string("a=") == {}


# ---------------------------------------------------------------------------
# deduplicar_por_numero
# ---------------------------------------------------------------------------


def _med(numero=None, nome=None) -> main_module.Medicamento:
    """Helper para construir Medicamento minimal."""
    from src.models import Medicamento

    return Medicamento(numero=numero, nome=nome)


class TestDeduplicarPorNumero:
    """Testes para ``deduplicar_por_numero``."""

    def test_lista_vazia(self):
        unicos, dups = deduplicar_por_numero([])
        assert unicos == []
        assert dups == 0

    def test_sem_duplicatas(self):
        meds = [_med("1", "A"), _med("2", "B"), _med("3", "C")]
        unicos, dups = deduplicar_por_numero(meds)
        assert len(unicos) == 3
        assert dups == 0

    def test_com_duplicatas(self):
        meds = [
            _med("1", "A"),
            _med("1", "A_dup"),
            _med("2", "B"),
            _med("2", "B_dup"),
            _med("1", "A_dup2"),
        ]
        unicos, dups = deduplicar_por_numero(meds)
        assert len(unicos) == 2
        assert dups == 3
        # primeira ocorrência preservada
        assert unicos[0].nome == "A"
        assert unicos[1].nome == "B"

    def test_sem_numero_sempre_preservado(self):
        meds = [
            _med(None, "A"),
            _med(None, "B"),
            _med(None, "A_dup"),
        ]
        unicos, dups = deduplicar_por_numero(meds)
        # sem numero não deduplica
        assert len(unicos) == 3
        assert dups == 0

    def test_mix_com_e_sem_numero(self):
        meds = [
            _med("1", "A"),
            _med("1", "A_dup"),
            _med(None, "X"),
            _med(None, "Y"),
        ]
        unicos, dups = deduplicar_por_numero(meds)
        assert len(unicos) == 3
        assert dups == 1

    def test_numero_com_espacos(self):
        meds = [
            _med("  1  ", "A"),
            _med("1", "A_dup"),
        ]
        unicos, dups = deduplicar_por_numero(meds)
        # strip é aplicado antes de comparar
        assert len(unicos) == 1
        assert dups == 1

    def test_iterator(self):
        # aceita qualquer Iterable, não só lista
        def gen():
            yield _med("1", "A")
            yield _med("1", "B")
            yield _med("2", "C")

        unicos, dups = deduplicar_por_numero(gen())
        assert len(unicos) == 2
        assert dups == 1


# ---------------------------------------------------------------------------
# formatar_duracao
# ---------------------------------------------------------------------------


class TestFormatarDuracao:
    """Testes para ``formatar_duracao``."""

    def test_zero(self):
        assert formatar_duracao(0) == "00:00:00"

    def test_segundos(self):
        assert formatar_duracao(45) == "00:00:45"

    def test_minutos(self):
        assert formatar_duracao(125) == "00:02:05"

    def test_horas(self):
        assert formatar_duracao(3725) == "01:02:05"

    def test_fracionario_truncado(self):
        assert formatar_duracao(90.9) == "00:01:30"


# ---------------------------------------------------------------------------
# DownloadLogger
# ---------------------------------------------------------------------------


class TestDownloadLogger:
    """Testes para ``DownloadLogger``."""

    def test_sem_caminho_nao_escreve_arquivo(self, tmp_path):
        logger = DownloadLogger(None)
        try:
            assert logger.caminho is None
            logger.registrar_requisicao(200, 1000)
            logger.registrar_requisicao(200, 2000)
            assert logger.contador_requisicoes == 2
            assert logger.contador_bytes == 3000
        finally:
            logger.close()

    def test_escreve_jsonl_por_resultado(self, tmp_path):
        path = tmp_path / "out.jsonl"
        logger = DownloadLogger(path)
        try:
            med = _med("1", "DIPIRONA")
            logger.registrar_resultado(
                medicamento=med,
                tipo="paciente",
                id_bula="BP",
                status="salvo",
                bytes_=1234,
                path=tmp_path / "fake.pdf",
                latencia_ms=300.0,
            )
            logger.registrar_resultado(
                medicamento=med,
                tipo="profissional",
                id_bula=None,
                status="falha",
                bytes_=0,
                path=None,
                erro="timeout",
            )
        finally:
            logger.close()

        linhas = path.read_text(encoding="utf-8").strip().split("\n")
        assert len(linhas) == 2
        rec1 = json.loads(linhas[0])
        rec2 = json.loads(linhas[1])
        assert rec1["tipo"] == "paciente"
        assert rec1["status"] == "salvo"
        assert rec1["bytes"] == 1234
        assert rec1["latency_ms"] == 300.0
        assert rec1["numero"] == "1"
        assert rec1["nome"] == "DIPIRONA"
        assert rec2["status"] == "falha"
        assert rec2["erro"] == "timeout"
        assert rec2["id_bula"] is None

    def test_contadores_salvos_pulados_falhas(self, tmp_path):
        logger = DownloadLogger(None)
        try:
            med = _med("1", "X")
            logger.registrar_resultado(
                medicamento=med, tipo="paciente", id_bula="P",
                status="salvo", bytes_=100, path=None,
            )
            logger.registrar_resultado(
                medicamento=med, tipo="paciente", id_bula="P",
                status="existe", bytes_=100, path=None,
            )
            logger.registrar_resultado(
                medicamento=med, tipo="paciente", id_bula="P",
                status="falha", bytes_=0, path=None, erro="x",
            )
            logger.registrar_resultado(
                medicamento=med, tipo="paciente", id_bula="P",
                status="salvo", bytes_=50, path=None,
            )
            assert logger.salvos == 2
            assert logger.pulados == 1
            assert logger.falhas == 1
        finally:
            logger.close()

    def test_registrar_requisicao_soma_bytes_apenas_em_2xx(self, tmp_path):
        logger = DownloadLogger(None)
        try:
            logger.registrar_requisicao(200, 1000)
            logger.registrar_requisicao(201, 500)
            logger.registrar_requisicao(403, 999)  # bloqueado, não soma
            logger.registrar_requisicao(500, 999)  # erro, não soma
            assert logger.contador_requisicoes == 4
            assert logger.contador_bytes == 1500
        finally:
            logger.close()

    def test_cria_diretorio_pai(self, tmp_path):
        path = tmp_path / "subdir" / "deep" / "out.jsonl"
        logger = DownloadLogger(path)
        try:
            med = _med("1", "X")
            logger.registrar_resultado(
                medicamento=med, tipo="paciente", id_bula="P",
                status="salvo", bytes_=10, path=None,
            )
        finally:
            logger.close()
        assert path.exists()

    def test_close_e_idempotente(self, tmp_path):
        path = tmp_path / "out.jsonl"
        logger = DownloadLogger(path)
        logger.close()
        # segunda chamada não levanta
        logger.close()


# ---------------------------------------------------------------------------
# main() - argumentos
# ---------------------------------------------------------------------------


class TestMainArgs:
    """Testes de parsing de argumentos do main.py."""

    def test_no_jsonl_log_path(self, monkeypatch):
        """--no-jsonl-log desabilita o JSONL."""
        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--cf-clearance", "x", "--no-jsonl-log"],
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(0)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            rc = main_module.main()
        # sucesso
        assert rc == 0
        # nenhuma chamada com o caminho jsonl
        # (verificação indireta: o programa terminou sem erro)

    def test_no_download_bulas_encerra_antes(self, monkeypatch, caplog):
        """Com --no-download-bulas, listar_todas_paginas NÃO é chamado
        (na verdade é, mas download não roda). Apenas verifica que termina."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--cf-clearance",
                "x",
                "--max-paginas",
                "1",
                "--no-download-bulas",
            ],
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            rc = main_module.main()
        assert rc == 0

    def test_sem_cookie_roda_normalmente(self, monkeypatch, capsys):
        """Sem nenhum cookie (e sem env vars), main() deve rodar sem erro.
        cf_clearance é opcional; ANVISAClient é instanciado com cf_clearance=None."""
        monkeypatch.setattr("sys.argv", ["main.py", "--max-paginas", "1"])
        # garante que não há env vars
        for k in ("ANVISA_CF_CLEARANCE", "ANVISA_COOKIES"):
            monkeypatch.delenv(k, raising=False)
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            rc = main_module.main()
        assert rc == 0
        # ANVISAClient foi chamado com cf_clearance=None
        call_kwargs = MockClient.call_args.kwargs
        assert call_kwargs["cf_clearance"] is None
        assert call_kwargs["dt_cookies"] == {}

    def test_cookies_string_extrai_cf_clearance(self, monkeypatch, capsys):
        """--cookies com string completa popula cf_clearance e dt_cookies."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--cookies",
                "cf_clearance=ABC; dtPC=XYZ",
                "--max-paginas",
                "1",
            ],
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            main_module.main()
        # Confere que o ANVISAClient foi instanciado com cf_clearance="ABC"
        call_kwargs = MockClient.call_args.kwargs
        assert call_kwargs["cf_clearance"] == "ABC"
        assert call_kwargs["dt_cookies"] == {"dtPC": "XYZ"}

    def test_cookies_sem_cf_clearance_roda_normalmente(
        self, monkeypatch, capsys
    ):
        """--cookies sem cf_clearance também é aceito: cf_clearance fica None."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--cookies",
                "dtPC=XYZ; dtSA=ABC",
                "--max-paginas",
                "1",
            ],
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            rc = main_module.main()
        assert rc == 0
        call_kwargs = MockClient.call_args.kwargs
        assert call_kwargs["cf_clearance"] is None
        assert call_kwargs["dt_cookies"] == {"dtPC": "XYZ", "dtSA": "ABC"}

    def test_rate_limit_ms_passado_para_cliente(self, monkeypatch):
        """--rate-limit-ms chega como min_interval_ms no ANVISAClient."""
        from src import config as src_config

        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--rate-limit-ms", "100", "--max-paginas", "1"],
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            main_module.main()
        call_kwargs = MockClient.call_args.kwargs
        assert call_kwargs["min_interval_ms"] == 100
        assert call_kwargs["min_interval_ms"] != src_config.DEFAULT_MIN_REQUEST_INTERVAL_MS

    def test_rate_limit_ms_default_quando_nao_informado(self, monkeypatch):
        """Sem --rate-limit-ms, vale o default do config (500ms)."""
        from src import config as src_config

        monkeypatch.setattr(
            "sys.argv", ["main.py", "--max-paginas", "1"]
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            main_module.main()
        call_kwargs = MockClient.call_args.kwargs
        assert call_kwargs["min_interval_ms"] == src_config.DEFAULT_MIN_REQUEST_INTERVAL_MS

    def test_max_retries_passado_para_cliente(self, monkeypatch):
        """--max-retries chega como max_retries no ANVISAClient."""
        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--max-retries", "10", "--max-paginas", "1"],
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            main_module.main()
        assert MockClient.call_args.kwargs["max_retries"] == 10

    def test_max_retries_default_quando_nao_informado(self, monkeypatch):
        """Sem --max-retries, vale o default do config (5)."""
        from src import config as src_config

        monkeypatch.setattr(
            "sys.argv", ["main.py", "--max-paginas", "1"]
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            main_module.main()
        assert (
            MockClient.call_args.kwargs["max_retries"]
            == src_config.MAX_RETRIES
        )

    def test_backoff_factor_passado_para_cliente(self, monkeypatch):
        """--backoff-factor chega como backoff_factor no ANVISAClient."""
        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--backoff-factor", "1.5", "--max-paginas", "1"],
        )
        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = _pagina_vazia(1)
            instance.listar_todas_paginas.return_value = []
            instance.salvar_json.return_value = Path("data/x.json")
            main_module.main()
        assert MockClient.call_args.kwargs["backoff_factor"] == 1.5


# ---------------------------------------------------------------------------
# listar_medicamentos_faltantes
# ---------------------------------------------------------------------------


class TestListarMedicamentosFaltantes:
    """Testes para ``listar_medicamentos_faltantes``."""

    def test_lista_vazia(self, tmp_path):
        from main import listar_medicamentos_faltantes

        assert listar_medicamentos_faltantes([], tmp_path) == []

    def _med_com_bulas(self, numero: str, id_p: str = "P", id_pr: str = "PR"):
        from src.models import Medicamento

        return Medicamento(
            numero=numero,
            nome=f"Med {numero}",
            id_bula_paciente=id_p,
            id_bula_profissional=id_pr,
        )

    def test_um_pdf_faltando(self, tmp_path):
        from main import listar_medicamentos_faltantes

        med = self._med_com_bulas("1")
        # Cria só o PDF do paciente; profissional está faltando
        (tmp_path / med.nome_arquivo_bula("paciente")).write_bytes(b"%PDF-1.4")

        faltantes = listar_medicamentos_faltantes([med], tmp_path)
        assert len(faltantes) == 1
        assert faltantes[0][0] is med
        assert faltantes[0][1] == ["profissional"]

    def test_ambos_pdfs_faltando(self, tmp_path):
        from main import listar_medicamentos_faltantes

        med = self._med_com_bulas("1")
        faltantes = listar_medicamentos_faltantes([med], tmp_path)
        assert len(faltantes) == 1
        assert sorted(faltantes[0][1]) == ["paciente", "profissional"]

    def test_ambos_pdfs_presentes_nao_aparece(self, tmp_path):
        from main import listar_medicamentos_faltantes

        med = self._med_com_bulas("1")
        (tmp_path / med.nome_arquivo_bula("paciente")).write_bytes(b"%PDF-1.4")
        (tmp_path / med.nome_arquivo_bula("profissional")).write_bytes(b"%PDF-1.4")

        assert listar_medicamentos_faltantes([med], tmp_path) == []

    def test_pdf_vazio_zero_bytes_conta_como_faltando(self, tmp_path):
        from main import listar_medicamentos_faltantes

        med = self._med_com_bulas("1")
        # paciente: existe mas está vazio (0 bytes) → conta como faltando
        (tmp_path / med.nome_arquivo_bula("paciente")).write_bytes(b"")
        # profissional: existe com conteúdo
        (tmp_path / med.nome_arquivo_bula("profissional")).write_bytes(b"%PDF")

        faltantes = listar_medicamentos_faltantes([med], tmp_path)
        assert len(faltantes) == 1
        assert faltantes[0][1] == ["paciente"]

    def test_multiplos_medicamentos_mix(self, tmp_path):
        from main import listar_medicamentos_faltantes

        med1 = self._med_com_bulas("1")
        med2 = self._med_com_bulas("2")
        med3 = self._med_com_bulas("3")
        # med1: completo; med2: só paciente; med3: nada
        (tmp_path / med1.nome_arquivo_bula("paciente")).write_bytes(b"%PDF")
        (tmp_path / med1.nome_arquivo_bula("profissional")).write_bytes(b"%PDF")
        (tmp_path / med2.nome_arquivo_bula("paciente")).write_bytes(b"%PDF")

        faltantes = listar_medicamentos_faltantes(
            [med1, med2, med3], tmp_path,
        )
        assert len(faltantes) == 2
        nums = [(m.numero, tuple(t)) for m, t in faltantes]
        assert ("2", ("profissional",)) in nums
        assert ("3", ("paciente", "profissional")) in nums

    def test_medicamento_sem_bulas_nao_aparece(self, tmp_path):
        from src.models import Medicamento
        from main import listar_medicamentos_faltantes

        med = Medicamento(numero="1", nome="X")
        assert listar_medicamentos_faltantes([med], tmp_path) == []


# ---------------------------------------------------------------------------
# main() - --use-json e --show-missing
# ---------------------------------------------------------------------------


class TestUseJson:
    """Testes para ``--use-json PATH`` (carrega de arquivo em vez de consultar a API)."""

    def test_use_json_pula_consulta_api(self, monkeypatch, tmp_path):
        """Com --use-json, listar_todas_paginas e consultar_bulario NÃO são chamados."""
        from src.models import Medicamento

        # Prepara JSON com 2 medicamentos
        meds_orig = [
            Medicamento(
                numero="146820105",
                nome="esilato de nintedanibe",
                id_bula_paciente="BULA_PAC_A",
                id_bula_profissional="BULA_PRO_A",
            ),
            Medicamento(
                numero="155820002",
                nome="dipirona",
                id_bula_paciente="BULA_PAC_B",
                id_bula_profissional="BULA_PRO_B",
            ),
        ]
        json_path = tmp_path / "bulario.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump([m.to_dict() for m in meds_orig], f, ensure_ascii=False)

        out_dir = tmp_path / "bulas"
        out_dir.mkdir()

        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--use-json",
                str(json_path),
                "--out-dir",
                str(out_dir),
                "--no-jsonl-log",
            ],
        )

        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.download_bula.return_value = b"%PDF-1.4 conteudo"
            instance.salvar_json.return_value = Path(tmp_path / "out.json")
            # carregar_json é staticmethod → fica na classe mockada
            MockClient.carregar_json.return_value = meds_orig
            rc = main_module.main()

        assert rc == 0
        # API NÃO foi consultada
        instance.listar_todas_paginas.assert_not_called()
        instance.consultar_bulario.assert_not_called()
        # carregar_json foi chamado com o path
        MockClient.carregar_json.assert_called_once()
        # Bulas foram baixadas (2 medicamentos × 2 tipos = 4 chamadas)
        assert instance.download_bula.call_count == 4

    def test_use_json_com_skip_existing_baixa_apenas_faltantes(
        self, monkeypatch, tmp_path
    ):
        """Com --use-json + --skip-existing (default), PDFs já presentes são pulados."""
        from src.models import Medicamento

        med1 = Medicamento(
            numero="146820105",
            nome="A",
            id_bula_paciente="BP1",
            id_bula_profissional="BPR1",
        )
        med2 = Medicamento(
            numero="155820002",
            nome="B",
            id_bula_paciente="BP2",
            id_bula_profissional="BPR2",
        )
        json_path = tmp_path / "bulario.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump([med1.to_dict(), med2.to_dict()], f, ensure_ascii=False)

        # Cria PDFs para med1 (ambos)
        out_dir = tmp_path / "bulas"
        out_dir.mkdir()
        (out_dir / med1.nome_arquivo_bula("paciente")).write_bytes(b"%PDF-pre")
        (out_dir / med1.nome_arquivo_bula("profissional")).write_bytes(b"%PDF-pre")

        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--use-json",
                str(json_path),
                "--out-dir",
                str(out_dir),
                "--no-jsonl-log",
            ],
        )

        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.download_bula.return_value = b"%PDF-novo"
            instance.salvar_json.return_value = Path(tmp_path / "out.json")
            MockClient.carregar_json.return_value = [med1, med2]
            rc = main_module.main()

        assert rc == 0
        # Apenas med2 (2 bulas) foram baixadas; med1 foi pulada
        assert instance.download_bula.call_count == 2
        chamadas_ids = {c.args[0] for c in instance.download_bula.call_args_list}
        assert chamadas_ids == {"BP2", "BPR2"}

    def test_use_json_com_page_conflita(self, monkeypatch, tmp_path):
        """--use-json com --page deve falhar com SystemExit (argparse.error)."""
        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--use-json", "x.json", "--page", "5"],
        )
        with pytest.raises(SystemExit):
            main_module.main()

    def test_use_json_com_max_paginas_conflita(self, monkeypatch):
        """--use-json com --max-paginas deve falhar."""
        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--use-json", "x.json", "--max-paginas", "3"],
        )
        with pytest.raises(SystemExit):
            main_module.main()

    def test_use_json_com_search_conflita(self, monkeypatch):
        """--use-json com --search deve falhar."""
        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--use-json", "x.json", "--search", "dipirona"],
        )
        with pytest.raises(SystemExit):
            main_module.main()

    def test_use_json_arquivo_inexistente_falha(self, monkeypatch, tmp_path):
        """--use-json apontando para arquivo inexistente deve falhar."""
        inexistente = tmp_path / "nao_existe.json"
        monkeypatch.setattr(
            "sys.argv",
            ["main.py", "--use-json", str(inexistente), "--no-jsonl-log"],
        )
        with pytest.raises(SystemExit):
            main_module.main()

    def test_use_json_com_defaults_nao_conflita(self, monkeypatch, tmp_path):
        """--use-json sozinho (com defaults) deve funcionar."""
        from src.models import Medicamento

        med = Medicamento(numero="1", nome="A")
        json_path = tmp_path / "b.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump([med.to_dict()], f, ensure_ascii=False)

        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--use-json",
                str(json_path),
                "--out-dir",
                str(tmp_path / "out"),
                "--no-download-bulas",
                "--no-jsonl-log",
            ],
        )

        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.salvar_json.return_value = Path(tmp_path / "out.json")
            rc = main_module.main()
        assert rc == 0


class TestShowMissing:
    """Testes para ``--show-missing`` (lista PDFs faltantes e sai)."""

    def test_lista_faltantes_e_sai(self, monkeypatch, tmp_path, capsys):
        from src.models import Medicamento

        med1 = Medicamento(
            numero="146820105",
            nome="A",
            id_bula_paciente="BP1",
            id_bula_profissional="BPR1",
        )
        med2 = Medicamento(
            numero="155820002",
            nome="B",
            id_bula_paciente="BP2",
            id_bula_profissional="BPR2",
        )
        json_path = tmp_path / "b.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump([med1.to_dict(), med2.to_dict()], f, ensure_ascii=False)

        out_dir = tmp_path / "bulas"
        out_dir.mkdir()
        # med1 completo; med2 ausente
        (out_dir / med1.nome_arquivo_bula("paciente")).write_bytes(b"%PDF")
        (out_dir / med1.nome_arquivo_bula("profissional")).write_bytes(b"%PDF")

        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--use-json",
                str(json_path),
                "--out-dir",
                str(out_dir),
                "--show-missing",
                "--no-jsonl-log",
            ],
        )

        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            MockClient.carregar_json.return_value = [med1, med2]
            rc = main_module.main()
        stdout = capsys.readouterr().out

        assert rc == 0
        # API NÃO foi consultada
        instance.consultar_bulario.assert_not_called()
        instance.listar_todas_paginas.assert_not_called()
        # Bulas NÃO foram baixadas
        instance.download_bula.assert_not_called()
        # Log menciona o medicamento faltante
        assert "155820002" in stdout
        assert "146820105" not in stdout  # completo não aparece

    def test_nenhum_faltante_mensagem_especifica(
        self, monkeypatch, tmp_path, capsys
    ):
        from src.models import Medicamento

        med = Medicamento(
            numero="1",
            nome="A",
            id_bula_paciente="BP",
            id_bula_profissional="BPR",
        )
        json_path = tmp_path / "b.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump([med.to_dict()], f, ensure_ascii=False)

        out_dir = tmp_path / "bulas"
        out_dir.mkdir()
        (out_dir / med.nome_arquivo_bula("paciente")).write_bytes(b"%PDF")
        (out_dir / med.nome_arquivo_bula("profissional")).write_bytes(b"%PDF")

        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--use-json",
                str(json_path),
                "--out-dir",
                str(out_dir),
                "--show-missing",
                "--no-jsonl-log",
            ],
        )

        with patch("main.ANVISAClient") as MockClient:
            MockClient.carregar_json.return_value = [med]
            main_module.main()
        stdout = capsys.readouterr().out
        assert "Nenhum PDF faltante" in stdout

    def test_show_missing_sem_use_json_tambem_funciona(
        self, monkeypatch, tmp_path, capsys
    ):
        """--show-missing funciona mesmo sem --use-json (usa coleta da API)."""
        from src.models import BularioResponse, Medicamento

        med = Medicamento(
            numero="9999999",
            nome="ZZZ_TESTS_SHOW_MISSING",
            id_bula_paciente="BP",
            id_bula_profissional="BPR",
        )
        resposta = BularioResponse(
            medicamentos=[med],
            total_registros=1,
            pagina_atual=1,
            total_paginas=1,
        )

        out_dir = tmp_path / "bulas"
        out_dir.mkdir()
        # Nenhum PDF criado

        monkeypatch.setattr(
            "sys.argv",
            [
                "main.py",
                "--out-dir",
                str(out_dir),
                "--show-missing",
                "--no-jsonl-log",
            ],
        )

        with patch("main.ANVISAClient") as MockClient:
            instance = MockClient.return_value.__enter__.return_value
            instance.consultar_bulario.return_value = resposta
            instance.listar_todas_paginas.return_value = [med]
            instance.salvar_json.return_value = Path(tmp_path / "out.json")
            rc = main_module.main()
        stdout = capsys.readouterr().out

        assert rc == 0
        # Coleta foi feita
        instance.consultar_bulario.assert_called()
        instance.listar_todas_paginas.assert_called()
        # Bulas NÃO foram baixadas
        instance.download_bula.assert_not_called()
        assert "9999999" in stdout
        assert "ZZZ_TESTS_SHOW_MISSING" in stdout


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _pagina_vazia(total: int):
    """Cria um BularioResponse vazio."""
    from src.models import BularioResponse

    return BularioResponse(
        medicamentos=[],
        total_registros=total,
        pagina_atual=1,
        total_paginas=1,
    )
