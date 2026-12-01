import os

FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
_MASCARA_NUVEM = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS


def atributos(st: os.stat_result) -> int | None:
    return getattr(st, "st_file_attributes", None)


def na_nuvem(attrs: int | None) -> bool | None:
    if attrs is None:
        return None
    return bool(attrs & _MASCARA_NUVEM)


FILE_ATTRIBUTE_PINNED = 0x80000
FILE_ATTRIBUTE_UNPINNED = 0x100000


def estado(caminho) -> bool | None:
    try:
        return na_nuvem(atributos(os.stat(caminho)))
    except OSError:
        return None


def devolver_a_nuvem(caminho) -> str:
    import ctypes

    k32 = ctypes.windll.kernel32
    k32.GetFileAttributesW.restype = ctypes.c_uint32
    attrs = k32.GetFileAttributesW(str(caminho))
    if attrs == 0xFFFFFFFF:
        raise OSError(ctypes.get_last_error() or "arquivo inacessível")
    if attrs & FILE_ATTRIBUTE_PINNED:
        return "ignorado: arquivo marcado como 'Sempre manter neste dispositivo'"
    novo = attrs | FILE_ATTRIBUTE_UNPINNED
    if novo == attrs:
        return "já estava marcado para liberar espaço"
    if not k32.SetFileAttributesW(str(caminho), novo):
        raise ctypes.WinError()
    return "marcado para liberar espaço (+U)"
