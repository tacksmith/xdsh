"""Offline installed-image check; no credentials, network, or live state."""

import inspect
import json
import tempfile
from pathlib import Path

from xdsh.core.approval_i18n import validate_approval_catalog
from xdsh.core.error_i18n import validate_error_catalog
from xdsh.core.guard_i18n import validate_guard_catalog
from xdsh.core.i18n import language_codes, validate_catalogs
from xdsh.core.model_i18n import validate_model_catalog
from xdsh.core.provider_ui_i18n import validate_provider_ui
from xdsh.core.queue_i18n import validate_queue_catalog
from xdsh.core.session_i18n import validate_session_catalog
from xdsh.core.settings_i18n import validate_settings_catalog
from xdsh.telegram.api import TelegramBotApi
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.sessions import SessionRegistryError, TelegramSessionRegistry


def main() -> None:
    for check in (
        validate_catalogs, validate_approval_catalog, validate_error_catalog,
        validate_model_catalog, validate_queue_catalog, validate_session_catalog,
        validate_settings_catalog,
        validate_guard_catalog, validate_provider_ui,
    ):
        check()
    with tempfile.TemporaryDirectory(prefix="xdsh-capacity-") as directory:
        root = Path(directory)
        registry = TelegramSessionRegistry(root, default_model="test-model")
        registry.current(42)
        for index in range(499):
            registry.create(42, f"test-{index}")
        reloaded = TelegramSessionRegistry(root, default_model="test-model")
        assert len(reloaded.list_sessions(42)) == 500
        assert len(reloaded.list_sessions(43)) == 1
        try:
            registry.create(42, "over-capacity")
        except SessionRegistryError as error:
            assert error.code == "limit" and error.limit == 500
        else:
            raise AssertionError("session capacity was not enforced")
    fields = TelegramConfig.__dataclass_fields__
    assert "reply_markup" in inspect.signature(TelegramBotApi.edit_message).parameters
    assert fields["progress_update_seconds"].default == 1.0
    assert fields["progress_heartbeat_seconds"].default == 1.0
    print(json.dumps({"passed": True, "sessions": 500,
                      "locales": len(language_codes()), "default_clock_seconds": 1,
                      "selector_edit_markup": True}))


if __name__ == "__main__":
    main()
