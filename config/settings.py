import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from core.writing import MODES
from transcription.local import HINGLISH_AUTO

IS_PACKAGED = getattr(sys, "frozen", False)
PROFILE_NAME = "BoloBhai" if IS_PACKAGED else "Flow AI"
SETTINGS_PATH = Path(os.environ.get("LOCALAPPDATA", Path.home())) / PROFILE_NAME / "settings.json"
DEFAULT_SHORTCUT = "Ctrl+NumPad Minus"
SHORTCUTS = {
    DEFAULT_SHORTCUT: (0x11, 0x6D),
    "Ctrl+Shift+Space": (0x11, 0x10, 0x20),
    "Ctrl+Alt+Space": (0x11, 0x12, 0x20),
    "Ctrl+Shift+F9": (0x11, 0x10, 0x78),
}
CLEANUP_PROVIDERS = ("Built-in", "Ollama", "OpenAI")
DEVICES = {"CPU": "cpu", "NVIDIA GPU (CUDA)": "cuda"}
LANGUAGES = {"Automatic / Hinglish": HINGLISH_AUTO, "English": "en", "Hindi": "hi", "Italian": "it"}


@dataclass(frozen=True)
class Settings:
    model: str = "base"
    language: str = "Automatic / Hinglish"
    shortcut: str = DEFAULT_SHORTCUT
    mode: str = "Push to talk"
    timeout: int = 120
    device: str = "CPU"
    cuda_runtime: str = ""
    writing_mode: str = "Raw"
    ollama_model: str = ""
    cleanup_provider: str = "Ollama"
    custom_instructions: str = ""
    dictionary: str = ""
    microphone: str = ""
    app_modes: dict[str, str] = field(default_factory=dict)
    save_history: bool = False
    save_totals: bool = False

    @classmethod
    def load(cls, path=SETTINGS_PATH):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            result = cls(**data)
            if (
                result.shortcut in SHORTCUTS
                and result.language in LANGUAGES
                and result.device in DEVICES
                and isinstance(result.cuda_runtime, str)
                and result.writing_mode in MODES
                and result.cleanup_provider in CLEANUP_PROVIDERS
                and isinstance(result.microphone, str)
                and isinstance(result.app_modes, dict)
                and all(
                    isinstance(key, str) and value in MODES
                    for key, value in result.app_modes.items()
                )
                and isinstance(result.save_history, bool)
                and isinstance(result.save_totals, bool)
                and all(
                    isinstance(field, str)
                    for field in (
                        result.ollama_model,
                        result.custom_instructions,
                        result.dictionary,
                    )
                )
                and result.mode in ("Push to talk", "Toggle")
                and type(result.timeout) is int
                and 10 <= result.timeout <= 600
                and isinstance(result.model, str)
                and result.model.strip()
            ):
                return result
        except (OSError, ValueError, TypeError):
            pass
        if IS_PACKAGED:
            return cls(cleanup_provider="Built-in", writing_mode="Professional")
        return cls()

    def save(self, path=SETTINGS_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        pending = path.with_suffix(".tmp")
        pending.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        pending.replace(path)
