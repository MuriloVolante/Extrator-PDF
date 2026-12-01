import re
import unicodedata

_RE_TOKEN = re.compile(r"\S+")
_DIGITOS_OCR = str.maketrans({"o": "0", "i": "1", "l": "1"})


def normalizar(texto: str) -> str:
    if not texto:
        return ""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return sem_acento.lower()


def normalizar_digitos(texto_normalizado: str) -> str:
    def trocar(m: re.Match) -> str:
        tok = m.group(0)
        return tok.translate(_DIGITOS_OCR) if any(c.isdigit() for c in tok) else tok

    return _RE_TOKEN.sub(trocar, texto_normalizado)
