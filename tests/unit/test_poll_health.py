from pathlib import Path

import pytest

from xdsh.ops.telegram_health import main
from xdsh.telegram.state import TelegramState


def test_live_process_cannot_hide_stale_polling(tmp_path: Path) -> None:
    state = TelegramState(tmp_path)
    state.prepare()
    state.touch_heartbeat()
    state.touch_poll_heartbeat(now=0)
    with pytest.raises(SystemExit, match='polling is stale'):
        main(['--state-root', str(tmp_path)])
    state.touch_poll_heartbeat()
    main(['--state-root', str(tmp_path)])
