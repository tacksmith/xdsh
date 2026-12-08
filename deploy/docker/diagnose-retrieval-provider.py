"""One isolated gateway's redacted error shape; never used by a running service."""

import json
import os
import runpy
import sys

from xdsh.core.product_control import redact_sensitive_text
from xdsh.ops.model_gateway import LiteLlmMessagesBackend

original_init = LiteLlmMessagesBackend.__init__


def diagnostic_init(self):
    original_init(self)
    original = self._sdk.anthropic.messages.acreate

    async def traced(**kwargs):
        try:
            return await original(**kwargs)
        except Exception as error:
            text = str(error)
            for name, value in os.environ.items():
                if value and len(value) > 6 and any(
                    marker in name.upper() for marker in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')
                ):
                    text = text.replace(value, '[REDACTED]')
            print(json.dumps({'diagnostic': 'isolated-request-only',
                              'max_tokens': kwargs.get('max_tokens'),
                              'thinking': kwargs.get('thinking'),
                              'error_type': type(error).__name__,
                              'reason': redact_sensitive_text(text)[:1800]}), flush=True)
            raise
    self._sdk.anthropic.messages.acreate = traced


LiteLlmMessagesBackend.__init__ = diagnostic_init
sys.argv = ['/opt/xdsh/rc2-test-entry.py', *sys.argv[1:]]
runpy.run_path(sys.argv[0], run_name='__main__')
