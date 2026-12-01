import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from extrator.core import onedrive
from extrator.core.texto import normalizar

log = logging.getLogger(__name__)

RE_FAIXA = re.compile(r"(?<!\d)(\d{4,6})\s*[-–]\s*(\d{4,6})(?!\d)")


@dataclass(frozen=True)
class Candidato:
    caminho: Path
    tamanho: int
    mtime_ns: int
    atributos: int | None = None

    @property
    def na_nuvem(self) -> bool | None:
        return onedrive.na_nuvem(self.atributos)


@dataclass
class Varredura:
    candidatos: list[Candidato] = field(default_factory=list)
    fora_do_filtro: int = 0
    fora_da_faixa: list[tuple[Path, str]] = field(default_factory=list)
    todos: list[Path] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(c.tamanho for c in self.candidatos)

    @property
    def qtd_nuvem(self) -> int:
        return sum(1 for c in self.candidatos if c.na_nuvem)

    @property
    def qtd_local(self) -> int:
        return sum(1 for c in self.candidatos if c.na_nuvem is False)

    @property
    def qtd_desconhecido(self) -> int:
        return sum(1 for c in self.candidatos if c.na_nuvem is None)


def passa_filtro_nome(nome_arquivo: str, filtro: str) -> bool:
    filtro = normalizar(filtro.strip())
    return not filtro or filtro in normalizar(nome_arquivo)


def faixa_no_nome(nome_arquivo: str) -> tuple[int, int] | None:
    m = RE_FAIXA.search(nome_arquivo)
    if not m:
        return None
    inicio, fim = int(m.group(1)), int(m.group(2))
    return (inicio, fim) if inicio <= fim else None


def _listar_pdfs(pasta: Path):
    pilha = [pasta]
    while pilha:
        atual = pilha.pop()
        try:
            with os.scandir(atual) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        pilha.append(Path(e.path))
                    elif e.is_file() and e.name.lower().endswith(".pdf"):
                        yield e
        except OSError as erro:
            log.warning("Pasta ignorada %s: %s", atual, erro)


def varrer(pasta: Path, filtro_nome: str = "", matricula_limpa: str = "", usar_faixa: bool = True) -> Varredura:
    v = Varredura()
    matr = int(matricula_limpa) if matricula_limpa else None
    for e in _listar_pdfs(Path(pasta)):
        v.todos.append(Path(e.path))
        if not passa_filtro_nome(e.name, filtro_nome):
            v.fora_do_filtro += 1
            continue
        if usar_faixa and matr is not None:
            faixa = faixa_no_nome(e.name)
            if faixa and not faixa[0] <= matr <= faixa[1]:
                motivo = f"matrícula {matr} fora da faixa {faixa[0]}-{faixa[1]}"
                v.fora_da_faixa.append((Path(e.path), motivo))
                log.info("Descartado por faixa: %s (%s)", e.name, motivo)
                continue
        st = e.stat()
        v.candidatos.append(Candidato(Path(e.path), st.st_size, st.st_mtime_ns, onedrive.atributos(st)))
    v.candidatos.sort(key=lambda c: str(c.caminho).lower())
    v.todos.sort(key=lambda p: str(p).lower())
    return v
