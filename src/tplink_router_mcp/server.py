"""MCP server for TP-Link XDR router per-device internet control."""

from __future__ import annotations

import json
from typing import Any

from mcp.server import MCPServer

from .router import Router, RouterError, WEEKDAYS, normalize_mac

mcp = MCPServer("tplink-router")


def _router() -> Router:
    return Router()


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


@mcp.tool()
def list_devices() -> str:
    """列出路由器上已知的所有设备（MAC、IP、主机名、连接方式、是否被禁网、时间表规则）。"""
    try:
        devices = _router().list_devices()
    except RouterError as exc:
        return f"错误: {exc}"
    slim = [{k: v for k, v in d.items() if k != "raw"} for d in devices]
    return _json(slim)


@mcp.tool()
def get_device_policy(mac: str) -> str:
    """查看指定 MAC 设备的上网控制策略（是否禁网、允许上网时间段）。"""
    try:
        return _json(_router().get_policy(mac))
    except RouterError as exc:
        return f"错误: {exc}"


@mcp.tool()
def set_allow_schedule(mac: str, days: list[str], start: str, end: str) -> str:
    """设置指定 MAC 设备允许上网的时间段。

    days: 星期列表，如 ["mon","tue","wed","thu","fri"]（mon,tue,wed,thu,fri,sat,sun）；
    start/end: HH:MM 24 小时制，如 "08:00" / "22:00"。
    """
    try:
        return _json(_router().set_allow_schedule(mac, days, start, end))
    except RouterError as exc:
        return f"错误: {exc}"


@mcp.tool()
def block_device(mac: str) -> str:
    """立即禁止指定 MAC 设备上网。"""
    try:
        return _json(_router().block_device(mac))
    except RouterError as exc:
        return f"错误: {exc}"


@mcp.tool()
def unblock_device(mac: str) -> str:
    """恢复指定 MAC 设备上网（解除禁网）。"""
    try:
        return _json(_router().unblock_device(mac))
    except RouterError as exc:
        return f"错误: {exc}"

@mcp.tool()
def clear_device_policy(mac: str) -> str:
    """解除指定 MAC 设备绑定当前上网模式（时间表/禁用）；MCP 创建的规则和时间段会一并删除。"""
    try:
        return _json(_router().clear_device_policy(mac))
    except RouterError as exc:
        return f"错误: {exc}"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
