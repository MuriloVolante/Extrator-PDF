# Extrator de Papeletas

Aplicação desktop (Windows) que localiza as páginas de um funcionário dentro de um acervo de PDFs digitalizados, permite revisar as páginas encontradas e salva um PDF único.

O ganho principal vem do índice local: depois que um arquivo é lido uma vez, o texto das páginas fica guardado. Buscas seguintes na mesma pasta, do mesmo ou de outro funcionário, não abrem nem baixam o PDF, mesmo que ele tenha sido devolvido à nuvem pelo OneDrive.

## Instalação e execução (sem terminal)

1. Baixe o repositório (botão "Code" > "Download ZIP" no GitHub, ou pela IDE) e extraia numa pasta local.
2. Abra a pasta na IDE (VS Code, PyCharm etc.).
3. Abra o arquivo `iniciar.py` e use "Run Python File" (ou o botão de executar).

Na primeira execução, o `iniciar.py` instala sozinho o que faltar (`pymupdf`, `rapidfuzz`, `PySide6`, `psutil` e os pacotes `winrt-*` do OCR do Windows) com `pip --user`. Isso exige acesso ao pypi.org. O PySide6 tem cerca de 200 MB. Se os pacotes do OCR não instalarem, o programa abre normalmente, sem OCR.

Para abrir sem a IDE, use o `iniciar.pyw`. A tela de Perfil mostra o texto pronto para criar um atalho que pode ser fixado na barra de tarefas.

Requisitos: Python 3.12 ou superior.

## Uso

| Tela | O que faz |
|---|---|
| Perfil | Nome, matrícula, modo de busca (exata 95% ou aproximada com limiar), duplex, filtro por nome de arquivo, número de arquivos em paralelo, pasta de saída, prioridade baixa, uso do índice, devolução à nuvem. Botão para limpar do índice arquivos que não existem mais |
| Busca | Escolha da pasta. Ao trocar de pasta, pergunta se você quer ajustar o filtro. Prévia por metadados: quantidade, tamanho, quantos na nuvem, quantos já no índice, quantos fora do filtro e da faixa |
| Progresso | Barra por bytes, estimativa de tempo, contadores, arquivo atual com origem (índice, disco local, nuvem), log por arquivo, cancelar |
| Editor | Miniaturas com motivo do acerto, visualizador com zoom, remover, reordenar (arrastar ou Ctrl+setas), desfazer e refazer, salvar |

### Pausa ao encontrar

Com a opção "Pausar a busca ao encontrar um grupo de páginas" ligada (padrão), quando um grupo de páginas seguidas termina, a busca pausa e o editor abre em modo de conferência. Opções: parar a busca e editar o que foi achado, continuar buscando (pergunta de novo no próximo grupo) ou continuar sem perguntar.

Se a busca parar no meio de um arquivo, as páginas já lidas ficam guardadas no índice. Na próxima busca nesse arquivo, essas páginas não passam de novo pelo OCR; só as restantes são lidas. O arquivo ainda precisa ser aberto (e baixado, se estiver na nuvem) para ler o resto.

O log mostra, por arquivo, o tempo de download e o tempo de leitura (com OCR), para saber onde o tempo está sendo gasto.

Atalhos do editor: Delete remove, Ctrl+Z desfaz, Ctrl+Y refaz, Ctrl+roda do mouse dá zoom, PageUp/PageDown e setas esquerda/direita no visualizador trocam de página.

Se já existir um arquivo com o nome escolhido, o programa avisa e não salva.

### Regras de busca

| Item | Regra |
|---|---|
| Matrícula | Casa só com fronteira de dígito: 1234 não casa em 12345. Tolera OCR que troca 0 por "o" e 1 por "i" ou "l" |
| Nome | Comparado linha a linha. Exige ao menos 2 palavras do nome na mesma linha (preposições não contam). Escore exibido na miniatura |
| Nome ou matrícula | A página entra se qualquer um casar |
| Duplex | Todas as páginas são pesquisadas. Cada página encontrada traz junto a página seguinte (verso), exceto quando ela própria já é o verso de outra página encontrada |
| Filtro | Aplicado só ao nome do arquivo. Arquivos fora do filtro não são abertos |
| Faixa | Se o nome do arquivo tiver algo como `10000-19999` e a matrícula estiver fora, o arquivo é descartado e registrado no log. Pode ser desligado na tela de busca |

## OCR

Alguns PDFs do acervo são só imagem (digitalizados sem OCR). Nesses, o texto selecionável que aparece no Chrome ou no Edge é OCR feito pelo visualizador na hora, não está no arquivo. O botão "Diagnosticar uma página..." mostra se uma página tem texto gravado.

