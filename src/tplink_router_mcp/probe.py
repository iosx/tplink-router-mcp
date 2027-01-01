"""Read-only exploration helpers to discover the dynaform API payloads.

Run ``tplink-router probe`` after setting the admin password. Everything here
is GET-only and safe against the live router; it only inspects responses and
the web UI pages served to an authenticated session.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .router import Router, RouterError

PAGES = [
    "BehaviorCon.htm",
    "Content.htm",
    "FlowManage.htm",
    "Authentication.htm",
    "DHCPServer.htm",
    "WlanCfg.htm",
]

READ_CANDIDATES: list[tuple[str, dict[str, Any]]] = [
    ("host_info", {"method": "get", "hosts_info": {"table": "host_info"}}),
    ("hosts_all_names", {"method": "get", "hosts_info": {"name": ["host_info", "limit_time", "forbid_domain"]}}),
    ("limit_time_table", {"method": "get", "hosts_info": {"table": "limit_time"}}),
    ("limit_time_name", {"method": "get", "hosts_info": {"name": "limit_time"}}),
    ("limit_time_list", {"method": "get", "hosts_info": {"name": ["limit_time"]}}),
    ("forbid_domain_table", {"method": "get", "hosts_info": {"table": "forbid_domain"}}),
    ("access_ctrl_names", {"method": "get", "access_ctrl_info": {"name": ["host_rule", "obj_rule", "plan_rule"]}}),
    ("access_ctrl_plan", {"method": "get", "access_ctrl_info": {"table": "plan_rule"}}),
    ("behave_time", {"method": "get", "behave_manage": {"table": "time_mngt"}}),
    ("behave_all", {"method": "get", "behave_manage": {"name": ["time_mngt", "rule"]}}),
]

INTERESTING = [
    "set_block_flag",
    "set_host_info",
    "set_limit_time",
    "limit_time",
    "plan_rule",
    "hosts_info",
    "access_ctrl",
    "behave_manage",
    "blocked",
]


def probe(router: Router, out_dir: Path) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    client = router.client()
    report: dict[str, Any] = {"pages": {}, "reads": {}}

    for name in PAGES:
        entry: dict[str, Any] = {}
        for label, url in (
            ("plain", f"{router.host}/pc/{name}"),
            ("stok_path", f"{router.host}/stok={client._stok}/pc/{name}"),
            ("stok_query", f"{router.host}/pc/{name}?stok={client._stok}"),
        ):
            try:
                resp = client._session.get(url, timeout=router.timeout)
                text = resp.text
                entry[label] = {"status": resp.status_code, "len": len(text)}
                if resp.status_code == 200 and len(text) > 200:
                    dest = out_dir / f"{Path(name).stem}.{label}.htm"
                    dest.write_text(text, encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                entry[label] = {"error": str(exc)}
        report["pages"][name] = entry

    for label, payload in READ_CANDIDATES:
        try:
            report["reads"][label] = router.call(payload)
        except RouterError as exc:
            report["reads"][label] = {"__error__": str(exc)}
        except Exception as exc:  # noqa: BLE001
            report["reads"][label] = {"__error__": repr(exc)}

    (out_dir / "probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    splices: list[dict[str, Any]] = []
    for page in sorted(out_dir.glob("*.htm")):
        text = page.read_text(encoding="utf-8", errors="ignore")
        for kw in INTERESTING:
            pos = text.find(kw)
            if pos >= 0:
                splices.append({"page": page.name, "kw": kw, "snippet": text[max(0, pos - 160) : pos + 320]})
    report["snippets"] = splices
    (out_dir / "probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
