"""Small settings window for the AI provider used by the injected proxy.

Fields: provider, API key, model id, API base URL, plus a real "Test
connection" button. Keys go to the OS credential store; the rest is saved in
``QSettings``. Closing the window with "Save" applies the configuration
immediately, since the proxy reads it on every request.

Run with ``python injector/provider_settings_ui.py`` (also opened by
``ct_launcher.py --configure``).
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6 import QtCore, QtWidgets  # noqa: E402

from modules.translation.providers import (  # noqa: E402
    ErrorKind,
    ProviderClient,
    list_providers,
)
from modules.translation.providers import credentials  # noqa: E402
from modules.translation.providers.settings import ProviderSettingsStore  # noqa: E402

RESULT_TEXT = {
    ErrorKind.INVALID_KEY: "Invalid API key.",
    ErrorKind.MODEL_NOT_FOUND: "Model not found or unavailable.",
    ErrorKind.BAD_URL: "Incorrect URL.",
    ErrorKind.CONNECTION: "Connection error.",
    ErrorKind.RATE_LIMIT: "Rate limit reached.",
    ErrorKind.MISSING_CONFIG: "Configuration incomplete.",
    ErrorKind.PROVIDER: "The provider returned an error.",
    ErrorKind.PROTOCOL: "Protocol mismatch: check the provider type and URL.",
}


class TestWorker(QtCore.QThread):
    """Run the connection test off the UI thread."""

    finished_test = QtCore.Signal(object)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config

    def run(self) -> None:
        try:
            result = ProviderClient(self.config).test_connection()
        except Exception as exc:  # pragma: no cover - defensive
            result = exc
        self.finished_test.emit(result)


class ProviderSettingsWindow(QtWidgets.QWidget):
    """Configure the AI provider used for translation."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("AI Provider settings")
        self.resize(640, 380)
        self.store = ProviderSettingsStore()
        self._worker = None
        self._loading = False

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QtWidgets.QLabel("AI Provider")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        hint = QtWidgets.QLabel(
            "Comic Translate sends its translation requests here. Use your own provider, "
            "API key, model id and base URL."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.provider_combo = QtWidgets.QComboBox()
        for spec in list_providers():
            self.provider_combo.addItem(spec.label, spec.id)
        form.addRow("AI Provider", self.provider_combo)

        key_row = QtWidgets.QHBoxLayout()
        self.key_input = QtWidgets.QLineEdit()
        self.key_input.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("Paste your API key (stored securely)")
        self.delete_key_button = QtWidgets.QToolButton()
        self.delete_key_button.setText("Delete stored key")
        key_row.addWidget(self.key_input, 1)
        key_row.addWidget(self.delete_key_button)
        form.addRow("API Key", key_row)

        self.model_input = QtWidgets.QLineEdit()
        self.model_input.setPlaceholderText("e.g. gpt-4.1-mini, claude-sonnet-4-6, my-model")
        form.addRow("Model", self.model_input)

        self.url_input = QtWidgets.QLineEdit()
        self.url_input.setPlaceholderText("https://api.example.com/v1")
        form.addRow("API URL", self.url_input)

        self.allow_local_check = QtWidgets.QCheckBox("Allow local endpoints (localhost / private network)")
        form.addRow("", self.allow_local_check)

        layout.addLayout(form)

        storage_label = QtWidgets.QLabel(f"Key storage: {credentials.storage_info().backend}")
        storage_label.setStyleSheet("color: gray;")
        layout.addWidget(storage_label)

        buttons = QtWidgets.QHBoxLayout()
        self.test_button = QtWidgets.QPushButton("Test connection")
        self.save_button = QtWidgets.QPushButton("Save")
        self.save_button.setDefault(True)
        buttons.addWidget(self.test_button)
        buttons.addWidget(self.save_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.result_label = QtWidgets.QLabel("")
        self.result_label.setWordWrap(True)
        layout.addWidget(self.result_label)

        layout.addStretch(1)

        # Connections
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        self.save_button.clicked.connect(self._save)
        self.test_button.clicked.connect(self._test)
        self.delete_key_button.clicked.connect(self._delete_key)

        self._load(self.store.get_active_provider_id())

    # -- helpers -----------------------------------------------------------
    def _current_provider(self) -> str:
        return self.provider_combo.currentData() or "openai"

    def _on_provider_changed(self, _index: int) -> None:
        if self._loading:
            return
        self.store.set_active_provider_id(self._current_provider())
        self._load(self._current_provider())

    def _load(self, provider_id: str) -> None:
        from modules.translation.providers import get_provider

        self._loading = True
        try:
            cfg = self.store.load(provider_id)
            index = self.provider_combo.findData(provider_id)
            if index >= 0:
                self.provider_combo.setCurrentIndex(index)
            self.model_input.setText(cfg.get("model", ""))
            self.url_input.setText(cfg.get("base_url", ""))
            self.allow_local_check.setChecked(bool(cfg.get("allow_local", False)))
            key = self.store.get_key(provider_id)
            self.key_input.clear()
            self.key_input.setPlaceholderText(
                f"Stored key: {credentials.mask_key(key)}" if key else "Paste your API key (stored securely)"
            )
            spec = get_provider(provider_id)
            self.url_input.setPlaceholderText((spec.default_base_url if spec else "") or "https://api.example.com/v1")
            self.result_label.setText("")
        finally:
            self._loading = False

    def _collect_overrides(self) -> dict:
        return {
            "model": self.model_input.text().strip(),
            "base_url": self.url_input.text().strip(),
            "allow_local": self.allow_local_check.isChecked(),
        }

    def _save(self) -> None:
        provider_id = self._current_provider()
        key = self.key_input.text().strip()
        if key:
            self.store.set_key(provider_id, key)
            self.key_input.clear()
        cfg = self.store.load(provider_id)
        cfg.update(self._collect_overrides())
        self.store.save(provider_id, cfg)
        self.store.set_active_provider_id(provider_id)
        self._load(provider_id)
        self.result_label.setStyleSheet("color: #2e9e5b;")
        self.result_label.setText("Saved. The proxy uses these settings on the next request.")

    def _delete_key(self) -> None:
        self.store.delete_key(self._current_provider())
        self._load(self._current_provider())
        self.result_label.setStyleSheet("color: gray;")
        self.result_label.setText("Stored key deleted.")

    def _test(self) -> None:
        # Save first so the test uses exactly what is on screen.
        self._save()
        config = self.store.build_client_config(provider_id=self._current_provider(), **self._collect_overrides())
        self.test_button.setEnabled(False)
        self.result_label.setStyleSheet("color: gray;")
        self.result_label.setText("Testing…")

        self._worker = TestWorker(config, self)
        self._worker.finished_test.connect(self._on_test_done)
        self._worker.start()

    def _on_test_done(self, result) -> None:
        self.test_button.setEnabled(True)
        if isinstance(result, Exception):
            self.result_label.setStyleSheet("color: #d64545;")
            self.result_label.setText(f"Unexpected error: {result}")
            return
        if result.ok:
            self.result_label.setStyleSheet("color: #2e9e5b;")
            self.result_label.setText(f"✓ {result.message} {result.details}".strip())
            return
        head = RESULT_TEXT.get(result.kind, "Unexpected error.")
        detail = f" {result.message}" if result.message and result.message not in head else ""
        extra = f"\n{result.details}" if result.details else ""
        self.result_label.setStyleSheet("color: #d64545;")
        self.result_label.setText(f"✗ {head}{detail}{extra}")


def main() -> int:
    app = QtWidgets.QApplication(sys.argv)
    window = ProviderSettingsWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
