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
