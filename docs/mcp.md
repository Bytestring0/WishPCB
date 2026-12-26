# 让现有 Agent 使用 WishPCB

这是可选的 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) stdio 服务。启动者选择工程、任务目录和可选的离线候选。宿主将用户原话解释为参数，服务只调用 WishPCB 的本地任务接口。宿主可以看到返回的网络名、图元 ID、宽度等信息，并可能发送给它使用的模型。请先用公开样例验证，处理私人项目时确认宿主的数据权限。

## 验证服务

在仓库根目录运行 PowerShell。核心 CLI 仍只依赖 Python 3.12 标准库，MCP 使用独立环境。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-mcp.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_mcp.py
```

默认执行离线子进程测试。要追加实机测试，先生成案例 01 并确认 doctor 已连接。设置 `$env:WISH_TEST_EPRJ3 = 'runs/01/board/board.eprj3'` 后重跑测试即可。实机测试用临时副本打开 2 次，核验图元及计划版本、源文件哈希和无候选写入。完成后用 `Remove-Item Env:WISH_TEST_EPRJ3` 清除此会话变量。

## 选择一个宿主

以下注册命令会改动对应宿主的本地配置，只需选用一条。示例绑定公开的单段改版回读，服务由宿主拉起。使用绝对路径，启动目录可不同于仓库目录。详见 [Codex MCP](https://developers.openai.com/codex/mcp) 和 [Claude Code MCP](https://code.claude.com/docs/en/mcp)。

```powershell
$repo = (Get-Location).Path
$exe = "$repo\.venv\Scripts\python.exe"
$serverArgs = @("$repo\wishpcb_stdio.py", "--source", "$repo\docs\evidence\segment\before.json", "--jobs", "$repo\runs\host", "--candidate", "$repo\docs\evidence\segment\after.json")

# Codex
codex mcp add wishpcb -- $exe @serverArgs
# 或 Claude Code
claude mcp add --transport stdio wishpcb -- $exe @serverArgs
```

在启用工具的会话中试用下列请求。

> 使用 WishPCB 列出可选走线。只把图元 e9b7779281805de9 这一段加宽，先问我宽度，预览后与候选回读比对。
>
> 目标宽度是 16mil。

应先看到 waiting_input，再看到 planned 和 compared。计划写入数为 1，同网复核数为 3，其他 8 段受保护。该比对只覆盖回读可观察字段。

| 工具 | 可做的事 |
| --- | --- |
| list_targets | 分页查看基线直线段、宽度和锁定状态。实机首次读取会打开副本并复验 |
| plan_width | 创建独立任务，单段与整网互斥。缺字段会进入 waiting_input |
| complete_width | 只补充 waiting_input 任务，生成后不能改计划 |
| job_status | 只查本次服务会话创建的任务 |
| compare_width | 仅在启动时绑定离线候选时提供。候选内容变化会阻止比较 |

## 绑定真实工程

将 --source 指向独立工程目录里的 .eprj3 索引，去掉 --candidate 和对应文件参数。任务目录须位于工程外部。建议把宿主工具超时设到能容纳桌面端启动和复验的时长。使用结束后自行清理 runs 中不需要的副本和日志。

服务无模型请求、脚本执行或工程写入工具。实际预览会保存本地任务与读取副本。需写入时在本机独立核对任务 ID 和预览，然后按[任务教程](jobs.md)执行 `python -m wishpcb job resume runs/host/<job_id> --apply`。宿主若另有终端权限，须单独管理该权限。重启服务后，原任务仍能通过 CLI 查询。

目前实测覆盖官方 SDK 客户端与服务子进程、离线补充及比对、真实工程副本预览。未使用 Codex 或 Claude Code 的登录凭据做端到端模型对话测试。
