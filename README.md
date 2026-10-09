<div align="center">

# Extrator de Papeletas

**Milhares de PDFs, um funcionário, um arquivo só.**

Ferramenta de linha de comando que varre uma árvore de pastas com papeletas
digitalizadas, encontra as páginas de um funcionário pela matrícula e devolve
tudo num único PDF.

![Python](https://img.shields.io/badge/Python_3.10+-3776AB?logo=python&logoColor=fff)
![PyMuPDF](https://img.shields.io/badge/PyMuPDF-00A98F?logo=adobeacrobatreader&logoColor=fff)
![RapidFuzz](https://img.shields.io/badge/RapidFuzz-FF6F00)
![psutil](https://img.shields.io/badge/psutil-4B8BBE)
![CLI](https://img.shields.io/badge/CLI-000?logo=windowsterminal&logoColor=fff)

</div>

---

## Sumário

- [O que é](#o-que-é)
- [Destaques](#destaques)
- [Como funciona](#como-funciona)
- [Regras e limites](#regras-e-limites)
- [Rodando](#rodando)
- [Estrutura do projeto](#estrutura-do-projeto)

---

## O que é

O arquivo de papeletas é um amontoado de PDFs grandes, organizados por
cidade e por mês, cada um com centenas de páginas de vários funcionários
misturados. Achar as páginas de **uma** pessoa significa abrir arquivo por
arquivo.

O extrator faz isso sozinho: você informa o caminho, o nome e a matrícula; ele
descarta os arquivos que nem poderiam conter aquela matrícula, lê o resto em
paralelo, acompanha o progresso por página (não por arquivo) e grava um único
PDF com todas as páginas encontradas.

```
============================================================
      🗂️  EXTRATOR DE PAPELETAS V9 (MODULAR)
============================================================

📂 Caminho das Papeletas: D:\Papeletas
👤 Nome do Funcionário: Fulano de Tal
🔢 Matrícula: 12345

🎯 Busca: 1-Exata 2-Aproximada [1]: 1
💡 Filtrar por Filial/Empresa (Enter para tudo): Londrina

📂 Mapeando arquivos e aplicando filtros...
⚖️  Calculando peso das páginas para progresso real...

🔍 Filtro aplicado: 38 arquivos (4.712 páginas totais).
🚀 Iniciando busca em RAM (Segundo plano)...

[ 12,40%] ✅ Londrina_01.2025_10000-19999.pdf...
[ 25,07%] ❌ Londrina_02.2025_10000-19999.pdf...
...
💾 Gerando arquivo unificado final...
```

---

## Destaques

### 🎯 Filtro antes da leitura

Antes de abrir qualquer PDF, dois cortes reduzem o trabalho:

| Filtro | Como funciona |
|---|---|
| **Filial / empresa** | Texto opcional confrontado com o caminho inteiro do arquivo, sem acento e sem caixa |
| **Faixa de matrícula** | O nome do arquivo tendo algo como `10000-19999`, o arquivo só entra se a matrícula cair dentro da faixa |

Em um arquivo organizado por faixa, isso costuma eliminar a maior parte dos
PDFs sem custo nenhum de leitura.

### ⚖️ Progresso por página, não por arquivo

Uma passada inicial abre só o cabeçalho de cada PDF candidato para somar as
páginas. O percentual que aparece durante a busca é a fração de **páginas**
já lidas — então ele anda parelho com o tempo real, em vez de pular de 10% em
10% quando um arquivo de 800 páginas termina.

### 🧠 Montagem em RAM

Nenhum arquivo intermediário é escrito em disco. Cada worker monta na memória
um PDF só com as páginas que casaram, e no final todos são concatenados num
único arquivo. O disco é tocado uma vez, na gravação final.

### 🐢 Roda em segundo plano

O processo baixa a própria prioridade de CPU ao iniciar
(`BELOW_NORMAL_PRIORITY_CLASS` no Windows, `nice 10` no resto), para você
continuar usando a máquina enquanto ele varre o arquivo.

### 🔍 Busca exata ou aproximada

- **Exata:** a matrícula tem que aparecer no texto da página.
- **Aproximada:** `rapidfuzz.fuzz.partial_ratio` com corte em 75 — pega páginas
  em que o OCR trocou um dígito.

---

## Como funciona

**Stack:** Python 3.10+ · PyMuPDF (`fitz`) para ler e remontar os PDFs ·
RapidFuzz para a busca aproximada · psutil para a prioridade do processo ·
`ThreadPoolExecutor` da própria biblioteca padrão. Sem dependência de OCR: o
texto já tem que estar embutido no PDF.

### Do caminho ao PDF final

```mermaid
flowchart TD
    IN["Caminho + nome + matrícula"] --> MAP["rglob *.pdf"]
    MAP --> F1{"bate o filtro<br/>de filial?"}
    F1 -- não --> X[descartado]
    F1 -- sim --> F2{"matrícula dentro<br/>da faixa do nome?"}
    F2 -- não --> X
    F2 -- sim --> C["candidatos"]
    C --> W["calcular_peso_total()<br/>soma de páginas"]
    W --> P["ThreadPoolExecutor<br/>4 workers"]
    P --> A["analisar_pdf()<br/>página a página"]
    A --> M["PDF parcial na RAM"]
    M --> S["salvar_unificado()"]
    S --> OUT["RESULTADOS/NOME/PAPELETAS_matricula.pdf"]
```

### Uma página, do texto ao recorte

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker
    participant D as PDF (fitz)
    participant R as ResultadoBusca

    W->>D: abre o arquivo
    D-->>W: nº de páginas
    loop cada página
        W->>D: get_text("text")
        W->>W: upper() + remover acentos
        alt busca exata
            W->>W: matrícula ∈ texto?
        else busca aproximada
            W->>W: partial_ratio ≥ 75
        end
        opt casou
            W->>R: guarda o índice da página
        end
    end
    opt alguma página casou
        W->>W: monta o PDF parcial em memória
    end
    W-->>R: ok = True
```

### Objetos

```mermaid
classDiagram
    class Funcionario {
        str nome
        str matricula
        str matricula_limpa
        nome_normalizado
        id_display
    }
    class ConfigBusca {
        Path base_dir
        Path pasta_saida
        float precisao
        str termo_filtro
        int max_workers
    }
    class ResultadoBusca {
        Path pdf_path
        bool ok
        list paginas
        int total_paginas_arquivo
        documento_virtual
    }
    ConfigBusca --> Funcionario
```

---

## Regras e limites

| Regra | Onde |
|---|---|
| Nome **ou** matrícula é obrigatório | `Funcionario.__post_init__` levanta `ValueError` |
| A busca usa **só a matrícula** | `processor.analisar_pdf` compara `matricula_limpa`; o nome serve apenas para nomear a pasta de saída |
| A pasta de saída não pode existir | `main.executar` aborta antes de processar, para não misturar extrações |
| 4 arquivos em paralelo | `ConfigBusca.max_workers` |
| Papeletas e pastas de resultado ficam fora do Git | `.gitignore` ignora `*.pdf` e pastas de nome maiúsculo na raiz |

> [!IMPORTANT]
> O PDF precisa ter **camada de texto**. Digitalização sem OCR não é
> reconhecida e o arquivo sai como não encontrado.

> [!NOTE]
> Os arquivos chegam ao PDF final na ordem em que os workers terminam
> (`as_completed`), não em ordem cronológica. Para um resultado ordenado,
> ordene `resultados_ok` por `pdf_path` antes de chamar `salvar_unificado`.

---

## Rodando

### 1. Dependências

```bash
pip install pymupdf rapidfuzz psutil
```

### 2. Execução

```bash
python main.py
```

Responda aos cinco prompts:

| Prompt | O que informar |
|---|---|
| **Caminho das Papeletas** | Pasta raiz; a varredura é recursiva |
| **Nome do Funcionário** | Vira o nome da pasta de saída |
| **Matrícula** | É o que de fato é procurado nas páginas |
| **Busca** | `1` exata (padrão) · `2` aproximada |
| **Filtrar por Filial/Empresa** | Opcional; Enter varre tudo |

O resultado sai em `RESULTADOS/<NOME>/PAPELETAS_<matrícula>.pdf`, ao lado do
código.

---

## Estrutura do projeto

```
main.py          # CLI: prompts, filtros, pool de threads e relatório final
models.py        # Funcionario, ConfigBusca, ResultadoBusca (dataclasses)
processor.py     # analisar_pdf() e salvar_unificado(): leitura e remontagem
counter.py       # peso em páginas e percentual de progresso
utils.py         # acentos, nome de arquivo seguro, prioridade do processo
```
