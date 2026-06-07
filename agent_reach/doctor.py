# -*- coding: utf-8 -*-
"""Environment health checker — powered by channels.

Each channel knows how to check itself. Doctor just collects the results.
"""

import multiprocessing
from typing import Dict, Iterable, Optional
from agent_reach.config import Config
from agent_reach.channels import get_all_channels, get_channel


def _check_channel_worker(channel_name: str, config_path: str, queue):
    """Run one channel check in a child process so slow auth probes can be killed."""
    try:
        config = Config(config_path=config_path)
        channel = get_channel(channel_name)
        if channel is None:
            queue.put(("error", f"Unknown channel: {channel_name}"))
            return
        queue.put(channel.check(config))
    except Exception as exc:
        queue.put(("error", f"检查失败：{exc}"))


def _check_with_timeout(channel_name: str, config: Config, timeout: float):
    method = "fork" if "fork" in multiprocessing.get_all_start_methods() else None
    ctx = multiprocessing.get_context(method) if method else multiprocessing.get_context()
    queue = ctx.Queue(maxsize=1)
    proc = ctx.Process(
        target=_check_channel_worker,
        args=(channel_name, str(config.config_path), queue),
    )
    proc.start()
    proc.join(timeout)
    if proc.is_alive():
        proc.terminate()
        proc.join(1)
        return "warn", f"检查超时（>{timeout:g}s）。可单独运行 `agent-reach doctor --channel {channel_name} --timeout {timeout:g}` 排查。"
    if not queue.empty():
        return queue.get()
    return "error", "检查进程退出但没有返回结果"


def _select_channels(channel_names: Optional[Iterable[str]] = None):
    channels = get_all_channels()
    if not channel_names:
        return channels

    requested = list(dict.fromkeys(channel_names))
    known = {channel.name: channel for channel in channels}
    missing = [name for name in requested if name not in known]
    if missing:
        raise ValueError(f"Unknown channel(s): {', '.join(missing)}")
    return [known[name] for name in requested]


def check_all(
    config: Config,
    channel_names: Optional[Iterable[str]] = None,
    timeout: Optional[float] = None,
) -> Dict[str, dict]:
    """Check all channels and return status dict."""
    results = {}
    for ch in _select_channels(channel_names):
        if timeout and timeout > 0:
            status, message = _check_with_timeout(ch.name, config, timeout)
        else:
            status, message = ch.check(config)
        results[ch.name] = {
            "status": status,
            "name": ch.description,
            "message": message,
            "tier": ch.tier,
            "backends": ch.backends,
        }
    return results


def format_report(results: Dict[str, dict]) -> str:
    """Format results as a readable text report (with Rich markup)."""
    try:
        from rich.markup import escape
    except ImportError:
        escape = lambda x: x

    lines = []
    lines.append("[bold cyan]Agent Reach 状态[/bold cyan]")
    lines.append("[cyan]" + "=" * 40 + "[/cyan]")

    ok_count = sum(1 for r in results.values() if r["status"] == "ok")
    total = len(results)

    # Tier 0 — zero config
    lines.append("")
    lines.append("[bold]✅ 装好即用：[/bold]")
    for key, r in results.items():
        if r["tier"] == 0:
            name_msg = f"[bold]{escape(r['name'])}[/bold] — {escape(r['message'])}"
            if r["status"] == "ok":
                lines.append(f"  [green]✅[/green] {name_msg}")
            elif r["status"] == "warn":
                lines.append(f"  [yellow][!][/yellow]  {name_msg}")
            elif r["status"] in ("off", "error"):
                lines.append(f"  [red][X][/red]  {name_msg}")

    # Tier 1 — needs free key / login
    tier1 = {k: r for k, r in results.items() if r["tier"] == 1}
    tier1_active = {k: r for k, r in tier1.items() if r["status"] == "ok"}
    tier1_inactive = {k: r for k, r in tier1.items() if r["status"] != "ok"}
    if tier1_active:
        lines.append("")
        lines.append("[bold]可选渠道（已安装）：[/bold]")
        for key, r in tier1_active.items():
            name_msg = f"[bold]{escape(r['name'])}[/bold] — {escape(r['message'])}"
            lines.append(f"  [green]✅[/green] {name_msg}")

    # Tier 2 — optional complex setup
    tier2 = {k: r for k, r in results.items() if r["tier"] == 2}
    tier2_active = {k: r for k, r in tier2.items() if r["status"] == "ok"}
    tier2_inactive = {k: r for k, r in tier2.items() if r["status"] != "ok"}
    if tier2_active:
        if not tier1_active:
            lines.append("")
            lines.append("[bold]可选渠道（已安装）：[/bold]")
        for key, r in tier2_active.items():
            name_msg = f"[bold]{escape(r['name'])}[/bold] — {escape(r['message'])}"
            lines.append(f"  [green]✅[/green] {name_msg}")

    lines.append("")
    status_color = "green" if ok_count == total else ("yellow" if ok_count > 0 else "red")
    lines.append(f"状态：[{status_color}]{ok_count}/{total}[/{status_color}] 个渠道可用")

    # Summarize inactive optional channels in one line instead of listing each
    all_inactive = list(tier1_inactive.values()) + list(tier2_inactive.values())
    if all_inactive:
        names = [r["name"] for r in all_inactive]
        lines.append(
            f"还有 {len(names)} 个可选渠道可以解锁（{'、'.join(names)}），"
            "告诉你的 Agent「帮我装 XXX」即可"
        )

    # Security check: config file permissions (Unix only)
    import os
    import stat
    import sys

    config_path = Config.CONFIG_DIR / "config.yaml"
    if config_path.exists() and sys.platform != "win32":
        try:
            mode = config_path.stat().st_mode
            if mode & (stat.S_IRGRP | stat.S_IROTH):
                lines.append("")
                lines.append(
                    "[bold red][!]  安全提示：config.yaml 权限过宽（其他用户可读）[/bold red]"
                )
                lines.append("   修复：chmod 600 ~/.agent-reach/config.yaml")
        except OSError:
            pass

    return "\n".join(lines)
