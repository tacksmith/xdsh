"""Installed, network-free retrieval/delivery regression without production state."""
from __future__ import annotations

import asyncio
import tempfile
import time
from pathlib import Path

from xdsh.core.delivery import DeliveryMessage, DurableDeliveryLedger
from xdsh.core.public_web import PublicWebClient
from xdsh.telegram.service import TelegramService


class Reader(PublicWebClient):
    async def search(self, query: str) -> list[dict[str, str]]:
        return [{'url': 'https://example.com/geology', 'title': 'Volcano',
                 'snippet': 'Geology, not model documentation.'}]


async def main() -> None:
    result = await Reader().search_many(['model-v4.1 plan', 'model-v4.1 release'], independent=True)
    assert result['quality']['duplicate_source_lists'] == 1
    assert result['quality']['queries_with_unmatched_identifiers'] == 2
    assert result['results'][1]['sources_from_query'] == 'model-v4.1 plan'
    assert result['results'][1]['sources'] == []
    started, release = asyncio.Event(), asyncio.Event()
    sent: list[str] = []

    class Api:
        async def send_message(self, chat: int, text: str) -> int:
            started.set()
            await release.wait()
            sent.append(text)
            return 123

    with tempfile.TemporaryDirectory() as root:
        ledger = DurableDeliveryLedger(Path(root) / 'ledger')
        turn = ledger.begin_direct(chat_id=42, session_key='main', session_id='test', prompt='test')
        ledger.finish(turn.id, outcome='completed', partial_text='answer',
                      messages=(DeliveryMessage('text', 'answer'),))
        service = object.__new__(TelegramService)
        service._delivery = ledger
        service._delivery_locks = {}
        service._delivery_retry_at = {}
        service._clock = time.monotonic
        service._api = Api()
        task = asyncio.create_task(service._deliver_pending(42))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        await asyncio.sleep(0)
        release.set()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert sent == ['answer']
        assert not ledger.reconcile().unknown_deliveries
        assert not ledger.pending_outbox(42)
    print('PASS: duplicate compaction; relevance feedback; cancelled-send acknowledgement retained')


if __name__ == '__main__':
    asyncio.run(main())
