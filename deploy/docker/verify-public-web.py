"""No-account public search/read probe, using only a synthetic public query."""

import asyncio
import json
import os
import time

from xdsh.core.public_web import PublicWebClient


async def main() -> None:
    client = PublicWebClient(proxy=os.environ.get('XDSH_TELEGRAM_PROXY_URL'))
    start = time.monotonic()
    sources = await client.search('Python official documentation')
    official = next((row for row in sources if row['url'].startswith(
        ('https://www.python.org/', 'https://docs.python.org/'))), None)
    if official is None:
        raise SystemExit('No official Python source in real search results')
    searched = time.monotonic()
    document = await client.fetch(official['url'])
    print(json.dumps({'search_sources': len(sources), 'official_source': official['url'],
                      'search_seconds': round(searched - start, 3),
                      'read_seconds': round(time.monotonic() - searched, 3),
                      'read_characters': len(document.text),
                      'python_present': 'Python' in document.text}))
    if 'Python' not in document.text:
        raise SystemExit('Source page content verification failed')


if __name__ == '__main__':
    asyncio.run(main())
