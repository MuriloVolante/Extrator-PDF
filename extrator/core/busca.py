import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from rapidfuzz import fuzz, process

from extrator.core.documento import TRAVA_PDF
from extrator.core.filtros import Candidato
from extrator.core.models import ConfigBusca, Motivo, Origem, PaginaEncontrada, ResultadoArquivo
from extrator.core.texto import normalizar, normalizar_digitos

STOPWORDS = frozenset({"de", "da", "do", "das", "dos", "e"})
LIMIAR_TOKEN = 80
TAM_BLOCO = 8 * 1024 * 1024
_RE_PALAVRA = re.compile(r"[a-z]+")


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

    @classmethod
    def de(cls, cfg: ConfigBusca) -> "Alvo":
        matr = cfg.funcionario.matricula_limpa
        regex = re.compile(rf"(?<!\d){matr}(?!\d)") if matr else None
        return cls(regex, tuple(_significativos(cfg.funcionario.nome_normalizado)), cfg.limiar, cfg.duplex)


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


def casar_pagina(texto: str, alvo: Alvo) -> tuple[Motivo, float, str] | None:
    if alvo.regex_matricula:
        m = alvo.regex_matricula.search(normalizar_digitos(texto))
        if m:
            ini = texto.rfind("\n", 0, m.start()) + 1
            fim = texto.find("\n", m.end())
            return Motivo.MATRICULA, 100.0, texto[ini : fim if fim >= 0 else None].strip()
    melhor, linha_melhor = 0.0, ""
    for linha in texto.splitlines():
        e = escore_nome(alvo.tokens_nome, linha)
        if e > melhor:
            melhor, linha_melhor = e, linha.strip()
    if melhor >= alvo.limiar:
        return Motivo.NOME, round(melhor, 1), linha_melhor
    return None


def _paginas_da(i: int, texto: str, alvo: Alvo, arquivo: Path, total: int) -> list[PaginaEncontrada]:
    if alvo.duplex and i % 2:
        return []
    acerto = casar_pagina(texto, alvo)
    if not acerto:
        return []
    motivo, escore, linha = acerto
    saida = [PaginaEncontrada(arquivo, i, motivo, escore, linha)]
    if alvo.duplex and i + 1 < total:
        saida.append(PaginaEncontrada(arquivo, i + 1, Motivo.DUPLEX))
    return saida


def analisar_textos(textos: list[str], alvo: Alvo, arquivo: Path) -> list[PaginaEncontrada]:
    total = len(textos)
    return [p for i, t in enumerate(textos) for p in _paginas_da(i, t, alvo, arquivo, total)]


def _hidratar(caminho: Path, cancelar: threading.Event, ao_ler: Callable[[int], None] | None) -> None:
    buf = bytearray(TAM_BLOCO)
    with open(caminho, "rb", buffering=0) as f:
        while n := f.readinto(buf):
            if cancelar.is_set():
                raise Cancelado
            if ao_ler:
                ao_ler(n)


def analisar_pdf(
    caminho: Path,
    alvo: Alvo,
    cancelar: threading.Event,
    pre_ler: bool = False,
    ao_ler: Callable[[int], None] | None = None,
) -> tuple[ResultadoArquivo, list[str] | None]:
    res = ResultadoArquivo(Path(caminho))
    try:
        if pre_ler:
            _hidratar(caminho, cancelar, ao_ler)
        with TRAVA_PDF, pymupdf.open(caminho) as doc:
            total = res.total_paginas = len(doc)
            textos = []
            for i, pagina in enumerate(doc):
                if cancelar.is_set():
                    raise Cancelado
                texto = normalizar(pagina.get_text("text") or "")
                textos.append(texto)
                res.paginas.extend(_paginas_da(i, texto, alvo, res.arquivo, total))
        return res, textos
    except Cancelado:
        res.cancelado = True
    except Exception as e:
        res.erro = f"{type(e).__name__}: {e}"
    return res, None


def _origem(c: Candidato) -> Origem:
    return {True: Origem.NUVEM, False: Origem.LOCAL}.get(c.na_nuvem, Origem.DESCONHECIDA)


def _processar(c: Candidato, alvo: Alvo, cancelar: threading.Event) -> ResultadoArquivo:
    if cancelar.is_set():
        return ResultadoArquivo(c.caminho, origem=_origem(c), cancelado=True)
    res, _ = analisar_pdf(c.caminho, alvo, cancelar, pre_ler=c.na_nuvem is not False)
    res.origem = _origem(c)
    return res


def executar_busca(
    candidatos: list[Candidato],
    cfg: ConfigBusca,
    cancelar: threading.Event,
    ao_resultado: Callable[[ResultadoArquivo], None] | None = None,
) -> list[ResultadoArquivo]:
    alvo = Alvo.de(cfg)
    resultados = []
    with ThreadPoolExecutor(max_workers=cfg.max_workers) as ex:
        futuros = [ex.submit(_processar, c, alvo, cancelar) for c in candidatos]
        for f in as_completed(futuros):
            r = f.result()
            resultados.append(r)
            if ao_resultado:
                ao_resultado(r)
    resultados.sort(key=lambda r: str(r.arquivo).lower())
    return resultados
