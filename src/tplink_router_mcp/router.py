"""Local control client for TP-Link TL-XDR routers on China dynaform firmware."""

from __future__ import annotations

import json
import os
import urllib.parse
from pathlib import Path
from typing import Any

from tplinkrouterc6u import TPLinkXDRClient

DEFAULT_HOST = "http://10.10.10.1"
CONFIG_PATH = Path.home() / ".config" / "tplink-router-mcp" / "config.json"
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MANAGED_RULE_PREFIX = "tplink-mcp-"
UNBOUND_RULE = "self_rule"


class RouterError(RuntimeError):
    pass


def load_config() -> dict[str, str]:
    cfg: dict[str, str] = {"host": DEFAULT_HOST}
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update({k: str(v) for k, v in data.items() if v is not None})
    except FileNotFoundError:
        pass
    except Exception as exc:  # noqa: BLE001
        raise RouterError(f"无法读取配置文件 {CONFIG_PATH}: {exc}") from exc
    if os.environ.get("TPLINK_ROUTER_HOST"):
        cfg["host"] = os.environ["TPLINK_ROUTER_HOST"]
    if os.environ.get("TPLINK_ROUTER_PASSWORD"):
        cfg["password"] = os.environ["TPLINK_ROUTER_PASSWORD"]
    return cfg


def normalize_mac(mac: str) -> str:
    hexonly = "".join(ch for ch in mac.lower() if ch in "0123456789abcdef")
    if len(hexonly) != 12:
        raise RouterError(f"无效 MAC 地址: {mac}")
    return ":".join(hexonly[i : i + 2] for i in range(0, 12, 2))


def _router_mac(mac: str) -> str:
    """Router API uses lowercase dash-separated MACs (e.g. aa-bb-cc-dd-ee-ff)."""
    return normalize_mac(mac).replace(":", "-")


