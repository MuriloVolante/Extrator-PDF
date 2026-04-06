import re
from dataclasses import dataclass, field
from pathlib import Path

@dataclass
class Funcionario:
    nome: str = ""
    matricula: str = ""

    def __post_init__(self) -> None:
        if not self.nome and not self.matricula:
            raise ValueError("Informe ao menos nome ou matrícula.")
        self.matricula_limpa = re.sub(r"\D", "", self.matricula)

    @property
    def id_display(self) -> str:
        partes = []
        if self.nome: partes.append(self.nome)
        if self.matricula: partes.append(f"({self.matricula})")
        return " ".join(partes)

@dataclass
class ConfigBusca:
    base_dir: Path
    funcionario: Funcionario
    pasta_saida: Path
    precisao: float = 0.95
    termo_filtro: str = ""
    max_workers: int = 4

@dataclass
class ResultadoPDF:
    pdf_path: Path
    paginas: list[int] = field(default_factory=list)
    total_paginas_arquivo: int = 0
    erro: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.paginas) and not self.erro
    
@dataclass
class Funcionario:
    nome: str = ""
    matricula: str = ""

    def __post_init__(self) -> None:
        if not self.nome and not self.matricula:
            raise ValueError("Informe ao menos nome ou matrícula.")
        self.matricula_limpa = re.sub(r"\D", "", self.matricula)

    # ADICIONE ESTA PARTE AQUI:
    @property
    def nome_normalizado(self) -> str:
        from utils import remover_acentos
        return remover_acentos(self.nome)

    @property
    def id_display(self) -> str:
        partes = []
        if self.nome: partes.append(self.nome)
        if self.matricula: partes.append(f"({self.matricula})")
        return " ".join(partes)