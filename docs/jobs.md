# 可恢复的线宽改版任务

一个任务只接受一个目标范围和一个宽度。计划保存在本地，补充输入、查看状态和执行可以分别在不同终端完成。以下命令在仓库根目录用 Python 3.12 执行。每次 start 使用尚未存在的目录，示例均在 Git 忽略的 runs 下。只恢复自己创建、内容可信的本地任务。

## 一、离线体验追问和恢复

```powershell
python -m wishpcb job start runs/replay docs/evidence/segment/before.json --segment e9b7779281805de9
python -m wishpcb job status runs/replay
python -m wishpcb job resume runs/replay --width 16mil
python -m wishpcb job resume runs/replay --compare docs/evidence/segment/after.json
```

第一次返回 waiting_input 并询问宽度。补充后状态为 planned，write_count 为 1，recheck_count 为 3。最后得到 compared 和 protected_tracks 为 8。此模式仅比较已有报告中的字段，不打开 EDA，不触发新的规则检查。

用另一份实际整网改版记录做负例。下面两份早期记录都缺少锁定字段，可用于离线比对。第二条命令会返回 failed 并指出超出范围的图元，退出码为 2。

```powershell
python -m wishpcb job start runs/reject docs/evidence/01.json --segment e9b7779281805de9 --width 16mil
python -m wishpcb job resume runs/reject --compare docs/evidence/02.json
```

## 二、在真实工程副本上执行

要求嘉立创 EDA 专业版，实测 4.1.140。选取独立目录内已保存的单板单页 .eprj3 快照。当前仅支持完整记录、稳定 ID、单引脚对应一个焊盘、具名网络、可读锁定状态和直线走线。支持按 --segment 选一个图元，或按 --net 选该网络的直线段。实写仅允许加宽。混合弧线的网络不应据此判为已全部调整。

如本机已有 runs/01 请跳过第一行，并将第二行的 demo1 换成 01。新生成的图元 ID 每次不同，要从本次工程的回读记录取值。

```powershell
python -m wishpcb run cases/01.json runs/demo1
$base = "runs/demo1"
$report = Get-Content -Raw -Encoding utf8 "$base/verification.json" | ConvertFrom-Json
$target = $report.lines | Where-Object net -eq MID | Select-Object -First 1
python -m wishpcb job start runs/edit "$base/board/board.eprj3" --segment $target.id --width 16mil
python -m wishpcb job status runs/edit
```

检查计划中的目标、原宽、目标宽度与复验范围，确认后再执行。

```powershell
python -m wishpcb job resume runs/edit --apply
```

程序通过独立副本打开基线，确认原理图检查、详细 DRC、源格式、网络、焊盘与锁状态。执行时重新确认基线摘要，另建候选目录。写入指定 ID 前再次检查网络名、锁和原宽，随后保存、关闭、复开，核对实际线宽和保护范围。执行完成后用 result.project 相对任务目录打开候选。原目录始终保留。

[实测摘要](evidence/segment/summary.json) · [变更前回读](evidence/segment/before.json) · [变更后回读](evidence/segment/after.json)

这次单段从 10 mil 加宽到 16 mil，另外 8 段不变，2 处关联泪滴由编辑器重建。审计保留泪滴连接对象、网络和层，不约束其完整几何路径。其他 388 条 PCB 数据记录一致。原理图目录字节一致，工程索引仅允许 PCB 时间及版本字段不同。格式检查保留已有默认画布警告。verified 只代表本次任务的核对项通过，制造、功能和实物点亮均未评估。

## 三、可选的模型提案

按[网关说明](models.md)配置提供商、模型和必要凭据后，可以用 --wish 代替显式字段。每次请求发送该段原话和固定提示，不附带本地工程或聊天历史。模型仅能提出 net 或 segment 以及 width，或表示不支持。输出结构不合法时最多再请求一次。缺少模型配置时会提示补充，可以改用显式参数。切勿在愿望中放入密码或密钥。

```powershell
python -m wishpcb job start runs/from-model docs/evidence/01.json --wish "请将 MID 整网线宽改到 16mil"
```

[本地模型实测](models.md)已通过一次真实整网副本改版，尚未完成云厂商联测。整网请明确写“整网”或“所有走线”，网络名大小写须一致。模型不能申请写入或执行脚本。需核对提案是否符合原话，尤其要区分整网与单段、原宽与目标宽度。

## 四、状态与恢复

| 状态 | 恢复方式 |
| --- | --- |
| received / waiting_input | 再次 resume 并补齐缺失字段。未配置模型也能用显式字段继续 |
| specified | 上次读取中断时可用 resume 重新读取，不重复请求模型 |
| planned | 查看预览。在报告模式用 --compare，在工程模式用 --apply |
| writing | 若进程仍在运行，等待结束。若已中断，第一次 resume 转入 unknown，不再写入 |
| unknown | 核实编辑器后台操作结束且候选会话关闭后执行 resume 任务目录 --recheck，只复验现有副本 |
| staged | 已有候选，普通 resume 可再做读回检查，不重放写入 |
| verified / compared | 已结束，重复 resume 只返回已有记录。status 显示历史状态，不保证文件后来未被手改 |
| conflict / failed / unsupported | 保留诊断，解决原因后用新任务目录重新规划 |

每次状态变化写入 events 下一个新的 JSON 文件，使用临时文件与原子替换。系统文件锁限制同一任务同时只有一个写者。基线与候选报告分别是 baseline.json、verification.json。任务目录还可能包含本机绝对路径、原话和工程副本，勿直接公开。中断与超时用模拟故障测试，不能替代真实断电试验。当前没有自动修改约束或自动修复电路。
