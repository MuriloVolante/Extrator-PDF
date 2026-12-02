import asyncio
import sys
import threading

DPI = 200
_local = threading.local()

AJUDA_IDIOMA = (
    "Instale o OCR em português: Configurações > Hora e idioma > Idioma e região > Português (Brasil) > "
    "Opções de idioma > Reconhecimento óptico de caracteres."
)


class OcrIndisponivel(Exception):
    pass


def _iniciar_thread() -> None:
    if getattr(_local, "iniciado", False):
        return
    try:
        from winrt import _winrt

        _winrt.init_apartment(_winrt.MTA)
    except Exception:
        pass
    _local.iniciado = True


def _motor():
    motor = getattr(_local, "motor", None)
    if motor is not None:
        return motor
    if sys.platform != "win32":
        raise OcrIndisponivel("O OCR do Windows só existe no Windows.")
    _iniciar_thread()
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
    except ImportError as e:
        raise OcrIndisponivel(f"Pacotes do OCR do Windows não instalados ({e.name}). Rode o iniciar.py de novo.")
    motor = None
    try:
        motor = OcrEngine.try_create_from_language(Language("pt-BR"))
    except Exception:
        motor = None
    if motor is None:
        motor = OcrEngine.try_create_from_user_profile_languages()
    if motor is None:
        raise OcrIndisponivel("Nenhum idioma de OCR instalado no Windows. " + AJUDA_IDIOMA)
    _local.motor = motor
    return motor


def dimensao_maxima() -> int:
    try:
        from winrt.windows.media.ocr import OcrEngine

        return int(OcrEngine.max_image_dimension)
    except Exception:
        return 10000


def reconhecer(rgba: bytes, largura: int, altura: int) -> str:
    motor = _motor()
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap

    bmp = SoftwareBitmap.create_copy_from_buffer(
        rgba, BitmapPixelFormat.BGRA8, largura, altura, BitmapAlphaMode.PREMULTIPLIED
    )

    async def rodar():
        return await motor.recognize_async(bmp)

    resultado = asyncio.run(rodar())
    return "\n".join(linha.text for linha in resultado.lines)
