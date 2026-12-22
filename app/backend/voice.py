"""Offline CPU voice module for TuBu: Piper TTS, faster-whisper STT and mic capture.

Everything in this module runs locally on the CPU (no GPU, no network once the
model assets are present under ``app/assets``):

* **TTS** - Piper (``piper-tts`` Python package) with the ``en_US-hfc_female-medium``
  voice (22.05 kHz mono 16-bit PCM), slightly slowed down (``length_scale=1.05``)
  so TuBu sounds relaxed and soft rather than rushed.
* **STT** - ``faster-whisper`` ``tiny.en`` with int8 quantisation on 4 CPU threads.
* **Mic capture** - ``sounddevice`` 16 kHz mono int16 input stream with an
  adaptive-RMS voice activity detector, pre-roll and silence-based stopping.

The module is designed to be imported by the aiohttp backend and called from
worker threads:

* Heavy dependencies (``piper_tts``, ``faster_whisper``, ``sounddevice``) are
  imported lazily the first time they are needed, so importing this module is
  cheap.
* Model singletons (TTS voice, STT model) are loaded once, lazily, behind
  module-level locks. All public functions are safe to call concurrently from
  multiple threads; TTS and STT calls are serialised internally to keep CPU
  usage low and because the underlying runtimes are not guaranteed thread-safe.
* Functions never call ``sys.exit`` or print to stdout; errors are raised as
  regular exceptions with clear messages.

Public API
----------
========================================  =====================================================
``synthesize_to_wav_bytes(text)``         Clean text -> WAV bytes (16-bit mono 22.05 kHz).
``synthesize_to_file(text, path)``        Same, written to disk; returns duration in seconds.
``transcribe_file(path)``                 Transcribe an audio file -> text.
``transcribe_wav_bytes(data)``            Transcribe WAV bytes -> text.
``record_utterance(...)``                 Record one utterance (blocking), returns temp WAV path.
``list_input_devices()``                  Enumerate available input devices.
``mic_available()``                       ``True`` if at least one input device exists.
``warmup()``                              Preload TTS voice + STT model.
========================================  =====================================================

Assets expected on disk (downloaded once, bundled with the app)::

    app/assets/voices/en_US-hfc_female-medium.onnx
    app/assets/voices/en_US-hfc_female-medium.onnx.json
    app/assets/whisper/models--Systran--faster-whisper-tiny.en/...   (HF cache layout)
"""

from __future__ import annotations

import io
import logging
import math
import os
import re
import tempfile
import threading
import unicodedata
import wave
from collections import deque
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Union

import numpy as np

logger = logging.getLogger("tubu.voice")

__all__ = [
    # Constants
    "APP_DIR",
    "ASSETS_DIR",
    "VOICE_NAME",
    "VOICE_MODEL_PATH",
    "VOICE_CONFIG_PATH",
    "SAMPLE_RATE",
    "TTS_LENGTH_SCALE",
    "WHISPER_MODEL_NAME",
    "WHISPER_DIR",
    "MIC_SAMPLE_RATE",
    # TTS
    "synthesize_to_wav_bytes",
    "synthesize_to_file",
    # STT
    "transcribe_file",
    "transcribe_wav_bytes",
    # Microphone
    "list_input_devices",
    "mic_available",
    "record_utterance",
    # Lifecycle
    "warmup",
]

# --------------------------------------------------------------------------- #
# Paths and model configuration
# --------------------------------------------------------------------------- #

APP_DIR: Path = Path(__file__).resolve().parent.parent
ASSETS_DIR: Path = APP_DIR / "assets"

#: Piper voice used for TuBu's spoken replies.
VOICE_NAME: str = "en_US-hfc_female-medium"
VOICE_DIR: Path = ASSETS_DIR / "voices"
VOICE_MODEL_PATH: Path = VOICE_DIR / f"{VOICE_NAME}.onnx"
VOICE_CONFIG_PATH: Path = VOICE_DIR / f"{VOICE_NAME}.onnx.json"

#: Output sample rate of the Piper voice (Hz). WAVs are mono, 16-bit PCM.
SAMPLE_RATE: int = 22050
SAMPLE_WIDTH: int = 2

