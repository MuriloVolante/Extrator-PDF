import unicodedata


def normalizar(texto: str) -> str:
    if not texto:
        return ""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return sem_acento.lower()
