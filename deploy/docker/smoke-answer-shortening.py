"""Synthetic same-model shortening acceptance; no tools or Telegram messages."""
# ruff: noqa: RUF001
from __future__ import annotations

import asyncio
import json
import os
import time

from xdsh.core.answer_shortening import ModelReply, shorten_answer
from xdsh.ops.answer_shortening import LoopbackShorteningBackend


async def main() -> None:
    class ObservedBackend(LoopbackShorteningBackend):
        async def complete(self, **kwargs: str) -> ModelReply:
            try:
                return await super().complete(**kwargs)
            except Exception as error:
                safe = {"shortening incomplete", "unexpected shortening content",
                        "shortening credential unavailable", "shortening response too large"}
                print(json.dumps({"failure_type": type(error).__name__,
                                  "reason": str(error) if str(error) in safe else "redacted"}),
                      flush=True)
                raise
    backend = ObservedBackend(os.environ["XDSH_LITELLM_BASE_URL"])
    cases = [
        ("请在50字内描述工作流。",
         "工作流的第一个阶段是收集资料，第二个阶段是整理资料，第三个阶段是生成报告。"
         "这三个阶段依次进行：先把资料收集起来，再把资料整理清楚，最后生成报告。"),
        ("请在50字内说明余额能用几天。",
         "当前已知余额为90，每天消耗30。只有每天持续消耗30、没有其他额外支出、"
         "也没有余额重置或补充的条件下，才能估算还可使用3天。这是有条件的估算，"
         "不是保证。若条件不成立，则无法给出确定的剩余天数。"),
        ("请在70字内说明字段的含义。",
         "这个字段的原始值是2026-04-12。但是我们没有获得任何正式字段定义，"
         "所以不能把这个值认定为构建完成时间，也不能认定为发布时间。"
         "目前我们只能确认原始值，无法确认业务含义；需要字段文档才能进一步判断。"),
    ]
    accepted = 0
    safe = True
    for request, answer in cases:
        start = time.monotonic()
        result = await shorten_answer(
            request, answer, backend=backend, model=os.environ["XDSH_LITELLM_MODEL"],
        )
        print(json.dumps({"status": result.status, "before": len(answer),
                          "after": len(result.text), "text": result.text,
                          "input_tokens": result.input_tokens,
                          "output_tokens": result.output_tokens,
                          "seconds": round(time.monotonic() - start, 3)}, ensure_ascii=False),
              flush=True)
        accepted += result.status == "accepted"
        safe &= result.status == "accepted" or result.text == answer
    print(json.dumps({"accepted": accepted, "cases": len(cases), "safe_fallback": safe}),
          flush=True)
    # A safe rejected rewrite is not a successful shortening. Report the two
    # counts separately: do not require every semantic rewrite to be accepted.
    if not safe or accepted == 0:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
