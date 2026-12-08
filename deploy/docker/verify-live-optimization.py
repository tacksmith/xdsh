"""Read-only live installation check; never emits credentials or user content."""

import hashlib
import inspect
import json
import os
from pathlib import Path

from xdsh.telegram import api, provider_setup, service, sessions
from xdsh.telegram.state import TelegramState

EXPECTED = {
    "service": "cdbf928cb374529f110071a62aacd4b8fc272c9a42229b0ded9daec7b2f1192d",
    "api": "a4d75a2a4892749eaee9f1cda9cbbe79408d5dd5a5e19d0f158c438063ef4da2",
    "sessions": "9095f6873c77bf1bc3ac8b90a7e48bdc1af408af44d6544a15894a11c4198999",
    "provider_setup": "6a17b1ae4fff265a9158062acdaf7d12f3746a7f5bce8abe819b48c1ad82855b",
}


def main() -> None:
    matches = {
        module.__name__.rsplit(".", 1)[-1]: hashlib.sha256(
            Path(module.__file__).read_bytes(),
        ).hexdigest() == EXPECTED[module.__name__.rsplit(".", 1)[-1]]
        for module in (service, api, sessions, provider_setup)
    }
    clock = {
        key: os.environ.get(key)
        for key in ("XDSH_TELEGRAM_PROGRESS_INTERVAL_SECONDS",
                    "XDSH_TELEGRAM_PROGRESS_HEARTBEAT_SECONDS")
    }
    parameters = inspect.signature(sessions.TelegramSessionRegistry).parameters
    capacity = parameters["max_sessions"].default
    age = TelegramState(Path("/state")).heartbeat_age()
    passed = all(matches.values()) and capacity == 500 and all(v == "1" for v in clock.values())
    passed = passed and age is not None and age < 60
    print(json.dumps({"passed": passed, "code_matches": matches,
                      "capacity": capacity, "clock": clock, "heartbeat_age": age}))
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
