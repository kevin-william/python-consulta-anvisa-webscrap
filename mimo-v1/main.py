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
