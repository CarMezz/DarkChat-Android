"""Локальное распознавание речи (faster-whisper). Модель скачивается при первом
использовании. Установка:  pip install faster-whisper"""
import threading

_lock = threading.Lock()
_model = None  # (размер, модель)


def transcribe(path, size="small", lang="ru"):
    global _model
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("не установлен faster-whisper: pip install faster-whisper")
    with _lock:
        if _model is None or _model[0] != size:
            _model = (size, WhisperModel(size, device="cpu", compute_type="int8"))
        language = None if str(lang).lower() in ("", "auto") else lang
        segments, _info = _model[1].transcribe(path, language=language)
        return " ".join(seg.text.strip() for seg in segments).strip()
