<div align="center">

# Extrator de Papeletas

**Milhares de PDFs, um funcionário, um arquivo só.**

Aplicação desktop para Windows que varre pastas de papeletas digitalizadas,
encontra as páginas de um funcionário pelo nome ou pela matrícula, deixa você
revisar o resultado e salva tudo num único PDF.

![Python](https://img.shields.io/badge/Python_3.12+-3776AB?logo=python&logoColor=fff)
![PySide6](https://img.shields.io/badge/PySide6-41CD52?logo=qt&logoColor=fff)
![PyMuPDF](https://img.shields.io/badge/PyMuPDF-00A98F?logo=adobeacrobatreader&logoColor=fff)
![RapidFuzz](https://img.shields.io/badge/RapidFuzz-FF6F00)
![SQLite](https://img.shields.io/badge/SQLite_FTS5-003B57?logo=sqlite&logoColor=fff)
![Windows OCR](https://img.shields.io/badge/Windows_OCR-0078D4?logo=windows&logoColor=fff)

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

O acervo de papeletas fica no OneDrive, organizado por cidade e por mês, em
PDFs grandes com centenas de páginas de vários funcionários misturados. Achar
as páginas de **uma** pessoa significa baixar e abrir arquivo por arquivo.

O extrator faz isso sozinho: você informa o funcionário, escolhe a pasta, e ele
descarta os arquivos que não interessam, lê o resto em paralelo (com OCR quando
o PDF é só imagem), mostra as páginas encontradas num editor para revisão e
grava um único PDF.

Cada arquivo lido tem o texto guardado num índice local. A próxima busca na
mesma pasta, do mesmo ou de outro funcionário, responde em segundos, sem baixar
nada, mesmo que o arquivo tenha voltado para a nuvem.

```
Busca ──> Progresso ──> Editor ──> PDF salvo
  │           │            │
  │           │            └─ remover, reordenar, desfazer, zoom
  │           └─ pausa no primeiro grupo encontrado para conferir
  └─ prévia: 12 arquivos, 3,4 GB | na nuvem: 10 | já no índice: 5
```

---

## Destaques

### 🗂️ Índice local

O texto de cada página lida (inclusive o que veio do OCR) vai para um banco
SQLite com FTS5. Um arquivo é considerado inalterado quando caminho, tamanho e
data de modificação conferem; nesse caso ele não é aberto nem baixado.

| Situação | Tempo medido (5.000 páginas sintéticas, disco local) |
|---|---|
| Primeira busca, lendo e indexando | 6,6 s |
| Segunda busca, pasta já indexada | 0,6 s |

O botão **Carregar índices** lê todos os PDFs de uma pasta (e subpastas) e só
grava o índice, sem buscar ninguém. Arquivos já indexados são pulados e, se for
cancelado, continua de onde parou. Renomear, mover ou alterar um arquivo faz ele
ser lido de novo.

Os números reais dependem do download do OneDrive e do OCR. O log mostra, por
arquivo, quanto foi de download e quanto foi de leitura.

### 🔎 OCR do Windows

Parte do acervo foi digitalizada sem OCR: a página é só imagem. O texto
selecionável que aparece no Chrome ou no Edge é OCR feito pelo visualizador na
hora, não está no arquivo. Nessas páginas o programa usa o OCR que já vem no
Windows 10/11 (`Windows.Media.Ocr`), em português, a 200 dpi. Não precisa de
administrador nem de internet. O OCR roda só na primeira leitura de cada
arquivo.

### ✋ Pausa para conferir

Quando um grupo de páginas seguidas termina, a busca pausa e o editor abre em
modo de conferência:

| Botão | Efeito |
|---|---|
| É o suficiente, parar a busca | Interrompe e abre o editor com o que foi achado |
| Continuar buscando | Retoma e pergunta de novo no próximo grupo |
| Continuar sem perguntar de novo | Retoma até o fim |

Se a busca parar no meio de um arquivo, as páginas já lidas ficam no índice e
não passam de novo pelo OCR.

### ✂️ Editor antes de salvar

Miniaturas com o motivo do acerto (matrícula exata, nome com escore, ou
incluída por duplex), visualizador com zoom, remover, reordenar arrastando ou
com Ctrl+setas, desfazer e refazer. O nome do arquivo vem com o último usado e o
destino com a última pasta usada.

### 📊 Progresso por bytes

A barra avança pelo tamanho dos arquivos, sem abrir nenhum PDF só para contar.
A estimativa de tempo usa duas taxas separadas, uma para arquivos locais e
outra para arquivos na nuvem, e se corrige conforme os arquivos terminam.
Arquivos resolvidos pelo índice saem da conta na hora.

### 🩺 Diagnóstico

O botão "Diagnosticar página" mostra o que o programa lê de uma página:
estrutura do PDF, texto extraído (ou do OCR), onde aparecem os dígitos da
matrícula e os trechos com maior escore de nome. Serve para entender por que
uma página casou ou não.

---

## Como funciona

**Stack:** Python 3.12+ · PySide6 para a interface · PyMuPDF para ler,
renderizar e remontar os PDFs · RapidFuzz para a comparação de nomes · SQLite
FTS5 para o índice · OCR do Windows via pacotes `winrt` · psutil para a
prioridade do processo.

### Da pasta ao PDF final

```mermaid
flowchart TD
    IN["Perfil + pasta"] --> MAP["lista PDFs<br/>(só metadados)"]
    MAP --> F1{"nome do arquivo<br/>contém o filtro?"}
    F1 -- não --> X[descartado]
    F1 -- sim --> F2{"matrícula dentro<br/>da faixa do nome?"}
    F2 -- não --> X
    F2 -- sim --> IDX{"no índice com mesmo<br/>tamanho e data?"}
    IDX -- sim --> Q["consulta o texto<br/>no banco"]
    IDX -- não --> P["pool de threads<br/>baixa, lê, OCR"]
    P --> GRV["grava texto<br/>no índice"]
    Q --> ED["Editor"]
    GRV --> ED
    P -. grupo encontrado .-> PAUSA["pausa para conferir"]
    PAUSA -. continuar .-> P
    PAUSA -. suficiente .-> ED
    ED --> OUT["PDF salvo"]
```

### Uma página, do texto ao acerto

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker
    participant D as PDF (PyMuPDF)
    participant O as OCR do Windows
    participant R as Resultado

    W->>D: get_text()
    alt página sem texto
        W->>D: renderiza a 200 dpi
        W->>O: reconhecer imagem
        O-->>W: linhas de texto
    end
    W->>W: remove acentos, minúsculas
    alt matrícula com fronteira de dígito
        W->>R: acerto "matrícula exata"
    else nome em até 6 linhas seguidas, escore ≥ limiar
        W->>R: acerto "nome com escore X"
    end
    opt duplex ligado e houve acerto
        W->>R: página seguinte como verso (não avaliada)
    end
```

### Objetos

```mermaid
classDiagram
    class Funcionario {
        str nome
        str matricula
        matricula_limpa
        nome_normalizado
    }
    class ConfigBusca {
        Path pasta
        bool exata
        int limiar_aproximada
        bool duplex
        str filtro_nome
        bool filtro_faixa
        int max_workers
        bool usar_ocr
    }
    class PaginaEncontrada {
        Path arquivo
        int pagina
        Motivo motivo
        float escore
        str linha
    }
    class ResultadoArquivo {
        Path arquivo
        list paginas
        Origem origem
        str erro
        bool cancelado
        int paginas_ocr
    }
    ConfigBusca --> Funcionario
    ResultadoArquivo --> PaginaEncontrada
```

---

## Regras e limites

| Regra | Onde |
|---|---|
| Nome **ou** matrícula é obrigatório | `Perfil.validar` |
| Matrícula casa só com fronteira de dígito: 1234 não casa em 12345. Aceita zeros à esquerda e OCR que troca 0 por "o" e 1 por "i" ou "l" | `busca.Alvo` |
| Nome: exige ao menos 2 palavras do nome (preposições não contam) em até 6 linhas seguidas. Exata = escore 95, aproximada = limiar do perfil | `busca.escore_nome` |
| A página entra se o nome **ou** a matrícula casar | `busca.casar_pagina` |
| Duplex: cada página encontrada traz a seguinte como verso, sem avaliá-la; a busca continua depois dela | `busca._Acumulador` |
| Filtro aplicado só ao **nome** do arquivo; arquivos fora do filtro não são abertos | `filtros.varrer` |
| Faixa de matrícula no nome (ex.: `90027-90588`) descarta o arquivo se a matrícula estiver fora; pode ser desligada | `filtros.varrer` |
| Arquivo com o mesmo nome no destino: avisa e não salva | `TelaEditor.salvar` |
| Erro num arquivo não interrompe a busca; aparece no log | `busca.analisar_pdf` |
| PDFs, perfil, índice e logs ficam fora do Git | `.gitignore` |

| Dado | Local |
|---|---|
| Perfil | `perfil.json` na pasta do projeto |
| Índice | `%LOCALAPPDATA%\ExtratorPapeletas\indice.db` |
| Log | `%LOCALAPPDATA%\ExtratorPapeletas\extrator.log` |

O índice ocupa cerca de 5 KB por página de texto denso (500 MB para 100 mil
páginas). Papeletas reais tendem a ocupar menos. O tamanho atual aparece em
Configurações > Índice, junto com o botão que remove entradas de arquivos que
não existem mais.

> [!IMPORTANT]
> O índice guarda só texto. Para mostrar e salvar as páginas, o editor abre o
> PDF de origem; se ele estiver só na nuvem, é baixado nessa hora.

> [!NOTE]
> Num arquivo que está na nuvem, o OneDrive baixa o arquivo inteiro antes da
> primeira página ser lida. A pausa economiza OCR, não download.

> [!NOTE]
> "Devolver à nuvem" (experimental, desligado por padrão) marca como
> desafixados, depois de salvar ou de carregar índices, só os arquivos que
> estavam na nuvem antes. Equivale a `attrib +U -P`, feito pela API do Windows. Arquivos marcados
> como "Sempre manter neste dispositivo" são ignorados.

> [!NOTE]
> A busca pelo índice do SharePoint (Microsoft Graph) não foi implementada:
> exige um aplicativo registrado no Entra ID da empresa, e o login por device
> code costuma ser bloqueado em computadores corporativos. Alternativa: pesquisar
> a matrícula no SharePoint pela web e colar o nome do arquivo no filtro.

---

## Rodando

### 1. Primeira execução

Abra a pasta do projeto na IDE e execute o `iniciar.py` ("Run Python File").
Ele instala o que faltar com `pip --user` (exige acesso ao pypi.org):
`pymupdf`, `rapidfuzz`, `PySide6`, `psutil` e os pacotes `winrt-*` do OCR. Se o
OCR não instalar, o programa abre sem OCR.

Se o diagnóstico disser que falta o idioma do OCR, instale em:
Configurações > Hora e idioma > Idioma e região > Português (Brasil) > Opções de idioma > Reconhecimento óptico de caracteres.

### 2. Uso diário, sem a IDE

| Arquivo | Uso |
|---|---|
| `iniciar.py` | Abre com terminal; mostra instalação e erros. Fechar a IDE fecha o programa |
| `iniciar.pyw` | Abre sem terminal e sem depender da IDE |

Configurações > Atalho mostra o texto pronto para criar um atalho do `iniciar.pyw`:
Área de trabalho > botão direito > Novo > Atalho > colar > Concluir. Depois,
botão direito no atalho > Mostrar mais opções > Fixar na barra de tarefas.

### 3. Telas

| Tela | O que informar ou fazer |
|---|---|
| **Busca** (principal) | Nome, matrícula, exata ou aproximada, duplex, pasta e filtro. A lista mostra os PDFs; os cinza estão fora do filtro ou da faixa (passe o mouse para ver o motivo). Duplo clique usa o nome como filtro. Passe o mouse no "Buscar" se ele estiver desabilitado |
| **Configurações** (janela separada, em abas) | Limiar, arquivos em paralelo (1 ou 2 atrapalha menos a rede), índice, OCR, pausa, pasta de saída, devolver à nuvem, atalho |
| **Carregar índices** (botão no topo) | Escolher a pasta e confirmar |
| **Progresso** | Acompanhar ou cancelar. O log mostra a origem de cada arquivo: índice, disco local ou nuvem |
| **Editor** | Revisar, ajustar o nome e salvar |

Atalhos do editor: Delete remove, Ctrl+Z desfaz, Ctrl+Y refaz, Ctrl+setas
movem, Ctrl+roda do mouse dá zoom, PageUp/PageDown trocam de página.

### 4. Testes

```bash
python -m pytest
```

---

## Estrutura do projeto

```
iniciar.py               # iniciador: instala dependências e abre o programa
iniciar.pyw              # mesmo iniciador, sem terminal
extrator/
  main.py                # ponto de entrada
  core/                  # núcleo, sem interface
    models.py            # Funcionario, ConfigBusca, PaginaEncontrada, ResultadoArquivo
    perfil.py            # perfil.json com valores padrão e validação
    filtros.py           # varredura por metadados, filtro por nome e por faixa
    busca.py             # leitura, OCR, casamento de nome e matrícula, duplex, pausa, diagnóstico
    indice.py            # SQLite FTS5, migração, índice parcial, limpeza de órfãos
    ocr.py               # OCR do Windows (Windows.Media.Ocr)
    documento.py         # gravação do PDF final página a página
    onedrive.py          # estado local ou nuvem, devolução à nuvem
    progresso.py         # estimativa por bytes com taxas separadas
    texto.py             # normalização de texto
  ui/                    # interface PySide6
    app.py, janela.py    # aplicação, janela e navegação entre telas
    tela_config.py, tela_busca.py, tela_progresso.py, tela_editor.py
    render.py            # renderização em segundo plano com cache
    widgets/             # miniaturas e visualizador
tests/                   # testes com PDFs sintéticos
```
