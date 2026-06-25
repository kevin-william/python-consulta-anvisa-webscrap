# Consulta ANVISA - Web Scraping

Cliente Python para consultar o bulário da ANVISA via API REST.

## Instalação

```bash
pip install -r requirements.txt
```

## Uso

1. Abra o navegador e acesse https://consultas.anvisa.gov.br/
2. Abra o DevTools (F12) → aba Network
3. Faça uma busca no site e copie o cookie `cf_clearance` de um request para a API
4. Cole o cookie no `main.py` e execute:

```bash
python main.py
```

## Estrutura

```
src/
├── config.py        # URLs, headers, constantes
├── exceptions.py    # Exceções customizadas
├── models.py        # Dataclasses (BularioRequest, Medicamento, etc.)
└── client.py        # ANVISAClient - cliente principal
```

## Exemplo

```python
from src.client import ANVISAClient
from src.models import BularioRequest

with ANVISAClient(cf_clearance="SEU_COOKIE_AQUI") as client:
    request = BularioRequest(page=1, count=50)
    resposta = client.consultar_bulario(request)

    for med in resposta.medicamentos:
        print(med.nome)

    client.salvar_json(resposta.medicamentos, "output.json")
```

## Notas

- O cookie `cf_clearance` expira em ~30 minutos
- Novos cookies devem ser obtidos manualmente pelo navegador
