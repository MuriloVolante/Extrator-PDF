import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from extrator.core.texto import normalizar

LIMIAR_EXATA = 95


class Motivo(str, Enum):
    MATRICULA = "matricula"
    NOME = "nome"
    DUPLEX = "duplex"


class Origem(str, Enum):
    INDICE = "indice"
    LOCAL = "local"
    NUVEM = "nuvem"
    DESCONHECIDA = "desconhecida"


@dataclass(frozen=True)
class Funcionario:
    nome: str = ""
    matricula: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "nome", self.nome.strip())
        object.__setattr__(self, "matricula", self.matricula.strip())
        if not self.nome and not self.matricula_limpa:
            raise ValueError("Informe ao menos nome ou matrícula.")

    @property
    def matricula_limpa(self) -> str:
        return re.sub(r"\D", "", self.matricula)

    @property
    def nome_normalizado(self) -> str:
        return normalizar(self.nome)


@dataclass
class ConfigBusca:
    pasta: Path
    funcionario: Funcionario
    exata: bool = True
    limiar_aproximada: int = 75
    duplex: bool = False
    filtro_nome: str = ""
    filtro_faixa: bool = True
    max_workers: int = 4
    usar_ocr: bool = True

    @property
    def limiar(self) -> int:
        return LIMIAR_EXATA if self.exata else self.limiar_aproximada


@dataclass(frozen=True)
class PaginaEncontrada:
    arquivo: Path
    pagina: int
    motivo: Motivo
    escore: float = 0.0
    linha: str = ""


@dataclass
class ResultadoArquivo:
    arquivo: Path
    paginas: list[PaginaEncontrada] = field(default_factory=list)
    total_paginas: int = 0
    origem: Origem = Origem.DESCONHECIDA
    erro: str = ""
    cancelado: bool = False
    paginas_ocr: int = 0
    paginas_reaproveitadas: int = 0
    segundos_download: float = 0.0
    segundos_leitura: float = 0.0

    @property
    def ok(self) -> bool:
        return bool(self.paginas) and not self.erro
