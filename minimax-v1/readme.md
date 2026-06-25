/# Consulta ANVISA Bulário

Cliente Python para consultar a API do Bulário da ANVISA e baixar bulas
(arquivos PDF) de medicamentos registrados.

> **Cookies e Cloudflare:** A API é protegida por **Cloudflare** e
> **Dynatrace**, mas na prática o request funciona **apenas com o
> cookie visitor `_cfuvid` e os tokens do Dynatrace** (`dtPC`, `dtSA`,
> `x-dtpc`). O cookie `cf_clearance` é **opcional** — pode ser útil em
> cenários de alto volume ou IP recém-bloqueado, mas não é necessário
> na grande maioria dos casos.

---

## Índice

- [Instalação](#instalação)
- [Cookies: o que vai no request](#cookies-o-que-vai-no-request)
- [Obtendo o `cf_clearance` (opcional)](#obtendo-o-cf_clearance-opcional)
- [Uso rápido](#uso-rápido)
- [Uso avançado](#uso-avançado)
- [API Reference](#api-reference)
- [Categorias Regulatórias](#categorias-regulatórias)
- [Tratamento de erros](#tratamento-de-erros)
- [Testes](#testes)
- [Estrutura do projeto](#estrutura-do-projeto)

---

## Instalação

```bash
git clone <repo>
cd python-consulta-anvisa-webscrap
pip install -r requirements.txt
```

---

## Cookies: o que vai no request

Em testes práticos, a chamada a `https://consultas.anvisa.gov.br/api/consulta/bulario`
responde `200` enviando apenas os seguintes cookies/header (capturados
diretamente do navegador após o desafio do Cloudflare resolver):

| Nome | Onde | Obrigatório? |
|------|------|--------------|
| `_cfuvid` | cookie | sim (cookie visitor do Cloudflare — é setado automaticamente após o desafio JS) |
| `dtCookiew5fdz9p6` | cookie | recomendado (Dynatrace) |
| `dtSaw5fdz9p6` | cookie | recomendado (Dynatrace) |
| `x-dtpc` | header | recomendado (Dynatrace) |
| `cf_clearance` | cookie | **opcional** |

O cliente já injeta `User-Agent`, `Referer`, `Authorization: Guest` e
os demais headers necessários (ver `src/config.py`). Você só precisa
se preocupar com os cookies acima **se** quiser maximizar a chance de
passar pelo Cloudflare sem desafio. Em execução simples (CLI), o
cliente faz o request "limpo" e a API responde.

---

## Obtendo o `cf_clearance` (opcional)

Se em algum momento a API começar a retornar `403` ou `401` em massa
(sinal de que o IP/dispositivo foi marcado), você pode extrair o
`cf_clearance` do navegador e passá-lo para o cliente:

1. Acesse [https://consultas.anvisa.gov.br/](https://consultas.anvisa.gov.br/)
2. Abra o DevTools (`F12`) → aba **Network**
3. Faça qualquer busca no site (aguarde o desafio do Cloudflare resolver)
4. Clique em uma requisição para `consultas.anvisa.gov.br/api/...`
5. Em **Request Headers**, copie o valor do cookie `cf_clearance`
6. (Opcional) Copie também os cookies `dtCookiew5fdz9p6`, `dtSaw5fdz9p6` etc.

Forneça o token ao cliente via `--cf-clearance`, `ANVISA_CF_CLEARANCE`
ou `--cookies "cf_clearance=...; dtCookiew5fdz9p6=...; ..."`.

> O cookie expira em algumas horas. Quando receber `401`, basta repetir
> o procedimento.

---

## Uso rápido

### Sem nenhum cookie (caso comum)

```bash
# Consultar primeira página e salvar JSON
python main.py --count 10

# Filtrar por princípio ativo
python main.py --search paracetamol --count 5

# Listar 3 páginas e baixar as bulas
python main.py --max-paginas 3 --download-bulas --out-dir ./bulas

# Coleta completa de 40 páginas + ~3000 PDFs (com throttle de 500ms e 5 retries)
python main.py
```

> Nestes comandos o cliente faz a requisição **sem** o cookie
> `cf_clearance` e com throttle de 500ms entre requests — configuração
> recomendada para evitar `HTTP 429` (rate limit da ANVISA) em coletas
> longas. É o cenário suportado e validado em testes.

### Com `cf_clearance` (opcional)

```bash
# Definir o cookie no ambiente
export ANVISA_CF_CLEARANCE="seu_token_aqui"

# Consultar primeira página e salvar JSON
python main.py --count 10
```

> **Windows (PowerShell):**
> ```powershell
> $env:ANVISA_CF_CLEARANCE = "seu_token_aqui"
> python main.py --count 10
> ```

### Via código Python — modo mínimo

```python
from src.client import ANVISAClient
from src.models import BularioRequest, CategoriaRegulatoria

# Sem nenhum cookie: a API responde normalmente.
with ANVISAClient() as client:
    request = BularioRequest(
        page=1,
        count=10,
        categorias_regulatorias=[CategoriaRegulatoria.MEDICAMENTOS],
    )
    resposta = client.consultar_bulario(request)
    print(f"Total: {resposta.total_registros}")

    for med in resposta.medicamentos:
        print(f"- {med.nome} ({med.empresa})")
        if med.tem_bula_paciente:
            print(f"  Bula paciente: {med.id_bula_paciente}")
```

### Via código Python — com `cf_clearance` (opcional)

```python
from src.client import ANVISAClient
from src.models import BularioRequest, CategoriaRegulatoria

with ANVISAClient(
    cf_clearance="seu_token_aqui",
    dt_cookies={
        "dtPCw5fdz9p6": "10$...",
        "dtSAw5fdz9p6": "-",
    },
) as client:
    request = BularioRequest(
        page=1,
        count=10,
        categorias_regulatorias=[CategoriaRegulatoria.MEDICAMENTOS],
    )
    resposta = client.consultar_bulario(request)
    print(f"Total: {resposta.total_registros}")
```

### Baixar bulas em PDF

```python
from pathlib import Path

with ANVISAClient() as client:  # cf_clearance é opcional
    resposta = client.consultar_bulario(BularioRequest(count=5))
    for med in resposta.medicamentos:
        if med.tem_bula_paciente or med.tem_bula_profissional:
            arquivos = client.download_bulas_medicamento(
                med, Path("./bulas")
            )
            for arq in arquivos:
                print(f"Salvo: {arq}")
            break
```

### Listar todos os medicamentos (paginado)

```python
with ANVISAClient() as client:  # cf_clearance é opcional
    todos = client.listar_todas_paginas(
        request=BularioRequest(count=100),
        max_paginas=10,  # limite de segurança
    )
    client.salvar_json(todos, "todos_medicamentos.json")
```

---

## Uso avançado

### Retry automático

```python
client = ANVISAClient(
    max_retries=3,        # tenta até 3 vezes em erros 429/5xx
    backoff_factor=0.5,   # backoff exponencial: 0.5s, 1s, 2s
)
```

### Controle de taxa (rate limit)

A API da ANVISA pode retornar `429 Too Many Requests` em coletas longas
sem pausas. O cliente tem um **throttle** que garante um intervalo
mínimo entre requests (aplicado a **bulario + downloads**):

```python
client = ANVISAClient(
    min_interval_ms=500,  # espera 500ms entre requests (≈2 req/s). 0 desabilita.
)
```

Via CLI:

```bash
# 100ms entre requests (≈10 req/s, mais agressivo)
python main.py --rate-limit-ms 100

# 0 = sem throttle (volta ao comportamento original)
python main.py --rate-limit-ms 0
```

### Combinando retry + rate limit

O retry com backoff cuida de `429`s **transitórios**; o throttle evita
tomar `429` em primeiro lugar. Os dois se complementam:

```bash
# Recomendado para a coleta completa de 40 páginas + ~3000 PDFs
python main.py --rate-limit-ms 500 --max-retries 5 --backoff-factor 0.5
```

### Resumindo downloads após queda/crash (sem re-consultar a API)

A cada execução o script salva o JSON completo em
`data/bulario_TIMESTAMP.json`. Para **retomar apenas os downloads
que faltam** sem gastar ~30s re-consultando as 40 páginas do Bulário,
use `--use-json` apontando para o JSON salvo:

```bash
# 1) Coleta inicial (1x) — consulta a API e baixa PDFs (pode demorar)
python main.py --json data/bulario_20260605_151750.json

# 2) Após queda/crash: retoma usando o JSON salvo (não consulta a API)
python main.py --use-json data/bulario_20260605_151750.json

# 3) Conferir o que ainda falta baixar (não faz requests HTTP)
python main.py --use-json data/bulario_20260605_151750.json --show-missing
```

`--use-json` é mutuamente exclusiva com `--page`, `--count`,
`--max-paginas`, `--search` e `--order` (faz sentido: se você já tem o
JSON, não há o que paginar/filtrar na API). O comportamento de
`--skip-existing` (default) é preservado: PDFs já presentes em
`--out-dir` são pulados.

Para forçar o re-download de todos os PDFs:

```bash
python main.py --use-json data/bulario_20260605_151750.json --no-skip-existing
```

### Definir/limpar `cf_clearance` em tempo de execução

```python
client = ANVISAClient()
# ... instala um token ...
client.setar_cf_clearance("token_novo")

# ... ou remove o cookie (volta ao modo "sem cf_clearance") ...
client.setar_cf_clearance(None)
```

### Injeção de sessão customizada (para testes)

```python
import requests
sess = requests.Session()
sess.proxies = {"https": "http://proxy:8080"}
client = ANVISAClient(session=sess)
```

---

## API Reference

### `ANVISAClient(cf_clearance=None, dt_cookies=None, user_agent=None, timeout=30, max_retries=0, backoff_factor=0.5, min_interval_ms=500, session=None)`

| Parâmetro | Tipo | Padrão | Descrição |
|-----------|------|--------|-----------|
| `cf_clearance` | `Optional[str]` | `None` | Cookie `cf_clearance` do Cloudflare (opcional). `None` ou vazio → nenhum cookie é definido. |
| `dt_cookies` | `dict[str,str]` | `None` | Cookies adicionais do Dynatrace (`dtPC`, `dtSA`, etc.). |
| `user_agent` | `str` | `None` | User-Agent customizado. |
| `timeout` | `int` | `30` | Timeout em segundos. |
| `max_retries` | `int` | `0` | Retries em erros recuperáveis (429, 500, 502, 503, 504). |
| `backoff_factor` | `float` | `0.5` | Fator de backoff exponencial entre retries. |
| `min_interval_ms` | `int` | `500` | Intervalo mínimo entre requests HTTP (ms). `0` desabilita. |
| `session` | `requests.Session` | `None` | Sessão customizada. |

### Métodos

| Método | Descrição |
|--------|-----------|
| `consultar_bulario(request)` | Lista medicamentos (uma página). |
| `download_bula(id_bula)` | Baixa uma bula em bytes. |
| `download_bulas_medicamento(med, dir)` | Baixa todas as bulas de um medicamento. |
| `listar_todas_paginas(request, max_paginas)` | Lista todas as páginas. |
| `salvar_json(meds, caminho)` | Salva lista em JSON. |
| `carregar_json(caminho)` | Carrega JSON salvo por `salvar_json` (staticmethod). |
| `setar_cf_clearance(token)` | Define (`str`) ou remove (`None`/vazio) o cookie `cf_clearance`. |
| `fechar()` / `close()` | Fecha a sessão HTTP. |
| `cf_clearance` (property) | Retorna o cookie atual ou `None`. |

### Endpoints

| Endpoint | Método | Descrição |
|----------|--------|-----------|
| `/api/consulta/bulario` | `GET` | Lista medicamentos do bulário. |
| `/api/consulta/medicamentos/arquivo/bula/parecer/{id}/` | `GET` | Baixa PDF da bula. |

### Parâmetros da query (bulario)

| Parâmetro | Tipo | Descrição |
|-----------|------|-----------|
| `column` | `string` | Coluna para ordenação. |
| `count` | `int` | Itens por página (1-100, default 50). |
| `page` | `int` | Número da página (>= 1). |
| `order` | `string` | `asc` ou `desc`. |
| `filter[categoriasRegulatorias]` | `string` | IDs separados por vírgula. |
| `filter[search]` | `string` | Texto de busca (opcional). |

---

## Categorias Regulatórias

| Nome | ID |
|------|-----|
| Cosméticos | 1 |
| Devices | 2 |
| Genéricos | 3 |
| Homeopáticos | 4 |
| Medicamentos | 5 |
| Não Medicamentos | 6 |
| Produtos Naturais | 7 |
| Radiação | 8 |
| Produtos Combinados | 10 |
| Biológicos | 11 |
| Insumos | 12 |

---

## Tratamento de erros

```python
from src.exceptions import (
    ANVISAError,
    CloudflareBlockedError,
    CookieExpiredError,
    APIResponseError,
    InvalidJSONError,
    ConnectionError,
)

try:
    resposta = client.consultar_bulario(request)
except CloudflareBlockedError:
    # HTTP 403 — Cloudflare bloqueou (IP/datacenter na blocklist).
    # Tente fornecer um cf_clearance válido.
    ...
except CookieExpiredError:
    # HTTP 401 — caso raro: a API exigiu cf_clearance e ele expirou.
    client.setar_cf_clearance(novo_cookie)
except InvalidJSONError:
    # Resposta não é JSON válido.
    ...
except APIResponseError as e:
    # Outros erros HTTP (4xx, 5xx).
    print(e.status_code, e.response_body)
except ConnectionError:
    # Erro de rede (timeout, DNS, etc.).
    ...
```

> **Retry automático de 429 / 5xx:** o cliente já retenta
> automaticamente em `429`, `500`, `502`, `503` e `504` com backoff
> exponencial, **antes** de levantar `APIResponseError` ou
> `ANVISAConnectionError`. Basta passar `max_retries > 0` no construtor
> (ou usar o CLI `python main.py` que já vem com 5 retries por padrão).

---

## Testes

A suíte usa `pytest` + `pytest-cov` e **não faz chamadas reais** à API
— todos os requests HTTP são mockados.

```bash
# Rodar testes
python -m pytest tests/ -v

# Com cobertura
python -m pytest tests/ --cov=src --cov-report=term-missing
```

Resultado atual: **206 testes, 100% de cobertura**.

```
src/__init__.py         0      0   100%
src/client.py         210      0   100%
src/config.py          19      0   100%
src/exceptions.py      25      0   100%
src/models.py         122      0   100%
TOTAL                 376      0   100%
```

---

## Estrutura do projeto

```
python-consulta-anvisa-webscrap/
├── src/
│   ├── __init__.py
│   ├── config.py            # URLs, headers, constantes
│   ├── exceptions.py        # Exceções customizadas
│   ├── models.py            # Dataclasses (Medicamento, BularioRequest, etc.)
│   └── client.py            # ANVISAClient
├── tests/
│   ├── __init__.py
│   ├── test_client.py       # testes do client e dos models
│   └── test_main.py         # testes do CLI / main.py
├── data/                    # saída padrão dos JSONs
├── bula_pdfs/               # saída padrão dos PDFs (ao usar --download-bulas)
├── requirements.txt
├── main.py                  # exemplo de uso (CLI)
├── plan.md
└── readme.md
```

---

## Licença

MIT.
