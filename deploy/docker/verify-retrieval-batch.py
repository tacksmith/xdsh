"""Offline installed-image check, without tokens, network or user state."""
from __future__ import annotations

import asyncio

from xdsh.core.answer_contract import format_answer
from xdsh.core.external_gateway import RestrictedMcpGateway
from xdsh.core.external_runtime import build_external_clients, external_config_from_env
from xdsh.core.public_web import PublicWebClient
from xdsh.core.task_contract import retrieval_context
from xdsh.telegram.render import ProgressRenderer


async def main() -> None:
    active = peak = 0
    calls: list[str] = []

    async def search(self: PublicWebClient, query: str) -> list[dict[str, str]]:
        nonlocal active, peak
        calls.append(query)
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.01)
            return [{'url': 'https://example.com/' + query, 'title': query}]
        finally:
            active -= 1

    PublicWebClient.search = search
    gateway = RestrictedMcpGateway(build_external_clients(
        external_config_from_env({'XDSH_PUBLIC_WEB_ENABLED': '1'}),
    ))
    response = await gateway.dispatch({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
        'params': {'name': 'web_search', 'arguments': {
            'queries': [{'query': q} for q in ['official', 'plan', 'release', 'official']],
            'independent': True,
        }}})
    assert response and 'result' in response, response
    assert peak == 2 and calls == ['official', 'plan', 'release']
    response = await gateway.dispatch({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
        'params': {'name': 'web_search', 'arguments': {
            'queries': [{'query': 'a', 'headers': {}}], 'independent': True,
        }}})
    assert response and response['error']['code'] == -32602
    assert len(calls) == 3
    for query in ('请查下套餐支持什么模型', '請核實套餐模型', 'Verify plan availability'):
        policy = retrieval_context(query)
        assert policy and 'independent=true' in policy
    answer = '**Result:** Unknown.\n**Evidence:** Incomplete.'
    assert '\n\n**Evidence' in format_answer('Summarize', answer)
    assert format_answer('verbatim', answer) == answer
    for language in ('en', 'zh-CN', 'zh-TW'):
        progress = ProgressRenderer(language=language)
        progress.recent_output = ['Evidence obtained.']
        assert '\n\n💬' in (progress.render(final=False, elapsed_seconds=1) or '')
    print('PASS: batch replay; peak=2; dedupe; closed schema; intent gate; block spacing')


if __name__ == '__main__':
    asyncio.run(main())
