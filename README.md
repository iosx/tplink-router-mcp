# tplink-router-mcp

本地 MCP / CLI，用于控制 TP-Link TL-XDR5480（中国版 dynaform 固件）上每台设备的上网时间。

## 配置

```bash
mkdir -p ~/.config/tplink-router-mcp
printf '{"host":"http://10.10.10.1","password":"<管理员密码>"}\n' > ~/.config/tplink-router-mcp/config.json
chmod 600 ~/.config/tplink-router-mcp/config.json
```

也可用环境变量 `TPLINK_ROUTER_HOST` / `TPLINK_ROUTER_PASSWORD` 覆盖。

## CLI

```bash
.venv/bin/tplink-router login          # 测试登录
.venv/bin/tplink-router devices        # 列出设备
.venv/bin/tplink-router probe          # 只读探查 API/页面（输出到 ~/.config/tplink-router-mcp/probe）
.venv/bin/tplink-router show <MAC>
.venv/bin/tplink-router block <MAC>
.venv/bin/tplink-router unblock <MAC>
.venv/bin/tplink-router schedule <MAC> --days mon,tue --start 08:00 --end 22:00
.venv/bin/tplink-router clear <MAC>
.venv/bin/tplink-router raw '<json>'
```

- `schedule`：在 TP-Link 的「上网模式管理」里为该设备创建/更新一条由本工具管理的规则（`tplink-mcp-<MAC后6位>`），
  允许上网时间段之外设备无法上网；每天时长为不限制。重复调用会就地更新时间段，不会堆积规则。
- `block` / `unblock`：立即禁用/恢复（`hosts_info.set_block_flag`，独立于时间表）。
- `clear`：解除设备绑定的上网模式；若是本工具创建的规则，会同时删除规则与时间段。

## MCP

`tplink-router-mcp`（stdio）。工具：`list_devices`、`get_device_policy`、
`set_allow_schedule`、`block_device`、`unblock_device`、`clear_device_policy`。
已注册到 `~/.config/magpie/library.json`，经 magpie hub 暴露给 Agent。
