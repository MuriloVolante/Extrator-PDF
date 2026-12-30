import os
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from rapidfuzz import fuzz, process

from extrator.core import ocr
from extrator.core.documento import TRAVA_PDF
import logging

from extrator.core.filtros import Candidato
from extrator.core.indice import Indice
from extrator.core.models import ConfigBusca, Motivo, Origem, PaginaEncontrada, ResultadoArquivo
from extrator.core.texto import normalizar

STOPWORDS = frozenset({"de", "da", "do", "das", "dos", "e"})
LIMIAR_TOKEN = 80
TAM_BLOCO = 8 * 1024 * 1024
_RE_PALAVRA = re.compile(r"[a-z]+")
_OCR_DIGITO = {"0": "[0o]", "1": "[1il]"}
log = logging.getLogger(__name__)
Avanco = Callable[[Path, float], None]
Grupo = Callable[[Path | None, list[PaginaEncontrada]], None]


class Cancelado(Exception):
    pass


def _significativos(texto: str) -> list[str]:
    return [t for t in _RE_PALAVRA.findall(texto) if len(t) > 1 and t not in STOPWORDS]


@dataclass(frozen=True)
class Alvo:
    regex_matricula: re.Pattern | None
    tokens_nome: tuple[str, ...]
    limiar: int
    duplex: bool
    ocr: bool = False

    @classmethod
    def de(cls, cfg: ConfigBusca) -> "Alvo":
        matr = cfg.funcionario.matricula_limpa
        corpo = "".join(_OCR_DIGITO.get(c, c) for c in matr.lstrip("0") or "0")
        regex = re.compile(rf"(?<![\doil])0*{corpo}(?![\doil])") if matr else None
        return cls(regex, tuple(_significativos(cfg.funcionario.nome_normalizado)), cfg.limiar, cfg.duplex, cfg.usar_ocr)


def escore_nome(tokens_nome: tuple[str, ...], linha: str) -> float:
    if not tokens_nome:
        return 0.0
    tokens_linha = _significativos(linha)
    if not tokens_linha:
        return 0.0
    presentes = sum(
        1 for t in tokens_nome if process.extractOne(t, tokens_linha, scorer=fuzz.ratio, score_cutoff=LIMIAR_TOKEN)
    )
    if presentes < min(2, len(tokens_nome)):
        return 0.0
    return fuzz.token_set_ratio(" ".join(tokens_nome), " ".join(tokens_linha)) * presentes / len(tokens_nome)


def _pagina_pode_ter_nome(texto: str, tokens_nome: tuple[str, ...]) -> bool:
    tokens = set(_significativos(texto))
    presentes = sum(
        1 for t in tokens_nome
        if t in tokens or process.extractOne(t, tokens, scorer=fuzz.ratio, score_cutoff=LIMIAR_TOKEN)
    )
    return presentes >= min(2, len(tokens_nome))


def trechos(texto: str, n_tokens: int):
    linhas = [x.strip() for x in texto.splitlines() if x.strip()]
    janela = min(max(n_tokens, 1) + 2, 6)
    for i in range(len(linhas)):
        for k in range(1, janela + 1):
            if i + k > len(linhas):
                break
            yield " ".join(linhas[i : i + k])


def casar_pagina(texto: str, alvo: Alvo) -> tuple[Motivo, float, str] | None:
    if alvo.regex_matricula:
        m = next((m for m in alvo.regex_matricula.finditer(texto) if any(c.isdigit() for c in m.group())), None)
        if m:
            ini = texto.rfind("\n", 0, m.start()) + 1
            fim = texto.find("\n", m.end())
            return Motivo.MATRICULA, 100.0, texto[ini : fim if fim >= 0 else None].strip()
    if not alvo.tokens_nome or not _pagina_pode_ter_nome(texto, alvo.tokens_nome):
        return None
    melhor, linha_melhor = 0.0, ""
    for linha in trechos(texto, len(alvo.tokens_nome)):
        e = escore_nome(alvo.tokens_nome, linha)
        if e > melhor:
            melhor, linha_melhor = e, linha
    if melhor >= alvo.limiar:
        return Motivo.NOME, round(melhor, 1), linha_melhor
    return None


class _Acumulador:
    def __init__(self, alvo: Alvo, arquivo: Path, total: int):
        self.alvo, self.arquivo, self.total = alvo, arquivo, total
        self.por_pagina: dict[int, PaginaEncontrada] = {}

    def adicionar(self, i: int, texto: str) -> bool:
        if i in self.por_pagina:
            return True
        acerto = casar_pagina(texto, self.alvo)
        if acerto:
            motivo, escore, linha = acerto
            self.por_pagina[i] = PaginaEncontrada(self.arquivo, i, motivo, escore, linha)
            if self.alvo.duplex and i + 1 < self.total and i + 1 not in self.por_pagina:
                self.por_pagina[i + 1] = PaginaEncontrada(self.arquivo, i + 1, Motivo.DUPLEX)
        return i in self.por_pagina

    def paginas(self) -> list[PaginaEncontrada]:
        return [self.por_pagina[k] for k in sorted(self.por_pagina)]