def _unquote(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return urllib.parse.unquote(value)
    except Exception:  # noqa: BLE001
        return value


def _flag(value: Any) -> bool:
    return str(value) in ("1", "true", "True")


def _parse_time_hm(text: str) -> tuple[int, int]:
    parts = text.strip().split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise RouterError(f"时间格式应为 HH:MM: {text}")
    hh, mm = int(parts[0]), int(parts[1])
    if hh == 24 and mm == 0:
        return 1440, 0
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise RouterError(f"时间超出范围: {text}")
    return hh, mm


def _time_to_hhmm(text: str) -> str:
    hh, mm = _parse_time_hm(text)
    if hh == 1440:
        return "2400"
    return f"{hh:02d}{mm:02d}"


def _minutes_of(text: str) -> int:
    hh, mm = _parse_time_hm(text)
    return hh * 60 + mm


def _weekday_mask(days: list[str]) -> int:
    valid: list[str] = []
    for day in days:
        d = str(day).strip().lower()
        if d not in WEEKDAYS:
            raise RouterError(f"无效的星期: {day}（可选: {','.join(WEEKDAYS)}）")
        if d not in valid:
            valid.append(d)
    if not valid:
        raise RouterError(f"days 不能为空，取值: {','.join(WEEKDAYS)}")
    return sum(1 << WEEKDAYS.index(d) for d in valid)


def _mask_to_days(mask: Any) -> list[str]:
    try:
        value = int(str(mask))
    except (TypeError, ValueError):
        return []
    return [day for i, day in enumerate(WEEKDAYS) if value & (1 << i)]


def _parse_time_section(text: Any) -> tuple[str, str] | tuple[None, None]:
    if isinstance(text, list):
        text = text[0] if text else ""
    if not isinstance(text, str):
        return None, None
    value = _unquote(text)
    parts = value.split(",")
    if len(parts) != 2:
        return None, None
    start, end = parts[0].strip(), parts[1].strip()
    if len(start) != 4 or len(end) != 4 or not start.isdigit() or not end.isdigit():
        return None, None
    return f"{start[:2]}:{start[2:]}", f"{end[:2]}:{end[2:]}"


def _section(resp: dict[str, Any], name: str) -> Any:
    if name in resp:
        return resp[name]
    data = resp.get("data")
    if isinstance(data, dict) and name in data:
        return data[name]
    return None


def _envelope(section: str, table_or_name: str, rows: Any) -> list[dict[str, Any]]:
    """Unwrap TP-Link dynaform table responses ({idx: {...}} or [{idx: {...}}])."""
    if isinstance(rows, dict):
        rows = [rows]
    out: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if "mac" in row or "name" in row or "mon" in row:
            out.append(row)
        elif row:
            inner = row[next(iter(row))]
            if isinstance(inner, dict):
                out.append(inner)
    return out


class Router:
    def __init__(self, host: str | None = None, password: str | None = None, timeout: int = 15):
        cfg = load_config()
        self.host = (host or cfg["host"]).rstrip("/")
        self.password = password or cfg.get("password")
        self.timeout = timeout
        self._client: TPLinkXDRClient | None = None

    # -- auth / transport -------------------------------------------------
    def _connect(self) -> TPLinkXDRClient:
        if not self.password:
            raise RouterError(
                "未配置路由器管理员密码：在 ~/.config/tplink-router-mcp/config.json 写入 "
                '{"host":"http://10.10.10.1","password":"..."}（chmod 600），或设置环境变量 TPLINK_ROUTER_PASSWORD'
            )
        client = TPLinkXDRClient(host=self.host, password=self.password, timeout=self.timeout)
        try:
            client.authorize()
        except Exception as exc:  # noqa: BLE001
            raise RouterError(f"登录路由器失败 ({self.host}): {exc}") from exc
        return client

    def client(self) -> TPLinkXDRClient:
        if self._client is None:
            self._client = self._connect()
        return self._client

    def call(self, payload: dict[str, Any], _retry: bool = True) -> dict[str, Any]:
        client = self.client()
        try:
            resp = client._request(payload)  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001
            self._client = None
            if _retry:
                return self.call(payload, _retry=False)
            raise RouterError(f"请求路由器失败: {exc}") from exc
        if not isinstance(resp, dict):
            raise RouterError(f"路由器返回非 JSON 对象: {resp!r}")
        code = resp.get("error_code")
        if code not in (None, 0):
            if _retry and code in (-40401, -40407, 401):
                self._client = None
                return self.call(payload, _retry=False)
            raise RouterError(f"路由器 API 错误 error_code={code}: {json.dumps(resp, ensure_ascii=False)[:600]}")
        return resp

    def raw(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.call(payload)

    # -- reads -------------------------------------------------------------
    def hosts_raw(self) -> list[dict[str, Any]]:
        resp = self.call({"method": "get", "hosts_info": {"table": "host_info"}})
        section = _section(resp, "hosts_info") or {}
        rows = section.get("host_info") if isinstance(section, dict) else section
        return _envelope("hosts_info", "host_info", rows)

    def _behave_table(self, table: str) -> dict[str, dict[str, Any]]:
        resp = self.call({"method": "get", "behave_manage": {"table": table}})
        section = _section(resp, "behave_manage") or {}
        rows = section.get(table) if isinstance(section, dict) else None
        out: dict[str, dict[str, Any]] = {}
        if isinstance(rows, dict):
            rows = [rows]
        for row in rows or []:
            if isinstance(row, dict):
                for key, value in row.items():
                    if isinstance(value, dict):
                        out[key] = dict(value)
        return out

    def _behave_snapshot(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        return (
            self._behave_table("template_rule"),
            self._behave_table("host_rule"),
            self._behave_table("time_mngt"),
        )

    @staticmethod
    def _binding_for(host_rules: dict[str, dict[str, Any]], mac: str) -> tuple[str, dict[str, Any]] | None:
        for section, entry in host_rules.items():
            addr = entry.get("addr")
            if not addr:
                continue
            try:
                if normalize_mac(str(addr)) == mac:
                    return section, entry
            except RouterError:
                continue
        return None

    @staticmethod
    def _is_managed_rule(rule: dict[str, Any] | None) -> bool:
        if not rule:
            return False
        name = str(_unquote(rule.get("name", "")))
        return name.startswith(MANAGED_RULE_PREFIX)

    def list_devices(self) -> list[dict[str, Any]]:
        template_rules = self._behave_table("template_rule")
        host_rules = self._behave_table("host_rule")
        rule_names = {k: str(_unquote(v.get("name", k))) for k, v in template_rules.items()}
        devices: list[dict[str, Any]] = []
        for item in self.hosts_raw():
            raw_mac = item.get("mac")
            if not raw_mac:
                continue
            try:
                mac = normalize_mac(str(raw_mac))
            except RouterError:
                mac = str(raw_mac)
            binding = self._binding_for(host_rules, mac) if mac != str(raw_mac) else None
            bound_rule = binding[1].get("rule") if binding else None
            devices.append(
                {
                    "mac": mac,
                    "ip": item.get("ip"),
                    "hostname": _unquote(item.get("hostname")),
                    "connection": "wired" if item.get("type") == "0" else "wifi",
                    "wifi_mode": item.get("wifi_mode"),
                    "blocked": _flag(item.get("blocked")),
                    "schedule_rule": rule_names.get(bound_rule) if bound_rule else None,
                    "raw": item,
                }
            )
        return devices

    def find_device(self, mac: str) -> dict[str, Any]:
        mac = normalize_mac(mac)
        for dev in self.list_devices():
            if dev["mac"] == mac:
                return dev
        raise RouterError(f"未找到 MAC 为 {mac} 的设备（先用 list_devices 查看）")

    # -- policy reads --------------------------------------------------------
    def get_policy(self, mac: str) -> dict[str, Any]:
        mac = normalize_mac(mac)
        dev = self.find_device(mac)
        template_rules, host_rules, time_mngt = self._behave_snapshot()
        binding = self._binding_for(host_rules, mac)
        mode = None
        if binding:
            rule_section = str(binding[1].get("rule") or "")
            rule = template_rules.get(rule_section)
            if rule is not None:
                windows = []
                for time_section_name in rule.get("time") or []:
                    time_entry = time_mngt.get(time_section_name)
                    if not time_entry:
                        continue
                    start, end = _parse_time_section(time_entry.get("time_section"))
                    windows.append(
                        {
                            "time_section": time_section_name,
                            "name": _unquote(time_entry.get("name")),
                            "days": _mask_to_days(time_entry.get("weekday")),
                            "start": start,
                            "end": end,
                        }
                    )
                mode = {
                    "rule_section": rule_section,
                    "name": _unquote(rule.get("name")),
                    "enable": _flag(rule.get("enable")),
                    "managed_by_mcp": self._is_managed_rule(rule),
                    "allowed_windows": windows,
                    "daily_limit_minutes": rule.get("limit"),
                    "app_type": rule.get("app_type"),
                    "forbid_app_type": rule.get("forbid_app_type"),
                    "websort": rule.get("websort"),
                }
            else:
                mode = {"rule_section": rule_section, "name": None, "missing": True}
        return {
            "mac": mac,
            "ip": dev["ip"],
            "hostname": dev["hostname"],
            "blocked": dev["blocked"],
            "mode": mode,
        }

    # -- writes --------------------------------------------------------------
    def block_device(self, mac: str) -> dict[str, Any]:
        return self._set_blocked(mac, True)

    def unblock_device(self, mac: str) -> dict[str, Any]:
        return self._set_blocked(mac, False)

    def _set_blocked(self, mac: str, blocked: bool) -> dict[str, Any]:
        mac = normalize_mac(mac)
        dev = self.find_device(mac)
        raw = dev["raw"]
        args = {
            "mac": raw.get("mac", _router_mac(mac)),
            "is_blocked": "1" if blocked else "0",
            "name": raw.get("hostname", ""),
            "down_limit": raw.get("down_limit", "0"),
            "up_limit": raw.get("up_limit", "0"),
        }
        self.call({"method": "do", "hosts_info": {"set_block_flag": args}})
        return {"ok": True, "mac": mac, "blocked": blocked}

    def set_allow_schedule(
        self,
        mac: str,
        days: list[str],
        start: str,
        end: str,
        name: str | None = None,
    ) -> dict[str, Any]:
        mac = normalize_mac(mac)
        dev = self.find_device(mac)
        mask = _weekday_mask(days)
        start_hhmm = _time_to_hhmm(start)
        end_hhmm = _time_to_hhmm(end)
        if _minutes_of(start) >= _minutes_of(end):
            raise RouterError(f"结束时间必须晚于开始时间: {start} - {end}")
        time_range = f"{start_hhmm},{end_hhmm}"
        day_list = _mask_to_days(mask)

        template_rules, host_rules, time_mngt = self._behave_snapshot()
        binding = self._binding_for(host_rules, mac)
        label = name or f"{MANAGED_RULE_PREFIX}{mac.replace(':', '')[-6:]}"

        bound_rule = None
        if binding:
            bound_rule = template_rules.get(str(binding[1].get("rule") or ""))

        # Update the existing MCP-managed rule/time section in place.
        if bound_rule is not None and self._is_managed_rule(bound_rule):
            rule_section = str(binding[1].get("rule"))
            times = [t for t in (bound_rule.get("time") or []) if t in time_mngt]
            if times:
                time_section = times[0]
                self.call(
                    {
                        "method": "set",
                        "behave_manage": {
                            time_section: {
                                "name": bound_rule.get("name", label),
                                "weekday": str(mask),
                                "time_section": [time_range],
                                "flag": "user",
                            }
                        },
                    }
                )
            else:
                time_section = self._next_name("time_mngt", time_mngt)
                self.call(
                    {
                        "method": "add",
                        "behave_manage": {
                            "table": "time_mngt",
                            "name": time_section,
                            "para": {
                                "name": bound_rule.get("name", label),
                                "weekday": str(mask),
                                "time_section": [time_range],
                                "flag": "user",
                            },
                        },
                    }
                )
                self.call(
                    {
                        "method": "set",
                        "behave_manage": {
                            rule_section: {"time": [time_section], "limit": ["-1"] * 7, "enable": "1"}
                        },
                    }
                )
            # Ensure the managed rule only constrains by time window.
            if bound_rule.get("limit") != ["-1"] * 7:
                self.call(
                    {"method": "set", "behave_manage": {rule_section: {"limit": ["-1"] * 7}}}
                )
            return {
                "ok": True,
                "mac": mac,
                "hostname": dev["hostname"],
                "rule": _unquote(bound_rule.get("name", label)),
                "rule_section": rule_section,
                "time_section": time_section,
                "days": day_list,
                "start": start,
                "end": end,
                "updated": True,
            }

        # Create a new time section + template rule and bind the device.
        time_section = self._next_name("time_mngt", time_mngt)
        self.call(
            {
                "method": "add",
                "behave_manage": {
                    "table": "time_mngt",
                    "name": time_section,
                    "para": {
                        "name": label,
                        "weekday": str(mask),
                        "time_section": [time_range],
                        "flag": "user",
                    },
                },
            }
        )
        rule_section = self._next_name("template_rule", template_rules)
        try:
            self.call(
                {
                    "method": "add",
                    "behave_manage": {
                        "table": "template_rule",
                        "name": rule_section,
                        "para": {
                            "name": label,
                            "enable": "1",
                            "addr_type": "1",
                            "addr": rule_section,
                            "time": [time_section],
                            "limit": ["-1"] * 7,
                            "appdist_enable": "1",
                            "app_id": [],
                            "app_type": [],
                            "forbid_app_type": [],
                            "web_filter_enable": "1",
                            "filter_action": "0",
                            "websort": [],
                            "web_security_enable": "1",
                            "web_submit": "0",
                            "file_ext": [],
                        },
                    },
                }
            )
            self.call(
                {
                    "method": "do",
                    "behave_manage": {
                        "bind_rule": {"addr": _router_mac(mac), "rule": rule_section}
                    },
                }
            )
        except Exception:
            # Best-effort rollback of the partially created objects.
            for cleanup_name in (rule_section, time_section):
                try:
                    self.call({"method": "delete", "behave_manage": {"name": cleanup_name}})
                except Exception:  # noqa: BLE001
                    pass
            raise
        previous_rule = None
        if binding:
            prev_sec = str(binding[1].get("rule") or "")
            prev_rule = template_rules.get(prev_sec)
            previous_rule = _unquote(prev_rule.get("name")) if prev_rule else prev_sec
        return {
            "ok": True,
            "mac": mac,
            "hostname": dev["hostname"],
            "rule": label,
            "rule_section": rule_section,
            "time_section": time_section,
            "days": day_list,
            "start": start,
            "end": end,
            "updated": False,
            "previous_rule": previous_rule,
        }

    def clear_device_policy(self, mac: str) -> dict[str, Any]:
        """Unbind the device from its mode; delete rule/time objects only if MCP-managed."""
        mac = normalize_mac(mac)
        dev = self.find_device(mac)
        template_rules, host_rules, time_mngt = self._behave_snapshot()
        binding = self._binding_for(host_rules, mac)
        if not binding:
            return {"ok": True, "mac": mac, "changed": False, "message": "设备未绑定上网模式"}
        rule_section = str(binding[1].get("rule") or "")
        rule = template_rules.get(rule_section)
        managed = self._is_managed_rule(rule)
        previous_rule = _unquote(rule.get("name")) if rule else rule_section
        self.call(
            {
                "method": "do",
                "behave_manage": {
                    "bind_rule": {"addr": _router_mac(mac), "rule": UNBOUND_RULE}
                },
            }
        )
        deleted: list[str] = []
        if managed:
            self.call({"method": "delete", "behave_manage": {"name": rule_section}})
            deleted.append(rule_section)
            for time_section in (rule.get("time") or []) if rule else []:
                entry = time_mngt.get(time_section)
                if entry is not None and str(entry.get("flag")) != "system":
                    self.call({"method": "delete", "behave_manage": {"name": time_section}})
                    deleted.append(time_section)
        if previous_rule in deleted:
            previous_rule = None
        return {
            "ok": True,
            "mac": mac,
            "hostname": dev["hostname"],
            "changed": True,
            "unbound_from": rule_section,
            "deleted": deleted,
        }

    @staticmethod
    def _next_name(prefix: str, existing: dict[str, Any]) -> str:
        index = 1
        while f"{prefix}_{index}" in existing:
            index += 1
        return f"{prefix}_{index}"
