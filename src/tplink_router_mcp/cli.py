"""Command line interface for tplink-router."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .router import Router, RouterError, WEEKDAYS, normalize_mac


def _do_login(router: Router) -> None:
    client = router.client()
    print(json.dumps({"ok": True, "host": router.host, "stok": "***" if client._stok else ""}, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tplink-router", description="TP-Link XDR 路由器设备上网时间控制")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login", help="测试登录")
    sub.add_parser("devices", help="列出设备")
    p_raw = sub.add_parser("raw", help="发送原始 JSON 请求（调试用）")
    p_raw.add_argument("payload", help="JSON 字符串")

    p_probe = sub.add_parser("probe", help="只读探查路由器 API 与控制页面")
    p_probe.add_argument("--out", default=str(Path.home() / ".config" / "tplink-router-mcp" / "probe"))

    p_blk = sub.add_parser("block", help="立即禁止某设备上网")
    p_blk.add_argument("mac")
    p_unblk = sub.add_parser("unblock", help="恢复某设备上网")
    p_unblk.add_argument("mac")
    p_show = sub.add_parser("show", help="查看某设备当前策略")
    p_show.add_argument("mac")
    p_sched = sub.add_parser("schedule", help="设置某设备允许上网时间段")
    p_sched.add_argument("mac")
    p_sched.add_argument("--days", default=",".join(WEEKDAYS), help="逗号分隔: mon,tue,wed,thu,fri,sat,sun")
    p_sched.add_argument("--start", required=True, help="HH:MM")
    p_sched.add_argument("--end", required=True, help="HH:MM")
    p_clear = sub.add_parser("clear", help="解除设备上的上网模式（MCP 创建的规则会一并清理）")
    p_clear.add_argument("mac")

    args = parser.parse_args(argv)
    router = Router()
    try:
        if args.cmd == "login":
            _do_login(router)
        elif args.cmd == "devices":
            print(json.dumps(router.list_devices(), ensure_ascii=False, indent=2))
        elif args.cmd == "raw":
            print(json.dumps(router.raw(json.loads(args.payload)), ensure_ascii=False, indent=2))
        elif args.cmd == "probe":
            from .probe import probe

            report = probe(router, Path(args.out))
            summary = {
                "pages": report["pages"],
                "reads": {
                    k: (v if "__error__" in v else _brief(v)) for k, v in report["reads"].items()
                },
                "snippets": report["snippets"][:20],
            }
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        elif args.cmd == "show":
            print(json.dumps(router.get_policy(args.mac), ensure_ascii=False, indent=2))
        elif args.cmd == "block":
            print(json.dumps(router.block_device(args.mac), ensure_ascii=False, indent=2))
        elif args.cmd == "unblock":
            print(json.dumps(router.unblock_device(args.mac), ensure_ascii=False, indent=2))
        elif args.cmd == "schedule":
            days = [d.strip().lower() for d in args.days.split(",") if d.strip()]
            print(json.dumps(router.set_allow_schedule(args.mac, days, args.start, args.end), ensure_ascii=False, indent=2))
        elif args.cmd == "clear":
            print(json.dumps(router.clear_device_policy(args.mac), ensure_ascii=False, indent=2))
        return 0
    except RouterError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


def _brief(obj: object) -> object:
    text = json.dumps(obj, ensure_ascii=False)
    if len(text) > 1200:
        return {"__truncated__": text[:1200]}
    return obj


if __name__ == "__main__":
    raise SystemExit(main())