def analisar_textos(textos: list[str], alvo: Alvo, arquivo: Path) -> list[PaginaEncontrada]:
    acc = _Acumulador(alvo, arquivo, len(textos))
    for i, t in enumerate(textos):
        acc.adicionar(i, t)
    return acc.paginas()


def _checar(cancelar: threading.Event, pausa: threading.Event | None) -> float:
    inicio = time.monotonic()
    while pausa is not None and pausa.is_set() and not cancelar.is_set():
        cancelar.wait(0.1)
    if cancelar.is_set():
        raise Cancelado
    return time.monotonic() - inicio


def _hidratar(
    caminho: Path,
    cancelar: threading.Event,
    ao_ler: Callable[[int], None] | None,
    pausa: threading.Event | None = None,
) -> None:
    buf = bytearray(TAM_BLOCO)
    with open(caminho, "rb", buffering=0) as f:
        while n := f.readinto(buf):
            _checar(cancelar, pausa)
            if ao_ler:
                ao_ler(n)


def texto_da_pagina(doc: "pymupdf.Document", i: int, usar_ocr: bool) -> tuple[str, bool]:
    with TRAVA_PDF:
        pagina = doc[i]
        texto = pagina.get_text("text") or ""
        if texto.strip() or not usar_ocr:
            return texto, False
        lado = max(pagina.rect.width, pagina.rect.height) or 1
        zoom = min(ocr.DPI / 72, ocr.dimensao_maxima() / lado * 0.98)
        pix = pagina.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=True)
        dados, largura, altura = pix.samples, pix.width, pix.height
    return ocr.reconhecer(dados, largura, altura), True


def analisar_pdf(
    caminho: Path,
    alvo: Alvo,
    cancelar: threading.Event,
    pre_ler: bool = False,
    ao_avanco: Avanco | None = None,
    pausa: threading.Event | None = None,
    ao_grupo: Grupo | None = None,
    prefixo: list[str] | None = None,
) -> tuple[ResultadoArquivo, list[str] | None]:
    res = ResultadoArquivo(Path(caminho))
    peso_leitura = 0.0
    prefixo = prefixo or []
    textos: list[str] = []
    pausado = 0.0
    t0 = time.monotonic()
    try:
        if pre_ler:
            tamanho = max(os.path.getsize(caminho), 1)
            peso_leitura = 0.9
            lido = 0

            def ao_ler(n: int) -> None:
                nonlocal lido
                lido += n
                if ao_avanco:
                    ao_avanco(res.arquivo, peso_leitura * min(lido / tamanho, 1.0))

            _hidratar(caminho, cancelar, ao_ler, pausa)
            res.segundos_download = time.monotonic() - t0
        t1 = time.monotonic()
        with TRAVA_PDF:
            doc = pymupdf.open(caminho)
        try:
            total = res.total_paginas = len(doc)
            em_grupo = False
            acc = _Acumulador(alvo, res.arquivo, total)
            for i in range(total):
                pausado += _checar(cancelar, pausa)
                if i < len(prefixo):
                    texto = prefixo[i]
                else:
                    bruto, via_ocr = texto_da_pagina(doc, i, alvo.ocr)
                    res.paginas_ocr += via_ocr
                    texto = normalizar(bruto)
                textos.append(texto)
                incluida = acc.adicionar(i, texto)
                res.paginas = acc.paginas()
                if incluida:
                    em_grupo = True
                elif em_grupo:
                    em_grupo = False
                    if ao_grupo:
                        ao_grupo(res.arquivo, list(res.paginas))
                if ao_avanco:
                    ao_avanco(res.arquivo, peso_leitura + (1 - peso_leitura) * (i + 1) / total)
            if em_grupo and ao_grupo:
                ao_grupo(res.arquivo, list(res.paginas))
        finally:
            res.segundos_leitura = time.monotonic() - t1 - pausado
            with TRAVA_PDF:
                doc.close()
        return res, textos
    except Cancelado:
        res.cancelado = True
        return res, textos or None
    except Exception as e:
        res.erro = f"{type(e).__name__}: {e}"
    return res, None


def _origem(c: Candidato) -> Origem:
    return {True: Origem.NUVEM, False: Origem.LOCAL}.get(c.na_nuvem, Origem.DESCONHECIDA)