Com a opção "Usar OCR do Windows" ligada (padrão), páginas sem texto passam pelo OCR que já vem no Windows 10/11 (`Windows.Media.Ocr`), em português, a 200 dpi. Não precisa de administrador nem de internet.

- O OCR roda só na primeira leitura de cada arquivo. O texto vai para o índice e as buscas seguintes não refazem OCR.
- Arquivos indexados antes sem OCR são reprocessados uma vez quando o OCR está ligado.
- Se o idioma português do OCR não estiver instalado: Configurações > Hora e idioma > Idioma e região > Português (Brasil) > Opções de idioma > Reconhecimento óptico de caracteres.
- Se o OCR falhar, o arquivo aparece com erro na tela de progresso e não entra no índice.

## Onde ficam os dados

| O quê | Local |
|---|---|
| Perfil | `perfil.json` na pasta do projeto (fora do Git) |
| Índice | `%LOCALAPPDATA%\ExtratorPapeletas\indice.db` |
| Log | `%LOCALAPPDATA%\ExtratorPapeletas\extrator.log` |

O índice é cache. Pode ser apagado a qualquer momento; será recriado nas próximas buscas. Um arquivo é considerado inalterado quando caminho, tamanho e data de modificação conferem.

## Crescimento do índice

Medido com PDFs sintéticos de texto denso (cerca de 2.600 caracteres por página): 4,85 KB por página no banco, somando texto e índice FTS5.

| Acervo indexado | Tamanho aproximado do banco |
|---|---|
| 1.000 páginas | 5 MB |
| 100.000 páginas | 500 MB |
| 500.000 páginas | 2,4 GB |

Papeletas reais costumam ter menos texto por página, então o valor real tende a ser menor. Confira o tamanho atual na tela de Perfil.

## Desempenho

Medido neste ambiente de desenvolvimento (Linux, disco local, 5 PDFs sintéticos de 1.000 páginas cada, busca aproximada por nome e matrícula):

| Situação | Tempo |
|---|---|
| Primeira busca (lê e indexa 5.000 páginas) | 6,6 s |
| Segunda busca, pasta já indexada | 0,6 s |

Esses números não incluem download do OneDrive. No seu computador, a primeira busca numa pasta na nuvem é dominada pelo download; a segunda não baixa nada. Os números reais precisam ser medidos aí.

## OneDrive

- O estado de cada arquivo (local ou na nuvem) é lido dos atributos do Windows (`FILE_ATTRIBUTE_OFFLINE`, `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS`), sem abrir o arquivo. Fora do Windows ou sem esses atributos, o estado aparece como desconhecido.
- Arquivos na nuvem são lidos em blocos antes de serem abertos, para os downloads rodarem em paralelo e o cancelamento funcionar durante o download.
- Devolver à nuvem (experimental, desligado por padrão): depois de salvar o PDF, os arquivos que estavam só na nuvem antes da busca e que agora estão locais recebem o atributo "desafixado" (equivalente a `attrib +U -P`), feito direto pela API do Windows, sem abrir prompt de comando. Arquivos marcados como "Sempre manter neste dispositivo" são ignorados. Cada ação vai para o log.
  - Risco: o atributo só pede ao OneDrive para liberar a cópia local; a cópia na nuvem permanece. O programa nunca altera o conteúdo dos PDFs, então não há alteração local pendente de sincronização. Não encontrei cenário de perda de dados, mas não testei no seu OneDrive.

## Busca pelo SharePoint (Fase G)

Não implementada. Resultado da investigação:

| Ponto | Situação |
|---|---|
| Endpoint | `POST /search/query` do Microsoft Graph, ou `GET /drives/{id}/root/search(q='...')` |
| Escopo delegado | `Files.Read.All` (ou `Sites.Read.All`). Pela documentação, não exige consentimento de administrador |
| Bloqueio prático | Exige um aplicativo registrado no Entra ID da empresa (client id). Usuário comum só registra se a empresa permitir, e o consentimento do usuário também pode estar desligado pela empresa |
| Device code | A Microsoft recomenda bloquear esse fluxo e muitas empresas bloqueiam por Acesso Condicional. Mesmo que funcione hoje, pode parar sem aviso |

Num computador restrito, é provável que pelo menos um desses pontos impeça o uso. Alternativa sem permissão nenhuma: pesquisar a matrícula no SharePoint pela web e colar o nome do arquivo encontrado no filtro da tela de busca.

## Estrutura

```
extrator/
  core/        núcleo sem interface: modelos, perfil, filtros, busca, índice, documento, OneDrive, progresso
  ui/          interface PySide6: janela, telas, miniaturas, visualizador, renderização
  main.py
iniciar.py     iniciador para rodar pela IDE
tests/         testes com PDFs sintéticos
```

## Testes

```bash
python -m pytest
```
