import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from extrator.core.models import Funcionario

CAMINHO_PADRAO = Path(__file__).resolve().parents[2] / "perfil.json"


def pasta_downloads() -> Path:
    if sys.platform == "win32":
        try:
            import ctypes
            from uuid import UUID

            guid = (ctypes.c_byte * 16).from_buffer_copy(UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le)
            ptr = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(ptr)) == 0:
                caminho = Path(ptr.value)
                ctypes.windll.ole32.CoTaskMemFree(ptr)
                return caminho
        except Exception:
            pass
    return Path.home() / "Downloads"


@dataclass
class Perfil:
    nome: str = ""
    matricula: str = ""
    exata: bool = True
    limiar_aproximada: int = 75
    duplex: bool = False
    filtro_nome: str = ""
    filtro_faixa: bool = True
    max_workers: int = 4
    pasta_saida: str = ""
    ultima_pasta: str = ""
    ultimo_nome_arquivo: str = ""
    prioridade_baixa: bool = True
    usar_indice: bool = True
    usar_ocr: bool = True
    pausar_ao_encontrar: bool = True
    devolver_nuvem: bool = False

    def __post_init__(self) -> None:
        if not self.pasta_saida:
            self.pasta_saida = str(pasta_downloads())

    def validar(self) -> list[str]:
        erros = []
        try:
            Funcionario(self.nome, self.matricula)
        except ValueError as e:
            erros.append(str(e))
        if not 50 <= self.limiar_aproximada <= 100:
            erros.append("Limiar da busca aproximada deve ficar entre 50 e 100.")
        if not 1 <= self.max_workers <= 16:
            erros.append("Número de workers deve ficar entre 1 e 16.")
        return erros

    def funcionario(self) -> Funcionario:
        return Funcionario(self.nome, self.matricula)


def _migrar_legado(dados: dict) -> dict:
    if "precisao" in dados and "exata" not in dados:
        dados["exata"] = float(dados["precisao"]) >= 0.95
    if "filtro" in dados and "filtro_nome" not in dados:
        dados["filtro_nome"] = dados["filtro"]
    return dados


def carregar(caminho: Path = CAMINHO_PADRAO) -> Perfil:
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
        if not isinstance(dados, dict):
            return Perfil()
    except (OSError, ValueError):
        return Perfil()
    dados = _migrar_legado(dados)
    padrao = Perfil()
    valores = {}
    for f in fields(Perfil):
        if f.name not in dados:
            continue
        atual = getattr(padrao, f.name)
        try:
            valores[f.name] = type(atual)(dados[f.name])
        except (TypeError, ValueError):
            pass
    return Perfil(**valores)


def salvar(perfil: Perfil, caminho: Path = CAMINHO_PADRAO) -> None:
    caminho = Path(caminho)
    tmp = caminho.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(perfil), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, caminho)
