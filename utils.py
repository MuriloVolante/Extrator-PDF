import re
import sys
import unicodedata
import psutil
from pathlib import Path

def remover_acentos(texto: str) -> str:
    if not texto: return ""
    return "".join(c for c in unicodedata.normalize("NFD", texto) 
                   if unicodedata.category(c) != "Mn").lower()

def nome_seguro(texto: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "", texto).strip()

def aplicar_prioridade_baixa():
    try:
        p = psutil.Process()
        if sys.platform == "win32":
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        else:
            p.nice(10)
    except: pass

def extrair_data_por_pasta(pdf_path: Path, base_dir: Path) -> tuple[str, str, str]:
    cidade, mes, ano = "Desconhecido", "00", "0000"
    _RE_MES_ANO = re.compile(r"(\d{1,2})[.\-/](\d{2,4})")
    
    try:
        partes = pdf_path.relative_to(base_dir).parts
    except:
        partes = pdf_path.parts

    # Busca Mês.Ano subindo as pastas
    for parte in reversed(partes):
        m = _RE_MES_ANO.search(parte)
        if m:
            mes = m.group(1).zfill(2)
            ano = m.group(2)
            if len(ano) == 2: ano = "20" + ano
            break

    # Cidade é a primeira pasta do caminho relativo
    if len(partes) > 0:
        cidade = partes[0].split('_')[0].split('-')[0].capitalize()

    return cidade, mes, ano