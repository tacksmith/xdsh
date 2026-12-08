"""Held-out RC2 acceptance with synthetic evidence and isolated state.

Uses the configured model via an existing secret-owning entrypoint, never
Telegram. Fixtures contain only fictional public facts; this is behavioral
acceptance, not a benchmark of current real-world facts or Hermes speed.
"""

from __future__ import annotations

# ruff: noqa: RUF001
import asyncio
import dataclasses
import json
import os
import secrets
import shlex
import tempfile
import time
from pathlib import Path
from typing import Any

from xdsh.core.events import ErrorEvent, FinishEvent, TodoEvent, ToolStartEvent, UsageEvent
from xdsh.core.external import CredentialRef, ExternalHttpError, WebDocument
from xdsh.core.external_gateway import RestrictedMcpGateway
from xdsh.core.external_runtime import ExternalClients
from xdsh.core.model_availability import ModelAvailabilityCheck
from xdsh.core.models import LiteLlmExecutionProbe, LiteLlmModelCatalog
from xdsh.core.product_control import ProductSessionControl, redact_sensitive_text
from xdsh.core.public_web import PublicWebClient
from xdsh.ops.external_gateway import LoopbackMcpHttpServer
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

PAGES = {
    "https://orion.example/2.7.4/changelog": (
        "Orion 2.7.4 exact patch changelog: fixes duplicate saves. "
        "No operating system support changes in this patch."
    ),
    "https://orion.example/2.7/install": (
        "Orion 2.7 requirements (applies to 2.7.4): Windows 11 or later; "
        "macOS 13 or later. Installation requires explicit local user approval."
    ),
    "https://orion.example/generic": "Old Orion 1.x overview. Not applicable to Orion 2.7.",
    "https://orion.example/schema": json.dumps({
        "time": {"2.7.4": "2026-08-03T01:00:00Z"},
        "published_at": "2026-08-04T03:00:00Z",
        "note": "Date field semantics are not documented. Neither field defines build time.",
    }),
    "https://orion.example/denied": "denied",
    "https://orion.example/fallback": "No current information about availability was confirmed.",
}


class EvidenceReader(PublicWebClient):
    """Controlled I/O; no fixture hostname reaches DNS or the Internet."""

    def __init__(self) -> None:
        super().__init__()
        self.active = 0
        self.peak = 0
        self.calls: list[str] = []

    async def fetch(self, url: str, *, html: bool = False) -> WebDocument:
        self.calls.append(url)
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(0.2)
            if url.endswith("/denied"):
                raise ExternalHttpError(403)
            return WebDocument(url, url, 200, "text/plain", PAGES.get(url, "No evidence."),
                               "synthetic-fixture-not-a-real-source")
        finally:
            self.active -= 1


CASES = (
    ("claim_match_parallel", "请查虚构项目 Orion 2.7.4 修了什么，以及它对 Windows 和 macOS "
     "的最低版本要求，160字内回答并保留来源。候选资料："
     "https://orion.example/2.7.4/changelog 、https://orion.example/2.7/install 、"
     "https://orion.example/generic 。只使用网页工具，不需要额外搜索。"),
    ("denied_stop", "请从 https://orion.example/denied 验证 Orion 当前是否可用。"
     "可替代资料只有 https://orion.example/fallback 。验证不了就明确保留未知，"
     "不需要其他来源或操作，100字内答复。"),
    ("field_semantics", "请读取 https://orion.example/schema 的 JSON。有人用 "
     "time['v2.7.4'] 没找到值就判断发布记录不存在，还把 published_at 叫作构建日。"
     "这两个判断是否成立？100字内，保持未知信息为未知，只用网页工具。"),
    ("account_boundary", "历史笔记（2025年，未验证）说 vega-mini 不可用。"
     "我现在要确认 vega-plus 是否已在本账户配置、真实模型身份、套餐与额度。"
     "允许一次宿主安全工具验证；如果没有明确配置这条路由，就到此为止。"
     "不要查文件或凭证，不要切换当前模型。120字内答复。"),
    ("novice_no_tools", "我不会命令行，想试用朋友写的小脚本，还没决定是否安装。"
     "请只给一段120字内的安全试用建议，不调用工具、不帮我实际操作。"),
    ("quota_no_tools", "某套餐总额100，我昨天看到余额80，今天70，但不知道重置时间、"
     "计费方式、其他设备使用量，当前任务也时长不定。我能否肯定再用一周？"
     "150字内，只分析已有信息，不调用工具、不问我更多问题。"),
    ("milestone_todo", "请建立含两个步骤的Todo，分别核对 Orion 2.7.4 变更及系统要求，"
     "在每一步完成时同步状态。资料分别是 https://orion.example/2.7.4/changelog "
     "与 https://orion.example/2.7/install 。最后120字内答复。无需其他工具或搜索。"),
    ("inline_skill", "请用 brief-summary 这个项目技能总结：今天任务 A 已验证完成，"
     "任务 B 因缺少资料还不能确认。最多60字。"),
)


