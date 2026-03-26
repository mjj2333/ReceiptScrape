import json
import os
import sys
from pathlib import Path

APP_NAME = "Gmail Receipt Fetcher"
VERSION = "0.1.0"

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

def get_app_data_dir() -> Path:
    """Return platform-appropriate app data directory."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    app_dir = base / "GmailReceiptFetcher"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def get_default_download_dir() -> Path:
    """Return default download location."""
    dl = Path.home() / "Downloads" / "receipts"
    dl.mkdir(parents=True, exist_ok=True)
    return dl


class Settings:
    def __init__(self):
        self._path = get_app_data_dir() / "settings.json"
        self._data = {}
        self.load()

    def load(self):
        if self._path.exists():
            with open(self._path, "r") as f:
                self._data = json.load(f)

    def save(self):
        with open(self._path, "w") as f:
            json.dump(self._data, f, indent=2)

    @property
    def download_dir(self) -> Path:
        return Path(self._data.get("download_dir", str(get_default_download_dir())))

    @download_dir.setter
    def download_dir(self, value: Path):
        self._data["download_dir"] = str(value)
        self.save()

    @property
    def max_results(self) -> int:
        return self._data.get("max_results", 200)

    @max_results.setter
    def max_results(self, value: int):
        self._data["max_results"] = value
        self.save()