def _do_indice(c: Candidato, alvo: Alvo, indice: Indice) -> ResultadoArquivo | None:
    try:
        aid = indice.localizar(c.caminho, c.tamanho, c.mtime_ns, alvo.ocr)
        if aid is None:
            return None
        textos = indice.textos(aid)
    except Exception as e:
        log.warning("Falha ao consultar o índice para %s: %s", c.caminho.name, e)
        return None
    return ResultadoArquivo(c.caminho, analisar_textos(textos, alvo, c.caminho), len(textos), Origem.INDICE)


def _processar(
    c: Candidato,
    alvo: Alvo,
    cancelar: threading.Event,
    indice: Indice | None,
    ao_avanco: Avanco | None,
    pausa: threading.Event | None,
    ao_grupo: Grupo | None,
) -> ResultadoArquivo:
    try:
        _checar(cancelar, pausa)
    except Cancelado:
        return ResultadoArquivo(c.caminho, origem=_origem(c), cancelado=True)
    if ao_avanco:
        ao_avanco(c.caminho, 0.0)
    prefixo = []
    if indice is not None:
        try:
            prefixo = indice.prefixo(c.caminho, c.tamanho, c.mtime_ns, alvo.ocr)
        except Exception as e:
            log.warning("Falha ao consultar o índice parcial %s: %s", c.caminho.name, e)
    res, textos = analisar_pdf(
        c.caminho, alvo, cancelar, c.na_nuvem is not False, ao_avanco, pausa, ao_grupo, prefixo
    )
    res.origem = _origem(c)
    res.paginas_reaproveitadas = min(len(prefixo), len(textos or []))
    if indice is not None and textos and len(textos) > len(prefixo):
        try:
            sem_texto = 0 if alvo.ocr else sum(1 for t in textos if not t.strip())
            completo = not res.cancelado and len(textos) == res.total_paginas
            indice.gravar(c.caminho, c.tamanho, c.mtime_ns, textos, sem_texto, completo)
        except Exception as e:
            log.warning("Falha ao gravar no índice %s: %s", c.caminho.name, e)
    return res


def _executar(
    candidatos: list[Candidato],
    alvo: Alvo,
    max_workers: int,
    cancelar: threading.Event,
    ao_resultado: Callable[[ResultadoArquivo], None] | None,
    indice: Indice | None,
    ao_avanco: Avanco | None,
    pausa: threading.Event | None,
    ao_grupo: Grupo | None,
    so_indexar: bool,
) -> list[ResultadoArquivo]:
    resultados = []
    pendentes = []
    for c in candidatos:
        r = None
        if so_indexar:
            try:
                if indice.localizar(c.caminho, c.tamanho, c.mtime_ns, alvo.ocr) is not None:
                    r = ResultadoArquivo(c.caminho, origem=Origem.INDICE)
            except Exception as e:
                log.warning("Falha ao consultar o índice para %s: %s", c.caminho.name, e)
        elif indice is not None:
            r = _do_indice(c, alvo, indice)
        if r is None:
            pendentes.append(c)
            continue
        resultados.append(r)
        if ao_resultado:
            ao_resultado(r)
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        if ao_grupo and pendentes and any(r.paginas for r in resultados):
            ao_grupo(None, [])
        futuros = [
            ex.submit(_processar, c, alvo, cancelar, indice, ao_avanco, pausa, ao_grupo) for c in pendentes
        ]
        for f in as_completed(futuros):
            r = f.result()
            resultados.append(r)
            if ao_resultado:
                ao_resultado(r)
    resultados.sort(key=lambda r: str(r.arquivo).lower())
    return resultados


def executar_busca(
    candidatos: list[Candidato],
    cfg: ConfigBusca,
    cancelar: threading.Event,
    ao_resultado: Callable[[ResultadoArquivo], None] | None = None,
    indice: Indice | None = None,
    ao_avanco: Avanco | None = None,
    pausa: threading.Event | None = None,
    ao_grupo: Grupo | None = None,
) -> list[ResultadoArquivo]:
    return _executar(
        candidatos, Alvo.de(cfg), cfg.max_workers, cancelar, ao_resultado, indice, ao_avanco, pausa, ao_grupo, False
    )


def indexar(
    candidatos: list[Candidato],
    usar_ocr: bool,
    max_workers: int,
    cancelar: threading.Event,
    indice: Indice,
    ao_resultado: Callable[[ResultadoArquivo], None] | None = None,
    ao_avanco: Avanco | None = None,
    pausa: threading.Event | None = None,
) -> list[ResultadoArquivo]:
    alvo = Alvo(None, (), 100, False, usar_ocr)
    return _executar(candidatos, alvo, max_workers, cancelar, ao_resultado, indice, ao_avanco, pausa, None, True)


