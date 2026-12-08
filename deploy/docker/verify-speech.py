"""Synthetic-only local STT check; never print audio, credentials or transcript."""

import asyncio
import json
import time
from pathlib import Path

from xdsh.core.speech import HttpTranscriber, speech_endpoints_from_env


async def main() -> None:
    audio = Path('/workspace/stt-synthetic-verified.wav').read_bytes()
    if len(audio) < 1000:
        raise SystemExit('Synthetic fixture has no audio frames')
    endpoint = speech_endpoints_from_env()['local']
    results = []
    for _ in range(2):
        start = time.monotonic()
        text = await asyncio.wait_for(HttpTranscriber().transcribe(audio, endpoint), 260)
        matched = ('语音' in text and '测试' in text) or ('語音' in text and '測試' in text)
        results.append({'seconds': round(time.monotonic() - start, 3),
                        'characters': len(text), 'recognized': matched})
        if not matched:
            raise SystemExit('Synthetic recognition mismatch; transcript withheld')
    print(json.dumps({'local_stt': results}))


if __name__ == '__main__':
    asyncio.run(main())