#: Speaking-rate multiplier (> 1.0 = slower). 1.05 gives a relaxed, unhurried pace.
TTS_LENGTH_SCALE: float = 1.05
#: Peak-normalised output volume (0..1); slightly below 1.0 to keep it gentle.
TTS_VOLUME: float = 0.9
#: Long text is split into chunks of at most this many characters.
TTS_MAX_CHARS_PER_CHUNK: int = 240
#: Pause inserted between sentences (seconds).
TTS_SENTENCE_PAUSE_SEC: float = 0.22
#: Pause inserted between paragraphs / newline-separated blocks (seconds).
TTS_PARAGRAPH_PAUSE_SEC: float = 0.42
#: Silence kept around each synthesised sentence before trimming (seconds).
TTS_EDGE_PAD_SEC: float = 0.05
#: Length of the fade applied at trimmed chunk edges to avoid clicks (seconds).
TTS_FADE_SEC: float = 0.008
#: Amplitude (normalised 0..1) below which audio is treated as silence when trimming.
TTS_TRIM_THRESHOLD: float = 0.006
#: Duration of the silent WAV returned when the text has nothing speakable (seconds).
TTS_EMPTY_AUDIO_SEC: float = 0.35

#: faster-whisper model name.
WHISPER_MODEL_NAME: str = "tiny.en"
WHISPER_DIR: Path = ASSETS_DIR / "whisper"
WHISPER_COMPUTE_TYPE: str = "int8"
WHISPER_CPU_THREADS: int = 4
STT_BEAM_SIZE: int = 1
STT_LANGUAGE: str = "en"

#: Capture format for the microphone (Hz). faster-whisper resamples internally.
MIC_SAMPLE_RATE: int = 16000
MIC_CHANNELS: int = 1
#: VAD analysis block length (milliseconds). 30 ms = 480 samples at 16 kHz.
MIC_BLOCK_MS: int = 30
MIC_FRAME_SAMPLES: int = MIC_SAMPLE_RATE * MIC_BLOCK_MS // 1000
#: Consecutive loud frames needed before speech is considered to have started.
MIC_ONSET_FRAMES: int = 2
#: Trailing silence kept after the last voiced frame in the saved utterance (seconds).
MIC_TAIL_PAD_SEC: float = 0.25

#: VAD thresholds, expressed as normalised full-scale RMS (1.0 == 32768).
VAD_START_MIN_RMS: float = 0.012
VAD_KEEP_MIN_RMS: float = 0.007
VAD_START_NOISE_MULT: float = 3.5
VAD_KEEP_NOISE_MULT: float = 2.2
VAD_INITIAL_NOISE_FLOOR: float = 0.002
VAD_MIN_NOISE_FLOOR: float = 0.0005
VAD_MAX_NOISE_FLOOR: float = 0.04
#: Exponential moving-average rates for the adaptive noise floor.
VAD_NOISE_UP_RATE: float = 0.03
VAD_NOISE_DOWN_RATE: float = 0.2

# --------------------------------------------------------------------------- #
# Lazy singletons and locks
# --------------------------------------------------------------------------- #

_tts_lock = threading.RLock()
_tts_voice: Any = None
_tts_config: Any = None

_stt_lock = threading.RLock()
_stt_model: Any = None


# --------------------------------------------------------------------------- #
# TTS text cleaning and chunking
# --------------------------------------------------------------------------- #

#: Characters/phrases replaced before filtering. Emojis and other symbols are
#: dropped by the whitelist regex below; eSpeak would otherwise read emoji names
#: aloud ("smiling face with smiling eyes"), so they must be stripped.
_TEXT_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("<3", " love "),
    ("\u2019", "'"),
    ("\u2018", "'"),
    ("\u201b", "'"),
    ("\u2032", "'"),
    ("\u00b4", "'"),
    ("\u201c", '"'),
    ("\u201d", '"'),
    ("\u201e", '"'),
    ("\u2033", '"'),
    ("\u00ab", '"'),
    ("\u00bb", '"'),
    ("\u2014", ", "),
    ("\u2013", ", "),
    ("\u2015", ", "),
    ("\u2212", " "),
    ("\u2026", "..."),
    ("&", " and "),
    ("%", " percent "),
    ("@", " at "),
    ("+", " plus "),
    ("/", " "),
    ("\\", " "),
)

#: Anything outside this set is replaced with a space (emojis, markdown markers,
#: Devanagari and other scripts the English Piper voice cannot pronounce).
_ALLOWED_CHARS_RE = re.compile(r"[^A-Za-z0-9\s.,!?;:'\"()\-]")
_HAS_SPEAKABLE_RE = re.compile(r"[A-Za-z0-9]")
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?;:])\s+")