def _estrutura(doc: "pymupdf.Document", pg: "pymupdf.Page") -> dict:
    conteudo = b""
    try:
        conteudo = pg.read_contents() or b""
        for x in pg.get_xobjects():
            conteudo += doc.xref_stream(x[0]) or b""
    except Exception:
        pass
    amostra = []
    for i in range(min(len(doc), 10)):
        amostra.append(len((doc[i].get_text("text") or "").strip()))
    meta = doc.metadata or {}
    return {
        "Programa que gerou": f"{meta.get('creator') or '-'} / {meta.get('producer') or '-'}",
        "Fontes na página": len(pg.get_fonts(full=True)),
        "Comandos de texto na página (BT)": len(re.findall(rb"\bBT\b", conteudo)),
        "Imagens na página": len(pg.get_images(full=True)),
        "Anotações na página": len(list(pg.annots() or [])),
        "Rotação / área": f"{pg.rotation} / {tuple(round(v) for v in pg.mediabox)}",
        "Caracteres nas 10 primeiras páginas": amostra,
    }


def diagnosticar(caminho: Path, pagina: int, alvo: Alvo) -> str:
    with TRAVA_PDF:
        doc = pymupdf.open(caminho)
    try:
        total = len(doc)
        if not 0 <= pagina < total:
            return f"O arquivo tem {total} páginas. Página {pagina + 1} não existe."
        with TRAVA_PDF:
            estrutura = _estrutura(doc, doc[pagina])
        try:
            bruto, via_ocr = texto_da_pagina(doc, pagina, alvo.ocr)
        except ocr.OcrIndisponivel as e:
            bruto, via_ocr = "", False
            estrutura["OCR"] = f"indisponível: {e}"
    finally:
        with TRAVA_PDF:
            doc.close()
    if via_ocr:
        estrutura["OCR"] = "página sem texto gravado; o texto abaixo veio do OCR do Windows"
    elif "OCR" not in estrutura:
        estrutura["OCR"] = "não usado" + ("" if alvo.ocr else " (desligado no perfil)")
    texto = normalizar(bruto)
    linhas = [x for x in bruto.splitlines() if x.strip()]
    saida = [
        f"Arquivo: {Path(caminho).name}",
        f"Página {pagina + 1} de {total}",
        f"Caracteres extraídos: {len(bruto.strip())} | Linhas com texto: {len(linhas)}",
        "",
        "Estrutura do PDF:",
        *(f"  {k}: {v}" for k, v in estrutura.items()),
        "",
    ]
    if not bruto.strip() and not via_ocr:
        if not estrutura["Comandos de texto na página (BT)"] and not estrutura["Fontes na página"]:
            saida.append(
                "NENHUM TEXTO NO ARQUIVO: a página é só imagem. O texto selecionável que aparece no visualizador "
                "foi gerado pelo próprio visualizador (OCR na hora), não está gravado no PDF."
            )
        else:
            saida.append("NENHUM TEXTO EXTRAÍDO, mas o PDF tem comandos de texto. Envie este diagnóstico.")
        return "\n".join(saida)
    acerto = casar_pagina(texto, alvo)
    saida.append(f"Resultado: {'ENCONTRADA por ' + acerto[0].value + f' (escore {acerto[1]:.0f})' if acerto else 'NÃO ENCONTRADA'}")
    saida.append("")
    if alvo.regex_matricula:
        digitos = re.sub(r"\D", "", alvo.regex_matricula.pattern.split("0*", 1)[-1])
        saida.append("Matrícula:")
        frouxo = re.compile(r"\D{0,3}".join(digitos)) if digitos else None
        achados = [m for m in frouxo.finditer(texto)] if frouxo else []
        if not achados:
            saida.append("  os dígitos da matrícula não aparecem na página, nem separados por pontos ou espaços")
        for m in achados[:5]:
            ini, fim = max(m.start() - 25, 0), min(m.end() + 25, len(texto))
            saida.append(f"  trecho: ...{texto[ini:fim]!r}...")
        saida.append("")
    if alvo.tokens_nome:
        saida.append(f"Nome (palavras usadas: {', '.join(alvo.tokens_nome)}; limiar {alvo.limiar}):")
        melhores = sorted(((escore_nome(alvo.tokens_nome, t), t) for t in trechos(texto, len(alvo.tokens_nome))), reverse=True)
        for e, t in melhores[:5]:
            saida.append(f"  {e:5.1f}  {t[:100]!r}")
        saida.append("")
    saida.append("Texto extraído (primeiras 80 linhas, como o programa lê):")
    saida.extend(f"  {i + 1:3d} | {x!r}" for i, x in enumerate(linhas[:80]))
    return "\n".join(saida)