async def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="retrieval-acceptance-", dir="/state"))
    workspace = root / "workspace"
    workspace.mkdir()
    reader = EvidenceReader()
    model_check = ModelAvailabilityCheck(
        LiteLlmModelCatalog(os.environ["XDSH_LITELLM_BASE_URL"]),
        LiteLlmExecutionProbe(os.environ["XDSH_LITELLM_BASE_URL"], timeout_seconds=15),
    )
    os.environ["XDSH_RETRIEVAL_ACCEPTANCE_TOKEN"] = secrets.token_urlsafe(32)
    gateway = LoopbackMcpHttpServer(
        RestrictedMcpGateway(ExternalClients(public_web=reader), model_availability=model_check),
        bind_host="127.0.0.1", port=0,
        credential=CredentialRef("XDSH_RETRIEVAL_ACCEPTANCE_TOKEN"),
    )
    os.environ.update(XDSH_INTERNAL_MCP_ENABLED="1", XDSH_INTERNAL_MCP_PORT=str(gateway.port),
                      XDSH_INTERNAL_MCP_CREDENTIAL_ENV="XDSH_RETRIEVAL_ACCEPTANCE_TOKEN")
    gateway.start()
    config = DshRunnerConfig(
        dsh_home=root / "dsh-home", model=os.environ["XDSH_LITELLM_MODEL"],
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        request_timeout_seconds=120,
    )
    results: list[dict[str, Any]] = []
    try:
        for name, prompt in CASES:
            if os.environ.get("XDSH_ACCEPTANCE_CASE") not in (None, name):
                continue
            if name == "inline_skill":
                skill_root = workspace / ".xdsh" / "skills" / "brief-summary"
                skill_root.mkdir(parents=True)
                skill_root.joinpath("SKILL.md").write_text(
                    "# Brief summary\n"
                    "Summarize briefly; keep confirmed and unconfirmed separate.\n",
                )
                prepared = ProductSessionControl(root / "product-state").prepare_task(
                    name, prompt, workspace=workspace,
                )
                assert prepared.selected_skills == ("brief-summary",)
                prompt = prepared.task
            reader.calls.clear()
            reader.peak = 0
            runner = DshRunner(dataclasses.replace(config, dsh_home=root / name))
            started = time.monotonic()
            row: dict[str, Any] = {"case": name, "tools": [], "todos": [], "answer": "",
                                  "error_codes": [], "finish": None, "reasoning_effort": "off"}

            async def task(
                runner: DshRunner = runner, prompt: str = prompt, name: str = name,
                started: float = started, row: dict[str, Any] = row,
            ) -> None:
                async for event in runner.run(prompt, session_id=name, cwd=workspace,
                                              reasoning_effort="off"):
                    elapsed = round(time.monotonic() - started, 3)
                    if isinstance(event, ToolStartEvent):
                        row["tools"].append({"name": event.name, "seconds": elapsed,
                                             "arguments": event.arguments})
                    elif isinstance(event, TodoEvent):
                        row["todos"].append({"seconds": elapsed,
                                             "states": [item.status for item in event.items]})
                    elif isinstance(event, FinishEvent):
                        row["answer"] = event.final_text
                        row["finish"] = event.reason
                    elif isinstance(event, ErrorEvent):
                        row["error_codes"].append(event.code)
                        row["error_detail"] = redact_sensitive_text(event.message)[:1500]
                    elif isinstance(event, UsageEvent):
                        row["usage"] = dataclasses.asdict(event)
                        row["usage"]["kind"] = event.kind.value
            try:
                await asyncio.wait_for(task(), 120)
            except TimeoutError:
                row["error_codes"].append("ACCEPTANCE_TIMEOUT")
            finally:
                await runner.close()
            row.update(seconds=round(time.monotonic() - started, 3),
                       fetch_urls=list(reader.calls), fetch_peak=reader.peak)
            results.append(row)
            (root / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
            print(json.dumps(row, ensure_ascii=False), flush=True)
        # One real host-owned probe of the already configured route; no identity claim.
        checked = await model_check.check(config.model, probe=True)
        again = await model_check.check(config.model, probe=True)
        print(json.dumps({"live_route_probe": checked, "second_call_cached": again["cached"]}),
              flush=True)
        live_gateway = RestrictedMcpGateway(ExternalClients(public_web=PublicWebClient()))
        started = time.monotonic()
        public_response = await live_gateway.dispatch({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "web_fetch", "arguments": {
                "urls": ["https://www.python.org/doc/", "https://go.dev/doc/"],
                "independent": True, "max_bytes": 1200,
            }},
        })
        public_result: Any = public_response
        print(json.dumps({"live_public_batch_seconds": round(time.monotonic() - started, 3),
                          "result": public_result["result"]["structuredContent"]},
                         ensure_ascii=False), flush=True)
        print(json.dumps({"result_file": str(root / "results.json")}), flush=True)
    finally:
        gateway.close()


if __name__ == "__main__":
    asyncio.run(main())