def _clean_line(line: str) -> str:
    """Clean a single line of text into speakable ASCII for Piper.

    Replaces smart quotes/dashes, expands a few symbols into words, strips
    accents, drops emojis and any other unsupported characters, and tidies up
    whitespace and punctuation. Returns an empty string if nothing speakable
    remains.
    """
    text = line
    for old, new in _TEXT_REPLACEMENTS:
        text = text.replace(old, new)
    # Decompose accented Latin letters (café -> cafe) and drop combining marks.
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    # Whitelist ASCII letters, digits, whitespace and a few harmless punctuation.
    text = _ALLOWED_CHARS_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Tidy punctuation spacing.
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", text)
    text = re.sub(r",\s*([.!?])", r"\1", text)
    text = re.sub(r"\.{4,}", "...", text)
    text = re.sub(r"!{2,}", "!", text)
    text = re.sub(r"\?{2,}", "?", text)
    text = re.sub(r"^[\s,.;:!?]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not _HAS_SPEAKABLE_RE.search(text):
        return ""
    return text


def _clean_text_for_tts(text: str) -> str:
    """Return a cleaned, speakable version of ``text`` (lines kept as paragraphs).

    Raises ``TypeError`` if ``text`` is not a string. May return an empty string
    when the input contains nothing speakable (e.g. only emojis).
    """
    if not isinstance(text, str):
        raise TypeError(f"text must be a str, got {type(text).__name__}")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for raw_line in normalized.split("\n"):
        cleaned = _clean_line(raw_line)
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def _split_paragraphs(cleaned_text: str) -> list[str]:
    """Split cleaned text into non-empty paragraphs on newlines."""
    return [part.strip() for part in cleaned_text.split("\n") if part.strip()]


def _split_long_segment(segment: str, max_chars: int) -> list[str]:
    """Split a single over-long sentence into word-boundary pieces <= ``max_chars``."""
    pieces: list[str] = []
    current = ""
    for word in segment.split():
        while len(word) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(word[:max_chars])
            word = word[max_chars:]
        if current and len(current) + 1 + len(word) > max_chars:
            pieces.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        pieces.append(current)
    return pieces


def _chunk_paragraph(paragraph: str, max_chars: int = TTS_MAX_CHARS_PER_CHUNK) -> list[str]:
    """Split a paragraph into sentence-aligned chunks of at most ``max_chars``."""
    sentences = [s.strip() for s in _SENTENCE_BOUNDARY_RE.split(paragraph) if s.strip()]
    pieces: list[str] = []
    for sentence in sentences:
        if len(sentence) <= max_chars:
            pieces.append(sentence)
        else:
            pieces.extend(_split_long_segment(sentence, max_chars))
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if current and len(current) + 1 + len(piece) > max_chars:
            chunks.append(current)
            current = piece
        else:
            current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks


# --------------------------------------------------------------------------- #
# Low-level audio helpers
# --------------------------------------------------------------------------- #


def _silence_pcm(seconds: float, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Return ``seconds`` of silent mono 16-bit PCM."""
    return bytes(2 * max(0, int(round(seconds * sample_rate))))


def _pcm16_to_wav_bytes(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Wrap raw mono 16-bit PCM in a standard RIFF/WAVE container."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(int(sample_rate))
        wav_file.writeframes(pcm)
    return buffer.getvalue()


def _wav_duration_seconds(wav_bytes: bytes) -> float:
    """Return the duration of WAV bytes in seconds."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav_file:
        rate = wav_file.getframerate()
        frames = wav_file.getnframes()
    return frames / float(rate) if rate > 0 else 0.0


def _trim_pcm16(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Trim leading/trailing silence from mono 16-bit PCM and apply a short fade.

    Piper pads each sentence with roughly 0.2-0.3 s of silence at both ends;
    trimming it lets us control pauses between sentences ourselves. Returns
    ``b""`` when the chunk contains no audible signal.
    """
    samples = np.frombuffer(pcm_bytes, dtype="<i2")
    if samples.size == 0:
        return b""
    threshold = int(TTS_TRIM_THRESHOLD * 32768.0)
    audible = np.flatnonzero(np.abs(samples.astype(np.int32)) > threshold)
    if audible.size == 0:
        return b""
    pad = int(TTS_EDGE_PAD_SEC * sample_rate)
    start = max(0, int(audible[0]) - pad)
    end = min(samples.size, int(audible[-1]) + 1 + pad)
    segment = samples[start:end].astype(np.float32)
    fade = min(int(TTS_FADE_SEC * sample_rate), segment.size // 2)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        segment[:fade] *= ramp
        segment[-fade:] *= ramp[::-1]
    trimmed = np.clip(np.rint(segment), -32768, 32767).astype("<i2")
    return trimmed.tobytes()


# --------------------------------------------------------------------------- #
# TTS engine
# --------------------------------------------------------------------------- #


def _get_tts() -> tuple[Any, Any]:
    """Return the ``(PiperVoice, SynthesisConfig)`` singletons, loading lazily."""
    global _tts_voice, _tts_config
    if _tts_voice is None:
        with _tts_lock:
            if _tts_voice is None:
                try:
                    from piper_tts import PiperVoice, SynthesisConfig
                except ImportError as exc:  # pragma: no cover - dependency missing
                    raise RuntimeError(
                        "piper-tts is not installed; run: python -m pip install piper-tts"
                    ) from exc
                if not VOICE_MODEL_PATH.is_file():
                    raise FileNotFoundError(f"Piper voice model not found: {VOICE_MODEL_PATH}")
                if not VOICE_CONFIG_PATH.is_file():
                    raise FileNotFoundError(f"Piper voice config not found: {VOICE_CONFIG_PATH}")
                # noise_scale / noise_w_scale stay None so the voice's own tuned defaults apply.
                config = SynthesisConfig(
                    length_scale=TTS_LENGTH_SCALE,
                    noise_scale=None,
                    noise_w_scale=None,
                    normalize_audio=True,
                    volume=TTS_VOLUME,
                    sentence_silence=0.0,
                )
                voice = PiperVoice.load(str(VOICE_MODEL_PATH), config_path=str(VOICE_CONFIG_PATH))
                _tts_config = config
                _tts_voice = voice
    return _tts_voice, _tts_config


def _synthesize_pcm16(cleaned_text: str) -> bytes:
    """Synthesize already-cleaned text into raw mono 16-bit PCM at ``SAMPLE_RATE``.

    Text is grouped into paragraphs and sentence-aligned chunks; each Piper
    chunk is trimmed, separated by a short pause (longer across paragraphs) and
    concatenated. Returns a short silent PCM buffer when there is nothing
    speakable. Raises ``RuntimeError`` if every synthesis attempt failed.
    """
    paragraphs = _split_paragraphs(cleaned_text)
    if not paragraphs:
        return _silence_pcm(TTS_EMPTY_AUDIO_SEC)
    voice, syn_config = _get_tts()
    pcm = bytearray()
    produced_any = False
    failures: list[Exception] = []
    with _tts_lock:
        for paragraph in paragraphs:
            first_in_paragraph = True
            for chunk_text in _chunk_paragraph(paragraph):
                try:
                    audio_chunks = list(voice.synthesize(chunk_text, syn_config))
                except Exception as exc:  # keep going if only one chunk is bad
                    failures.append(exc)
                    logger.warning("Piper synthesis failed for chunk %r: %s", chunk_text[:60], exc)
                    continue
                for audio_chunk in audio_chunks:
                    trimmed = _trim_pcm16(audio_chunk.audio_int16_bytes)
                    if not trimmed:
                        continue
                    if produced_any:
                        pause = TTS_PARAGRAPH_PAUSE_SEC if first_in_paragraph else TTS_SENTENCE_PAUSE_SEC
                        pcm += _silence_pcm(pause)
                    pcm += trimmed
                    produced_any = True
                    first_in_paragraph = False
    if not produced_any:
        if failures:
            raise RuntimeError(f"TTS synthesis failed: {failures[-1]}") from failures[-1]
        return _silence_pcm(TTS_EMPTY_AUDIO_SEC)
    return bytes(pcm)


def synthesize_to_wav_bytes(text: str) -> bytes:
    """Synthesize ``text`` to WAV bytes (mono, 16-bit PCM, 22050 Hz).

    Emojis, markdown markers and unsupported characters are stripped before
    synthesis; ``<3`` is read as "love". Long or multi-paragraph text is split
    into sentence chunks with natural pauses between them. If ``text`` contains
    nothing speakable (empty string, only emojis/punctuation), a short valid
    silent WAV is returned instead of raising.

    Raises ``TypeError`` if ``text`` is not a string, ``FileNotFoundError`` if
    the voice model is missing and ``RuntimeError`` if synthesis fails entirely.
    """
    cleaned = _clean_text_for_tts(text)
    pcm = _synthesize_pcm16(cleaned)
    return _pcm16_to_wav_bytes(pcm, SAMPLE_RATE)


def synthesize_to_file(text: str, path: Union[str, os.PathLike[str]]) -> float:
    """Synthesize ``text`` and write it as a WAV file to ``path``.

    Creates parent directories if needed. Returns the audio duration in seconds.
    See :func:`synthesize_to_wav_bytes` for supported text handling and errors.
    """
    wav_bytes = synthesize_to_wav_bytes(text)
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_path = destination.with_name(f".{destination.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        temp_path.write_bytes(wav_bytes)
        os.replace(temp_path, destination)
    except OSError:
        # e.g. destination locked by a player on Windows: fall back to a direct write.
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        destination.write_bytes(wav_bytes)
    return _wav_duration_seconds(wav_bytes)


# --------------------------------------------------------------------------- #
# STT engine
# --------------------------------------------------------------------------- #


def _whisper_cached_locally() -> bool:
    """Return True if a faster-whisper model snapshot exists under ``WHISPER_DIR``."""
    try:
        return any(WHISPER_DIR.glob("models--*/snapshots/*/model.bin"))
    except OSError:
        return False


def _get_stt_model() -> Any:
    """Return the ``faster_whisper.WhisperModel`` singleton, loading lazily.

    Uses the cached model under ``WHISPER_DIR`` without touching the network when
    present; downloads it there on first use otherwise.
    """
    global _stt_model
    if _stt_model is None:
        with _stt_lock:
            if _stt_model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:  # pragma: no cover - dependency missing
                    raise RuntimeError(
                        "faster-whisper is not installed; run: python -m pip install faster-whisper"
                    ) from exc
                os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                WHISPER_DIR.mkdir(parents=True, exist_ok=True)
                model = WhisperModel(
                    WHISPER_MODEL_NAME,
                    device="cpu",
                    compute_type=WHISPER_COMPUTE_TYPE,
                    cpu_threads=WHISPER_CPU_THREADS,
                    download_root=str(WHISPER_DIR),
                    local_files_only=_whisper_cached_locally(),
                )
                _stt_model = model
    return _stt_model


def _stt_options() -> dict[str, Any]:
    """Return keyword arguments passed to ``WhisperModel.transcribe``."""
    return {
        "beam_size": STT_BEAM_SIZE,
        "language": STT_LANGUAGE,
        "task": "transcribe",
        "vad_filter": True,
        "condition_on_previous_text": False,
        "without_timestamps": True,
    }


def _join_transcript(segments: Iterable[Any]) -> str:
    """Join faster-whisper segments into a single cleaned line of text."""
    parts = []
    for segment in segments:
        text = getattr(segment, "text", "") or ""
        text = text.strip()
        if text:
            parts.append(text)
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def _is_decode_error(exc: Exception) -> bool:
    """Return True if ``exc`` is a PyAV/FFmpeg error raised while decoding audio."""
    try:
        import av

        return isinstance(exc, av.error.FFmpegError)
    except Exception:  # pragma: no cover - PyAV unavailable
        return False


def _run_transcription(source: Any) -> str:
    """Run the STT model on a path or file-like audio source and return text."""
    model = _get_stt_model()
    try:
        with _stt_lock:
            segments, _info = model.transcribe(source, **_stt_options())
            return _join_transcript(segments)
    except Exception as exc:
        if _is_decode_error(exc):
            raise ValueError(f"could not decode audio data: {exc}") from exc
        raise


def transcribe_file(path: Union[str, os.PathLike[str]]) -> str:
    """Transcribe an audio file (WAV, and anything else PyAV/FFmpeg can decode).

    Returns the recognised English text (empty string for silence/noise).
    Raises ``FileNotFoundError`` if ``path`` does not exist and ``ValueError``
    if the file cannot be decoded as audio.
    """
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"audio file not found: {source}")
    return _run_transcription(str(source))


def transcribe_wav_bytes(data: bytes) -> str:
    """Transcribe WAV audio supplied as bytes.

    Returns the recognised English text (empty string for silence/noise).
    Raises ``TypeError`` if ``data`` is not bytes-like and ``ValueError`` if the
    data is empty or cannot be decoded as audio.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError(f"data must be bytes, got {type(data).__name__}")
    raw = bytes(data)
    if not raw:
        raise ValueError("empty audio data")
    return _run_transcription(io.BytesIO(raw))


# --------------------------------------------------------------------------- #
# Microphone capture and voice activity detection
# --------------------------------------------------------------------------- #


def list_input_devices() -> list[dict[str, Any]]:
    """Return available audio input devices as a list of dictionaries.

    Each entry has the keys ``index`` (PortAudio device index), ``name``,
    ``channels`` (max input channels), ``default_samplerate``, ``hostapi``
    (host API name) and ``is_default`` (True for the default input device).
    Never raises: returns an empty list if audio devices cannot be queried.
    """
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
        try:
            default_input = sd.default.device[0]
            if default_input is None:
                default_input = -1
            default_input = int(default_input)
        except Exception:
            default_input = -1
    except Exception:
        return []
    result: list[dict[str, Any]] = []
    for index, device in enumerate(devices):
        try:
            channels = int(device.get("max_input_channels", 0) or 0)
        except Exception:
            channels = 0
        if channels <= 0:
            continue
        try:
            hostapi_index = int(device.get("hostapi", -1))
            hostapi_name = str(hostapis[hostapi_index].get("name", "")) if 0 <= hostapi_index < len(hostapis) else ""
        except Exception:
            hostapi_name = ""
        try:
            samplerate = float(device.get("default_samplerate", 0.0) or 0.0)
        except Exception:
            samplerate = 0.0
        result.append(
            {
                "index": index,
                "name": str(device.get("name", f"Input {index}")),
                "channels": channels,
                "default_samplerate": samplerate,
                "hostapi": hostapi_name,
                "is_default": index == default_input,
            }
        )
    return result


def mic_available() -> bool:
    """Return True if at least one audio input device is present, else False.

    Never raises: any error while querying audio devices yields False.
    """
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        return any(int(d.get("max_input_channels", 0) or 0) > 0 for d in devices)
    except Exception:
        return False


def _open_input_stream() -> Any:
    """Open a 16 kHz mono int16 ``sounddevice.InputStream``.

    Raises ``RuntimeError("no microphone")`` (or a message starting with
    "no microphone" plus details) when no input device exists or the stream
    cannot be opened.
    """
    try:
        import sounddevice as sd
    except Exception as exc:
        raise RuntimeError(f"no microphone (sounddevice is not available: {exc})") from exc
    try:
        devices = sd.query_devices()
        has_input = any(int(d.get("max_input_channels", 0) or 0) > 0 for d in devices)
    except Exception as exc:
        raise RuntimeError(f"no microphone (could not query audio devices: {exc})") from exc
    if not has_input:
        raise RuntimeError("no microphone")
    try:
        return sd.InputStream(
            samplerate=MIC_SAMPLE_RATE,
            channels=MIC_CHANNELS,
            dtype="int16",
            blocksize=MIC_FRAME_SAMPLES,
        )
    except Exception as exc:
        raise RuntimeError(f"no microphone (could not open input stream: {exc})") from exc


def _close_stream(stream: Any) -> None:
    """Stop and close an input stream, ignoring any cleanup errors."""
    for method_name in ("stop", "close"):
        try:
            method = getattr(stream, method_name, None)
            if callable(method):
                method()
        except Exception:
            logger.debug("error while calling stream.%s()", method_name, exc_info=True)


def _read_block(stream: Any, frames: int) -> Optional[np.ndarray]:
    """Read exactly ``frames`` mono int16 samples from ``stream``.

    Returns a 1-D ``int16`` array, or ``None`` if the stream signalled end of
    data. Raises ``RuntimeError`` when the underlying device read fails.
    """
    try:
        result = stream.read(frames)
    except Exception as exc:
        raise RuntimeError(f"microphone input error: {exc}") from exc
    data = result[0] if isinstance(result, tuple) else result
    if data is None:
        return None
    array = np.asarray(data)
    if array.ndim > 1:
        array = array[:, 0]
    array = array.reshape(-1)
    if array.dtype != np.int16:
        array = np.clip(array, -32768, 32767).astype(np.int16)
    if array.size == 0:
        return np.zeros(frames, dtype=np.int16)
    if array.size < frames:
        array = np.concatenate([array, np.zeros(frames - array.size, dtype=np.int16)])
    elif array.size > frames:
        array = array[:frames]
    return array


def _frame_rms(frame: np.ndarray) -> float:
    """Return the normalised RMS level (0..1) of an int16 audio frame."""
    if frame.size == 0:
        return 0.0
    samples = frame.astype(np.float32) * (1.0 / 32768.0)
    return float(np.sqrt(np.mean(samples * samples)))


def _adapt_noise_floor(noise_floor: float, rms: float) -> float:
    """Update the adaptive noise floor with a new non-speech frame RMS."""
    if rms < noise_floor:
        noise_floor += (rms - noise_floor) * VAD_NOISE_DOWN_RATE
    else:
        noise_floor += (rms - noise_floor) * VAD_NOISE_UP_RATE
    return min(max(noise_floor, VAD_MIN_NOISE_FLOOR), VAD_MAX_NOISE_FLOOR)


def _emit(on_event: Optional[Callable[[dict[str, Any]], Any]], event: dict[str, Any]) -> None:
    """Invoke an ``on_event`` callback with a copy of ``event``, ignoring errors."""
    if on_event is None:
        return
    try:
        on_event(dict(event))
    except Exception:
        logger.debug("on_event callback raised an exception", exc_info=True)


def _save_temp_wav(pcm16_bytes: bytes, sample_rate: int) -> str:
    """Write mono 16-bit PCM to a new temp WAV file under ``<temp>/tubu_voice``.

    Returns the absolute file path. The caller owns the file and should delete
    it when done.
    """
    out_dir = Path(tempfile.gettempdir()) / "tubu_voice"
    out_dir.mkdir(parents=True, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix="utterance_", suffix=".wav", dir=str(out_dir))
    os.close(fd)
    try:
        with wave.open(path, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(SAMPLE_WIDTH)
            wav_file.setframerate(int(sample_rate))
            wav_file.writeframes(pcm16_bytes)
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return path


def record_utterance(
    max_seconds: float = 15.0,
    silence_sec: float = 0.9,
    start_timeout: float = 12.0,
    preroll_sec: float = 0.3,
    on_event: Optional[Callable[[dict[str, Any]], Any]] = None,
) -> str:
    """Record one spoken utterance from the microphone and save it as a WAV file.

    Blocks until speech starts and then stops (the caller should run this in a
    worker thread). Audio is captured at 16 kHz mono int16 in 30 ms blocks and
    analysed with an adaptive noise-floor RMS voice activity detector:

    * Up to ``preroll_sec`` of audio before speech onset is kept.
    * Speech onset requires a couple of consecutive loud frames; once detected,
      ``on_event({"type": "speech_start"})`` is called.
    * Recording ends after ``silence_sec`` of silence following speech, or when
      ``max_seconds`` of audio have been captured, whichever comes first.
    * Leading silence is trimmed to the pre-roll; trailing silence is trimmed
      to roughly 0.25 s after the last voiced frame.
    * ``on_event({"type": "speech_end"})`` is called once the WAV is saved.

    Args:
        max_seconds: Hard cap on the captured utterance length in seconds.
        silence_sec: Silence duration that ends the utterance once speech began.
        start_timeout: Seconds to wait for speech to begin.
        preroll_sec: Seconds of audio kept from before speech onset.
        on_event: Optional callback receiving event dicts (see above). Exceptions
            raised by it are swallowed.

    Returns:
        Path to the saved 16 kHz mono 16-bit WAV file (in the system temp folder,
        under ``tubu_voice/``). The caller owns the file and may delete it.

    Raises:
        TimeoutError: No speech was detected within ``start_timeout`` seconds.
        RuntimeError: No microphone is available or the input stream failed
            (messages for missing/unopenable devices start with "no microphone").
        ValueError / TypeError: Invalid arguments.
    """
    max_seconds = float(max_seconds)
    silence_sec = float(silence_sec)
    start_timeout = float(start_timeout)
    preroll_sec = float(preroll_sec)
    if not math.isfinite(max_seconds) or max_seconds <= 0:
        raise ValueError("max_seconds must be a positive number")
    if not math.isfinite(silence_sec) or silence_sec < 0:
        raise ValueError("silence_sec must be >= 0")
    if not math.isfinite(start_timeout) or start_timeout < 0:
        raise ValueError("start_timeout must be >= 0")
    if not math.isfinite(preroll_sec) or preroll_sec < 0:
        raise ValueError("preroll_sec must be >= 0")
    if on_event is not None and not callable(on_event):
        raise TypeError("on_event must be callable or None")

    block_sec = MIC_FRAME_SAMPLES / float(MIC_SAMPLE_RATE)
    pre_frames = int(round(preroll_sec / block_sec))
    history_len = max(1, pre_frames, MIC_ONSET_FRAMES)
    max_wait_frames = int(math.ceil(start_timeout / block_sec)) if start_timeout > 0 else 0
    max_speech_frames = max(1, int(math.ceil(max_seconds / block_sec)))
    silence_frames_limit = max(1, int(math.ceil(silence_sec / block_sec)))
    tail_keep_frames = max(0, int(round(MIC_TAIL_PAD_SEC / block_sec)))

    stream = _open_input_stream()  # raises RuntimeError("no microphone ...") if unavailable
    history: deque[np.ndarray] = deque(maxlen=history_len)
    noise_floor = VAD_INITIAL_NOISE_FLOOR
    in_speech = False
    speech_frames: list[np.ndarray] = []
    onset_streak = 0
    last_active_idx = -1
    silence_run = 0
    waited_frames = 0
    timed_out = False

    try:
        try:
            stream.start()
        except Exception as exc:
            raise RuntimeError(f"no microphone (could not start input stream: {exc})") from exc
        while True:
            frame = _read_block(stream, MIC_FRAME_SAMPLES)
            if frame is None:
                break  # stream ended (only expected with test doubles)
            rms = _frame_rms(frame)
            if not in_speech:
                history.append(frame)
                waited_frames += 1
                start_thresh = max(VAD_START_MIN_RMS, noise_floor * VAD_START_NOISE_MULT)
                if rms >= start_thresh:
                    onset_streak += 1
                else:
                    onset_streak = 0
                    noise_floor = _adapt_noise_floor(noise_floor, rms)
                if onset_streak >= MIC_ONSET_FRAMES:
                    in_speech = True
                    speech_frames = list(history)
                    last_active_idx = len(speech_frames) - 1
                    silence_run = 0
                    _emit(on_event, {"type": "speech_start"})
                elif waited_frames >= max_wait_frames:
                    timed_out = True
                    break
            else:
                speech_frames.append(frame)
                keep_thresh = max(VAD_KEEP_MIN_RMS, noise_floor * VAD_KEEP_NOISE_MULT)
                if rms >= keep_thresh:
                    last_active_idx = len(speech_frames) - 1
                    silence_run = 0
                else:
                    silence_run += 1
                    noise_floor = _adapt_noise_floor(noise_floor, rms)
                if silence_run >= silence_frames_limit or len(speech_frames) >= max_speech_frames:
                    break
    finally:
        _close_stream(stream)

    if not in_speech:
        if timed_out:
            raise TimeoutError(f"no speech detected within {start_timeout:.1f} seconds")
        raise RuntimeError("no microphone (audio input ended before any speech was detected)")

    keep_frames = min(len(speech_frames), last_active_idx + 1 + tail_keep_frames, max_speech_frames)
    keep_frames = max(keep_frames, min(last_active_idx + 1, max_speech_frames))
    audio = np.concatenate(speech_frames[:keep_frames]).astype("<i2", copy=False)
    wav_path = _save_temp_wav(audio.tobytes(), MIC_SAMPLE_RATE)
    _emit(on_event, {"type": "speech_end"})
    return wav_path


# --------------------------------------------------------------------------- #
# Lifecycle
# --------------------------------------------------------------------------- #


def warmup() -> None:
    """Preload the TTS voice and the STT model so the first real request is fast.

    Also runs one tiny synthesis to warm up ONNX Runtime kernels/allocations.
    For best results call this once in a background thread at app startup.
    Raises ``FileNotFoundError`` / ``RuntimeError`` if models cannot be loaded.
    """
    _get_tts()
    try:
        _synthesize_pcm16("Hi.")
    except Exception:
        logger.debug("TTS warmup synthesis failed", exc_info=True)
    _get_stt_model()
