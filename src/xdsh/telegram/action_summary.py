"""Turn structured tool events into short, human operation summaries.

The live key-action card must answer "what did it do?", not replay a shell
command. Only small, purpose-revealing fragments (test targets, package names,
image/service names, file paths) are kept; credentials are redacted and long
values are clipped before they reach Telegram.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Mapping
from urllib.parse import urlsplit

from xdsh.core.events import ToolStartEvent
from xdsh.core.i18n import canonical_language
from xdsh.core.product_control import safe_outbound_text

_BASH_TOOLS = frozenset({"bash", "shell", "exec", "command", "terminal", "run"})
_WRITE_TOOLS = frozenset({"write", "create_file", "write_file"})
_EDIT_TOOLS = frozenset({"edit", "apply_patch", "patch", "replace"})
_READ_TOOLS = frozenset({"read", "view", "open_file"})
_LIST_TOOLS = frozenset({"list", "ls", "tree"})
_SEARCH_TOOLS = frozenset({"grep", "search", "code_search"})
_GLOB_TOOLS = frozenset({"glob", "find"})
_WEB_TOOLS = frozenset({"web_fetch", "web_search", "fetch", "browse"})
_TASK_TOOLS = frozenset({"task", "subagent", "agent"})


def _text(language: str, zh_tw: str, zh_cn: str, en: str) -> str:
    locale = canonical_language(language)
    if locale == "zh-TW":
        return zh_tw
    if locale == "zh-CN":
        return zh_cn
    return en


def _with_detail(
    language: str,
    zh_tw: str,
    zh_cn: str,
    en: str,
    detail: str,
) -> str:
    if not detail:
        suffix = ""
    elif detail[0] == "「":
        suffix = detail
    else:
        suffix = f" {detail}"
    return _text(language, zh_tw + suffix, zh_cn + suffix, en + suffix)


def _clip(value: object, limit: int = 90) -> str:
    if not isinstance(value, str):
        return ""
    normalized = " ".join(value.split())
    if not normalized:
        return ""
    return safe_outbound_text(normalized, max_chars=limit)


def _tokens(command: str) -> list[str]:
    try:
        return shlex.split(command, posix=True)
    except ValueError:
        return command.split()


def _non_flags(tokens: list[str]) -> list[str]:
    separators = {"&&", "||", ";", "|", ">", ">>", "<", "<<", "2>&1", "&"}
    return [
        token
        for token in tokens
        if token
        and not token.startswith("-")
        and token not in separators
    ]


def _first(tokens: list[str]) -> str:
    return tokens[0] if tokens else ""


def _argument_path(arguments: Mapping[str, object]) -> str:
    for key in ("path", "file_path", "notebook_path"):
        value = _clip(arguments.get(key), 120)
        if value:
            return value
    return ""


def _url_detail(value: object) -> str:
    if not isinstance(value, str):
        return ""
    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    detail = parsed.netloc + parsed.path.rstrip("/")
    return _clip(detail, 90)


def summarize_command(command: str, language: str = "zh-TW") -> str:
    """Summarize a shell invocation with its most relevant target."""

    tokens = _tokens(command)
    text = " ".join(tokens)
    lower = text.casefold()

    match = re.search(r"\b(pytest|py\.test|tox|nox|unittest)\b\s*(.*)", text)
    if match:
        target = " ".join(_non_flags(_tokens(match.group(2)))[:2])
        return _with_detail(language, "執行測試", "运行测试", "Run tests", target)

    match = re.search(
        r"\b(ruff|mypy|pyright|eslint|tsc|flake8|black|prettier)\b\s*(.*)",
        text,
    )
    if match:
        tool = match.group(1)
        target = " ".join(_non_flags(_tokens(match.group(2)))[:2])
        detail = f"{tool} {target}".strip()
        if tool in {"mypy", "pyright"}:
            return _with_detail(
                language, "執行類型檢查", "运行类型检查", "Run type checks", detail,
            )
        if tool in {"black", "prettier"}:
            return _with_detail(
                language, "執行格式檢查", "运行格式检查", "Run formatter", detail,
            )
        return _with_detail(
            language, "執行代碼檢查", "运行代码检查", "Run code checks", detail,
        )

    match = re.search(
        r"\b(npm|pnpm|yarn|bun)\s+(install|add|ci)\b\s*(.*)", text,
    )
    if match:
        args = [
            item
            for item in _non_flags(_tokens(match.group(3)))
            if item not in {".", "install", "add", "ci"}
        ]
        return _with_detail(
            language, "安裝依賴", "安装依赖", "Install dependencies",
            ", ".join(args[:4]),
        )

    match = re.search(r"\bpip3?\s+install\b\s*(.*)", text)
    if match:
        raw = _tokens(match.group(1))
        requirement = ""
        for index, item in enumerate(raw):
            if item in {"-r", "--requirement"} and index + 1 < len(raw):
                requirement = _clip(raw[index + 1], 80)
                break
        if requirement:
            return _with_detail(
                language, "安裝依賴", "安装依赖", "Install dependencies",
                f"({requirement})",
            )
        packages = [
            item for item in _non_flags(raw) if item != "."
        ]
        return _with_detail(
            language, "安裝依賴", "安装依赖", "Install dependencies",
            ", ".join(packages[:4]),
        )

    if re.search(r"\buv\s+sync\b", lower):
        return _text(language, "同步依賴", "同步依赖", "Sync dependencies")
    match = re.search(r"\buv\s+add\b\s*(.*)", text)
    if match:
        packages = _non_flags(_tokens(match.group(1)))
        return _with_detail(
            language, "添加依賴", "添加依赖", "Add dependencies",
            ", ".join(packages[:4]),
        )

    match = re.search(r"\bgit\s+(\w+)\b\s*(.*)", text)
    if match:
        subcommand = match.group(1).casefold()
        rest = match.group(2)
        git_index = next(
            (
                i for i, token in enumerate(tokens)
                if token.casefold() == "git" or token.casefold().endswith("/git")
            ),
            None,
        )
        rest_tokens = tokens[git_index + 2:] if git_index is not None else _tokens(rest)
        args = _non_flags(rest_tokens)
        if subcommand == "commit":
            detail = ""
            for flag in ("-m", "--message"):
                if flag in rest_tokens:
                    position = rest_tokens.index(flag)
                    if position + 1 < len(rest_tokens):
                        detail = _clip(rest_tokens[position + 1], 60)
                    break
            if detail:
                return _text(
                    language, f"提交代碼: {detail}", f"提交代码: {detail}",
                    f"Commit code: {detail}",
                )
            return _text(language, "提交代碼", "提交代码", "Commit code")
        if subcommand == "push":
            target = " ".join(args[:2])
            if target:
                return _text(
                    language, f"推送代碼到 {target}", f"推送代码到 {target}",
                    f"Push code to {target}",
                )
            return _text(language, "推送代碼", "推送代码", "Push code")
        if subcommand in {"checkout", "switch"}:
            branch = _first(args)
            return _with_detail(
                language, "切換分支", "切换分支", "Switch branch", branch,
            )
        if subcommand in {"merge", "rebase"}:
            branch = _first(args)
            return _with_detail(
                language, "合併分支", "合并分支", "Merge branch", branch,
            )
        if subcommand == "add":
            return _with_detail(
                language, "暫存變更", "暂存变更", "Stage changes",
                ", ".join(args[:3]),
            )
        if subcommand in {"status", "diff", "log", "show"}:
            return _text(
                language, "查看代碼變更", "查看代码变更", "Inspect code changes",
            )
        return _with_detail(
            language, "Git 操作", "Git 操作", "Git operation", f"({subcommand})",
        )

    docker_tokens = [token.casefold() for token in tokens]
    if (
        "docker" in docker_tokens
        or "podman" in docker_tokens
        or "docker-compose" in docker_tokens
    ):
        index = next(
            i for i, token in enumerate(docker_tokens)
            if token in {"docker", "podman", "docker-compose"}
        )
        rest = tokens[index + 1:]
        compose = False
        if docker_tokens[index] == "docker-compose":
            compose = True
        elif rest and rest[0].casefold() == "compose":
            compose = True
            rest = rest[1:]
        subcommand = rest[0].casefold() if rest else ""
        args = _non_flags(rest[1:])
        service = _first(args)
        if compose and subcommand == "up":
            return _with_detail(
                language, "啟動容器服務", "启动容器服务",
                "Start container services", service,
            )
        if compose and subcommand == "down":
            return _text(
                language, "停止容器服務", "停止容器服务",
                "Stop container services",
            )
        if compose and subcommand == "logs":
            return _with_detail(
                language, "查看容器日誌", "查看容器日志", "View container logs",
                service,
            )
        labels = {
            "up": ("啟動容器服務", "启动容器服务", "Start container services"),
            "down": ("停止容器服務", "停止容器服务", "Stop container services"),
            "ps": ("查看容器列表", "查看容器列表", "List containers"),
            "stop": ("停止容器", "停止容器", "Stop container"),
            "start": ("啟動容器", "启动容器", "Start container"),
            "restart": ("重啟容器", "重启容器", "Restart container"),
            "logs": ("查看容器日誌", "查看容器日志", "View container logs"),
            "pull": ("拉取鏡像", "拉取镜像", "Pull image"),
            "exec": ("進入容器", "进入容器", "Enter container"),
            "build": ("構建鏡像", "构建镜像", "Build image"),
            "run": ("運行容器", "运行容器", "Run container"),
        }
        if subcommand in labels:
            detail = service
            if subcommand == "build":
                tag_index = next(
                    (
                        i for i, item in enumerate(args)
                        if item in {"-t", "--tag"} and i + 1 < len(args)
                    ),
                    None,
                )
                if tag_index is not None:
                    detail = args[tag_index + 1]
            return _with_detail(language, *labels[subcommand], detail)
        return _with_detail(
            language, "容器操作", "容器操作", "Container operation",
            f"({subcommand})",
        )

    if re.search(r"\b(curl|wget)\b", lower):
        url = re.search(r"https?://[^\s'\"]+", command)
        detail = _url_detail(url.group(0)) if url is not None else ""
        return _with_detail(
            language, "請求網址", "请求网址", "Request URL", detail,
        )

    match = re.search(r"\b(make|cmake|ninja)\b\s*(.*)", text)
    if match:
        target = _first(_non_flags(_tokens(match.group(2))))
        return _with_detail(
            language, "構建項目", "构建项目", "Build project", target,
        )

    match = re.search(r"\b(rg|grep|ag)\b\s*(.*)", text)
    if match:
        args = _non_flags(_tokens(match.group(2)))
        pattern = _clip(args[0], 40) if args else ""
        detail = f"「{pattern}」" if pattern else ""
        return _with_detail(
            language, "搜尋程式碼", "搜索代码", "Search code", detail,
        )

    match = re.search(r"\b(cat|head|tail|less|more)\b\s*(.*)", text)
    if match:
        target = _first(_non_flags(_tokens(match.group(2))))
        return _with_detail(
            language, "查看檔案", "查看文件", "Read file", target,
        )

    match = re.search(r"\b(ls|find|tree)\b\s*(.*)", text)
    if match:
        target = _first(_non_flags(_tokens(match.group(2))))
        return _with_detail(
            language, "查看目錄", "查看目录", "List directory", target,
        )

    match = re.search(r"\b(cp|mv)\b\s*(.*)", text)
    if match:
        args = _non_flags(_tokens(match.group(2)))
        detail = f"{args[0]} → {args[1]}" if len(args) >= 2 else _first(args)
        return _with_detail(
            language, "複製或移動檔案", "复制或移动文件", "Copy or move files",
            detail,
        )

    match = re.search(r"\b(rm|rmdir)\b\s*(.*)", text)
    if match:
        args = _non_flags(_tokens(match.group(2)))
        return _with_detail(
            language, "刪除檔案", "删除文件", "Remove files",
            ", ".join(args[:3]),
        )

    match = re.search(r"\b(mkdir|touch)\b\s*(.*)", text)
    if match:
        args = _non_flags(_tokens(match.group(2)))
        return _with_detail(
            language, "建立檔案或目錄", "创建文件或目录", "Create files",
            ", ".join(args[:3]),
        )

    match = re.search(r"\b(sed|awk)\b\s*(.*)", text)
    if match:
        args = _non_flags(_tokens(match.group(2)))
        return _with_detail(
            language, "處理文字", "处理文本", "Process text",
            args[-1] if args else "",
        )

    if re.search(r"\b(ssh|scp|rsync)\b", lower):
        args = _non_flags(tokens)
        detail = _first(args)
        return _with_detail(
            language, "遠端操作", "远程操作", "Remote operation", detail,
        )

    if re.search(r"\b(echo|printf)\b", lower):
        return _text(language, "輸出文字", "输出文本", "Write output")

    match = re.search(r"\b(python3?|node|deno|bun)\b\s*(.*)", text)
    if match:
        args = _tokens(match.group(2))
        if "-m" in args:
            index = args.index("-m")
            module = args[index + 1] if index + 1 < len(args) else ""
            return _with_detail(
                language, "執行模組", "运行模块", "Run module", _clip(module, 80),
            )
        script = _first(_non_flags(args))
        return _with_detail(
            language, "執行腳本", "运行脚本", "Run script", _clip(script, 80),
        )

    return _text(language, "執行命令", "执行命令", "Run command")


def _plugin_summary(arguments: Mapping[str, object], language: str) -> str:
    action = str(arguments.get("action") or "").casefold()
    plugin = _clip(arguments.get("plugin") or arguments.get("name"), 60)
    if "list" in action:
        return _text(language, "查看外掛列表", "查看插件列表", "List plugins")
    if "install" in action:
        return _with_detail(language, "安裝外掛", "安装插件", "Install plugin", plugin)
    if "remove" in action or "uninstall" in action:
        return _with_detail(language, "移除外掛", "移除插件", "Remove plugin", plugin)
    if "enable" in action:
        return _with_detail(language, "啟用外掛", "启用插件", "Enable plugin", plugin)
    if "disable" in action:
        return _with_detail(language, "停用外掛", "停用插件", "Disable plugin", plugin)
    return _with_detail(language, "管理外掛", "管理插件", "Manage plugins", plugin)


def key_action_summary(event: ToolStartEvent, language: str = "zh-TW") -> str:
    """Summarize what one tool call did, with a useful but safe target."""

    name = event.name.casefold()
    arguments = event.arguments if isinstance(event.arguments, dict) else {}
    path = _argument_path(arguments)
    if name in _BASH_TOOLS:
        command = next(
            (
                value
                for key in ("command", "cmd", "script")
                if isinstance((value := arguments.get(key)), str) and value.strip()
            ),
            "",
        )
        return summarize_command(command, language)
    if name in _WRITE_TOOLS:
        return _with_detail(language, "寫入檔案", "写入文件", "Write file", path)
    if name in _EDIT_TOOLS:
        return _with_detail(language, "修改檔案", "修改文件", "Edit file", path)
    if name in _READ_TOOLS:
        return _with_detail(language, "查看檔案", "查看文件", "Read file", path)
    if name in _LIST_TOOLS:
        return _with_detail(language, "查看目錄", "查看目录", "List directory", path)
    if name in _SEARCH_TOOLS:
        pattern = _clip(arguments.get("pattern") or arguments.get("query"), 60)
        detail = f"「{pattern}」" if pattern else path
        return _with_detail(
            language, "搜尋程式碼", "搜索代码", "Search code", detail,
        )
    if name in _GLOB_TOOLS:
        pattern = _clip(arguments.get("pattern") or "", 60)
        return _with_detail(
            language, "尋找檔案", "查找文件", "Find files", pattern,
        )
    if name in _WEB_TOOLS:
        if name == "web_search":
            query = _clip(arguments.get("query"), 60)
            return _with_detail(
                language, "搜尋網頁", "搜索网页", "Search the web", query,
            )
        url = _url_detail(arguments.get("url"))
        return _with_detail(
            language, "訪問網址", "访问网址", "Open URL", url,
        )
    if name == "plugin_manager":
        return _plugin_summary(arguments, language)
    if name in _TASK_TOOLS:
        detail = _clip(arguments.get("description") or arguments.get("summary"), 60)
        return _with_detail(
            language, "委派子任務", "委派子任务", "Delegate subtask", detail,
        )
    return event.name
