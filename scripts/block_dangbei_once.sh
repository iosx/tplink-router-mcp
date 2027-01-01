#!/bin/zsh
set -u
cd /Users/leo/Documents/Works/tplink-router-mcp
LOG="$HOME/Library/Logs/tplink-block-dangbei.log"
MAC=$(.venv/bin/tplink-router devices 2>>"$LOG" | python3 -c 'import sys,json;a=json.load(sys.stdin);print(next((d["mac"] for d in a if d.get("hostname")=="当贝盒子-B1"),""))')
if [[ -n "$MAC" ]]; then
  .venv/bin/tplink-router clear "$MAC" >>"$LOG" 2>&1 || true
  .venv/bin/tplink-router block "$MAC" >>"$LOG" 2>&1 || true
fi
PLIST="$HOME/Library/LaunchAgents/com.leo.tplink-block-dangbei.plist"
rm -f "$PLIST"
launchctl bootout "gui/$(id -u)/com.leo.tplink-block-dangbei" 2>/dev/null || true
