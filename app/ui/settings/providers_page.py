"""Settings page for the AI providers (API-based models).

One provider is edited at a time:

* AI provider (from the extensible registry);
* API key (OS credential store, never QSettings);
* model identifier, typed freely;
* API base URL: required, editable, pre-filled with the provider default;
* "Test connection", which really calls the API in a background thread.

Values are saved when a field loses focus or when Save is pressed, so the
translation engine always sees the latest configuration.
"""

from __future__ import annotations

import logging

from PySide6 import QtCore, QtWidgets

from ...thread_worker import GenericWorker
from ..dayu_widgets.check_box import MCheckBox
from ..dayu_widgets.label import MLabel
from ..dayu_widgets.line_edit import MLineEdit
from ..dayu_widgets.push_button import MPushButton
from ..dayu_widgets.spin_box import MSpinBox
from .utils import set_label_width

from modules.translation.providers import ErrorKind, ProviderClient, list_providers

logger = logging.getLogger(__name__)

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


class ProvidersPage(QtWidgets.QWidget):
    """Editor for the active AI provider."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        self._store = None
        self._pool = QtCore.QThreadPool.globalInstance()
        self._test_worker = None

        self._build_ui()
        self._load_provider(self._store_obj().get_active_provider_id())

    # -- construction ------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        layout.addWidget(MLabel(self.tr("AI Providers")).h3())

        info = MLabel(self.tr(
            "Choose the provider used for translation, then your API key, model and API URL. "
            "The key is stored in your system credential store, never in the settings file or the logs."
        )).secondary()
        info.setWordWrap(True)
        layout.addWidget(info)

        # Provider
        provider_row = QtWidgets.QHBoxLayout()
        provider_row.addWidget(MLabel(self.tr("AI Provider")).strong())
        self.provider_combo = QtWidgets.QComboBox()
        self.provider_combo.setMinimumWidth(260)
        for spec in list_providers():
            self.provider_combo.addItem(self.tr(spec.label), spec.id)
        provider_row.addWidget(self.provider_combo)
        provider_row.addStretch()
        layout.addLayout(provider_row)

        # Key
        self.api_key_input = MLineEdit()
        self.api_key_input.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.api_key_input.setFixedWidth(420)
        prefix = MLabel(self.tr("API Key")).border()
        set_label_width(prefix)
        prefix.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.api_key_input.set_prefix_widget(prefix)
        layout.addWidget(self.api_key_input)

        key_row = QtWidgets.QHBoxLayout()
        self.delete_key_button = MPushButton(self.tr("Delete stored key")).small()
        self.key_status_label = MLabel("").secondary()
        key_row.addWidget(self.delete_key_button)
        key_row.addWidget(self.key_status_label)
        key_row.addStretch()
        layout.addLayout(key_row)

        # Model
        self.model_input = MLineEdit()
        self.model_input.setFixedWidth(420)
        model_prefix = MLabel(self.tr("Model")).border()
        set_label_width(model_prefix)
        model_prefix.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.model_input.set_prefix_widget(model_prefix)
        layout.addWidget(self.model_input)

        # URL
        self.base_url_input = MLineEdit()
        self.base_url_input.setFixedWidth(520)
        url_prefix = MLabel(self.tr("API URL")).border()
        set_label_width(url_prefix)
        url_prefix.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.base_url_input.set_prefix_widget(url_prefix)
        layout.addWidget(self.base_url_input)

        hint = MLabel(self.tr(
            "Required. Pre-filled with the provider default; change it for any "
            "OpenAI- or Anthropic-compatible service."
        )).secondary()
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # Options
        options = QtWidgets.QHBoxLayout()
        self.allow_local_checkbox = MCheckBox(self.tr("Allow local endpoints"))
        self.allow_local_checkbox.setToolTip(self.tr(
            "Accept http://localhost or private network URLs. Only enable this if you trust the server."
        ))
        options.addWidget(self.allow_local_checkbox)
        options.addWidget(MLabel(self.tr("Blocks per request")).secondary())
        self.blocks_spin = MSpinBox().small()
        self.blocks_spin.setRange(1, 200)
        self.blocks_spin.setFixedWidth(80)
        options.addWidget(self.blocks_spin)
        options.addStretch()
        layout.addLayout(options)

        # Actions
        actions = QtWidgets.QHBoxLayout()
        self.test_button = MPushButton(self.tr("Test connection")).primary()
        self.test_button.setFixedWidth(180)
        self.save_button = MPushButton(self.tr("Save"))
        self.save_button.setFixedWidth(120)
        actions.addWidget(self.test_button)
        actions.addWidget(self.save_button)
        self.test_result_label = MLabel("").secondary()
        self.test_result_label.setWordWrap(True)
        actions.addWidget(self.test_result_label, 1)
        layout.addLayout(actions)

        self.storage_label = MLabel("").secondary()
        layout.addWidget(self.storage_label)
        layout.addStretch(1)

        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        self.save_button.clicked.connect(self._save)
        self.model_input.editingFinished.connect(self._save)
        self.base_url_input.editingFinished.connect(self._save)
        self.allow_local_checkbox.toggled.connect(self._save)
        self.blocks_spin.valueChanged.connect(self._save)
        self.delete_key_button.clicked.connect(self._delete_key)
        self.test_button.clicked.connect(self._test_connection)

    # -- persistence -------------------------------------------------------
    def _store_obj(self):
        if self._store is None:
            from modules.translation.providers.settings import ProviderSettingsStore

            self._store = ProviderSettingsStore()
        return self._store

    def _current_provider_id(self) -> str:
        return self.provider_combo.currentData() or "openai"

    def _on_provider_changed(self, _index: int) -> None:
        if self._loading:
            return
        self._store_obj().set_active_provider_id(self._current_provider_id())
        self._load_provider(self._current_provider_id())

    def _load_provider(self, provider_id: str) -> None:
        from modules.translation.providers import credentials, get_provider

        self._loading = True
        try:
            store = self._store_obj()
            cfg = store.load(provider_id)
            index = self.provider_combo.findData(provider_id)
            if index >= 0:
                self.provider_combo.setCurrentIndex(index)
            self.model_input.setText(cfg.get("model", ""))
            self.base_url_input.setText(cfg.get("base_url", ""))
            self.allow_local_checkbox.setChecked(bool(cfg.get("allow_local", False)))
            self.blocks_spin.setValue(int(cfg.get("max_blocks_per_request") or 30))
            key = cfg.get("api_key", "")
            self.api_key_input.clear()
            self.api_key_input.setPlaceholderText(
                f"{self.tr('Stored key:')} {credentials.mask_key(key)}" if key else self.tr("Paste your API key")
            )
            spec = get_provider(provider_id)
            self.base_url_input.setPlaceholderText((spec.default_base_url if spec else "") or "https://...")
            self.test_result_label.setText("")
        finally:
            self._loading = False
        self._refresh_key_status()

    def _refresh_key_status(self) -> None:
        from modules.translation.providers import credentials

        info = credentials.storage_info()
        self.storage_label.setText(self.tr("Key storage:") + f" {info.backend}")
        self.storage_label.setStyleSheet("" if info.secure else "color: #d9822b;")
        key = self._store_obj().get_key(self._current_provider_id())
        self.key_status_label.setText(
            (self.tr("Saved:") + f" {credentials.mask_key(key)}") if key else self.tr("No key saved")
        )

    def _save(self, *_args) -> None:
        if self._loading:
            return
        store = self._store_obj()
        provider_id = self._current_provider_id()
        key = self.api_key_input.text().strip()
        if key:
            store.set_key(provider_id, key)
            self.api_key_input.clear()
        cfg = store.load(provider_id)
        cfg.update({
            "model": self.model_input.text().strip(),
            "base_url": self.base_url_input.text().strip(),
            "allow_local": self.allow_local_checkbox.isChecked(),
            "max_blocks_per_request": int(self.blocks_spin.value()),
        })
        store.save(provider_id, cfg)
        store.set_active_provider_id(provider_id)
        self._refresh_key_status()

    def _delete_key(self) -> None:
        self._store_obj().delete_key(self._current_provider_id())
        self._refresh_key_status()

    # -- connection test ---------------------------------------------------
    def _test_connection(self) -> None:
        # Test what is on screen, without saving it first.
        config = self._store_obj().build_client_config(
            provider_id=self._current_provider_id(),
            model=self.model_input.text().strip(),
            base_url=self.base_url_input.text().strip(),
            allow_local=self.allow_local_checkbox.isChecked(),
            api_key=self.api_key_input.text().strip() or self._store_obj().get_key(self._current_provider_id()),
        )
        self.test_button.setEnabled(False)
        self.test_result_label.setStyleSheet("color: #9a9a9a;")
        self.test_result_label.setText(self.tr("Testing…"))

        worker = GenericWorker(lambda: ProviderClient(config).test_connection())
        worker.signals.result.connect(self._on_test_result)
        worker.signals.error.connect(self._on_test_error)
        worker.signals.finished.connect(lambda: self.test_button.setEnabled(True))
        self._test_worker = worker
        self._pool.start(worker)

    def _on_test_result(self, result) -> None:
        if result.ok:
            self.test_result_label.setStyleSheet("color: #2e9e5b;")
            self.test_result_label.setText(f"✓ {result.message} {result.details}".strip())
            return
        head = RESULT_TEXT.get(result.kind, "Unexpected error.")
        extra = f" {result.details}" if result.details else ""
        self.test_result_label.setStyleSheet("color: #d64545;")
        self.test_result_label.setText(f"✗ {self.tr(head)}{extra}")

    def _on_test_error(self, info) -> None:
        exctype, value, _tb = info
        logger.error("Connection test crashed: %s: %s", exctype.__name__, value)
        self.test_result_label.setStyleSheet("color: #d64545;")
        self.test_result_label.setText(f"✗ {value}")
