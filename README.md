# Python Consulta ANVISA — Web Scraper de Bulas Oficiais

Projeto em Python para consulta e download automatizado de bulas oficiais (paciente e profissional, em PDF) diretamente do bulário eletrônico da ANVISA, contendo duas implementações paralelas (`mimo-v1` e `minimax-v1`) com clientes HTTP estruturados, tratamento de exceções e testes automatizados.

## Fluxo de Funcionamento

1. **Configuração e cliente HTTP (`src/config.py`, `src/client.py`)**: define endpoints do bulário da ANVISA, headers, timeouts e política de retentativas com tratamento de erros específicos (`src/exceptions.py`).
2. **Consulta e modelagem (`src/models.py`)**: pesquisa medicamentos, valida respostas e mapeia os metadados das bulas de paciente e profissional.
3. **Download e armazenamento (`main.py`)**: baixa os arquivos PDF correspondentes (salvos localmente em `bula_pdfs/` e metadados em `data/`).
4. **Validação (`tests/`)**: suíte de testes unitários com `pytest` cobrindo o cliente HTTP e cenários de erro.

## Tecnologias Empregadas

- **Linguagem**: Python 3.10+
- **HTTP & Parsing**: `requests` / bibliotecas listadas em `requirements.txt` de cada módulo (`mimo-v1/` e `minimax-v1/`)
- **Testes**: `pytest`

## Instalação, Configuração e Execução

### 1. Escolher a versão desejada (`mimo-v1` ou `minimax-v1`)

```powershell
cd minimax-v1
```

### 2. Criar ambiente virtual e instalar dependências

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Configurar parâmetros

Revise `src/config.py` para ajustar diretórios de saída, limites de requisições e intervalos de espera.

### 4. Executar o scraper

```powershell
python main.py
```

### 5. Executar os testes

```powershell
pytest
```
