# WishPCB · 愿板

面向 DIY 创客的许愿式硬件生成与改版 Agent，开发中。

#嘉立创EDA AI生态热身赛

**当前开发通用内核。** [产品定义](docs/design/product.md) · [系统设计](docs/architecture.md) · [数据与增量协议](docs/design/contracts.md) · [嘉立创联动](docs/design/jlc.md)

Phase 0 使用等阻分压模块验证工具链。选择板框和工艺后，程序到嘉立创系统库查料，在新工程中绘制原理图、导入 PCB、布局布线、保存、关窗、重开、核对网络并复验。新版任务支持在独立副本中按图元 ID 加宽单段或按网络名加宽直线段。尚未完成自平衡控制板、桌面终端或实板点亮。

[目标验收表](docs/acceptance.md) · [本机实测记录](docs/evidence/01.json) · [故障注入](docs/evidence/failure.json)

**首次本地模型联动已复验。** 输入“请将 MID 整网线宽改到 16mil”，模型生成提案，核对后由嘉立创操作副本。3 段目标加宽，6 段保持原状，复开 ERC 空列表，DRC 0 项违规。文件格式检查另有 1 条警告。五条语言回归通过 3 条，云厂商尚未实测。

[模型接入及实测](docs/models.md) · [MCP 宿主接入](docs/mcp.md) · [本次执行摘要](docs/evidence/local-model/summary.json) · [逐条语言评测](docs/evidence/local-model/checks.json)

## 一分钟试用改版审阅

只需 Python 3.12 和 Git。以下命令使用随仓库提供的真实 EDA 历史记录，可离线运行，不修改工程，也不调用模型。

```powershell
git clone https://github.com/Bytestring0/WishPCB.git
Set-Location WishPCB
python -m wishpcb review docs/evidence/01.json --net MID --width 16mil --compare docs/evidence/02.json
```

预期有 3 段走线加宽，其他 6 段受保护，observed_fields_match 为 true。省略 --compare 可只预览。用同一个候选做下面的反例，要求只改其中一段。

```powershell
python -m wishpcb review docs/evidence/01.json --segment e9b7779281805de9 --width 16mil --compare docs/evidence/02.json
```

预期以非零状态退出，并指出范围外走线。即使两版都通过 PCB 检查，整网修改仍违反了单段要求。

此功能按整数纳米比对直线段、网络、焊盘位置、板框及部分文件摘要。早期记录缺少锁定状态，显示在 unknown_locks 中。另见[本机复开与锁定状态记录](docs/evidence/review.json)。仅支持当前回读格式和稳定图元 ID，不核验所有铜皮、过孔、泪滴或规则。结果用于离线审阅，不授予写权限，不表示已重新执行工程检查。

## 保存任务，跨终端继续

[任务运行时与实机教程](docs/jobs.md) · [单段改版实测](docs/evidence/segment/summary.json)

下面以真实记录离线演练。第一步只指定一条线，程序追问目标宽度。第二步补充后可以查看计划，第三步核对候选。运行时仅用 Python 标准库。

```powershell
python -m wishpcb job start runs/replay docs/evidence/segment/before.json --segment e9b7779281805de9
python -m wishpcb job resume runs/replay --width 16mil
python -m wishpcb job resume runs/replay --compare docs/evidence/segment/after.json
```

预期依次得到 waiting_input、planned、compared。只改 1 段，复查同网 3 段，另有 8 段走线保持不变。使用 .eprj3 作为输入时会调用桌面 EDA，需另行执行 --apply 才能在新副本上写入。写入中断时先确认现场，不自动重放。

## 环境与启动

开发机为 Windows、Python 3.12 和嘉立创 EDA 专业版 4.1.140.8cc86230。Python 只使用标准库。安装专业版桌面客户端，完成首次启动和系统库访问配置，将 lceda-pro 加入 PATH。新建工程需要半离线模式和系统库网络访问。此版调用 4.1.118 才加入的画布等待接口，尚未适配赛事最低版本 4.1.70。建议先使用实测版本。

在项目根目录打开 PowerShell，依次执行以下命令。

```powershell
lceda-pro --help
python -m wishpcb doctor
python -m unittest discover -s tests -v
```

服务尚未启动时 doctor 可能返回 connected=false，后续 open 可启动它。离线单测包含模拟协议响应，不能当作模型或 EDA 实测证据。

## 三个可运行的早期案例

命令使用新输出目录，拒绝覆盖。第二条依赖第一条。若重复运行请更换目录名并同步修改 --base 参数。已交付的本机结果在 runs/01、02、03 中，未加入 Git。运行需要等待编辑器启动、查库与同步。

```powershell
python -m wishpcb run cases/01.json runs/demo1
python -m wishpcb run cases/02.json runs/demo2 --base runs/demo1
python -m wishpcb run cases/03.json runs/demo3
python -m wishpcb.fault runs/demo1 runs/fault-demo
```

| 用例 | 输入 | 预期结果 |
| --- | --- | --- |
| 01 | 定宽 100 mm 莱洛三角，手焊 | 编译三段 60° 真圆弧，R1/R2 为 0805、10 kΩ，三针排针 H1，9 段走线 |
| 02 | 仅将 MID 加宽到 16 mil | 新工程的 3 段 MID 从 10 变为 16 mil，关联泪滴允许重建，原理图逐字节不变，其他网络不变 |
| 03 | 72 × 46 mm 矩形，基础库电阻 | R1/R2 为 0603、1 kΩ，核对 Basic Part。H1 是直插扩展料，不承诺整板基础库或最低价 |
| 负例 | 在一次性副本跨接不同网络 | 原始 DRC 通过，注入后至少一项指向该走线，删除故障走线后再次通过 |

三例共用等阻分压拓扑。H1.1 为 SENSE_IN，H1.2 为 MID，H1.3 为 REF_LOW。理想空载中点电压等于两端电压平均值。两种阻值的输入阻抗不同，仅用于演示指定工艺下的测试模块，不能对任意工程自动替换。尺寸为演示值，实际成品尺寸待机械确认。

## 验证嘉立创联动

运行早期用例 01 后，可在一次性副本探测原生画布定位、DFM 能力并在内存导出 Gerber、BOM、坐标表。探针核对位号、BOM 数量和两表封装，仅输出 JSON 诊断。不会提交订单或发送 BOM 到商城。

```powershell
python -m probes.jlc runs/demo1/board/board.eprj3
```

[本机记录](docs/evidence/jlc-probe.json)显示图元选中、缩放和网络高亮接口均成功，DFM 不可用，PCB 规则检查独立通过。可见窗口联动与真实工厂审查尚未完成。

## 用自然语言提出计划

先按[模型接入说明](docs/models.md)配置 WISH_PROVIDER、WISH_MODEL 以及所需密钥。运行 `python -m wishpcb providers` 查看路由。ask 将本次愿望和提示词发给所选服务，成功后只保存计划。下面的分压模块示例仍待模型实测，执行 run 前需审阅计划。已有工程的线宽任务用 [job start --wish](docs/jobs.md)。

```powershell
python -m wishpcb ask "做一块定宽 100 mm 的莱洛三角等阻分压测试板，方便手焊，电阻用 0805 10k" myplan.json
python -m wishpcb run myplan.json runs/custom
python -m wishpcb ask "只把 MID 网络加宽到 16 mil" change.json
python -m wishpcb run change.json runs/custom2 --base runs/custom
```

模型仅提供结构化提案，不能提交脚本。涉及未知模块、尺寸不合法、改版范围外的字段或基线哈希不符时，程序会阻止操作。模型仍可能误解意图，须核对计划。暂未实现通用自然语言自动纠错与多轮澄清。

## 如何审阅结果

- 通过桌面版打开输出目录中的 board/board.eprj3。复制时保留整个 board 目录，索引文件本身不含电路。手工编辑请另存副本，以免下一次改版的基线校验失败。
- plan.json 是已接受的需求。editor.json 记录候选料号和库标识或改版对象。verification.json 保留原理图检查、PCB 详细 DRC、网络、焊盘、走线、板框、文件摘要和版本。result.json 仅在本阶段检查成功后写入。
- 本机 4.1.140 保存时会省略部分界面配置。程序在关闭编辑器后按格式定义补齐 preferenceConfig 和 3 个 display 字段，内容见 view-defaults.json。未改动规则阈值。严格格式校验仍报告原理图默认画布警告和跨文件引用提示，详见验收表。
- 当前仅处理程序生成的、单板单页、完整快照工程。空 JSON 索引触发默认图页的行为仅在本机版本实测。遇到源记录多版本、系统库变化或编辑器超时，保留失败目录供诊断。仅关闭本程序创建的会话。
- **检查通过只覆盖测试模块。** 尚无工厂 DFM、真实成本、热设计、电机与电池审查、制造或实测结论。请勿据此下单生产旗舰板。

项目按 [赛事说明](https://activity.jlc-bbs.com/activity-detail/26120400562) 准备，[GitHub 公开仓库](https://github.com/Bytestring0/WishPCB)保留了从立项开始的[开发记录](https://github.com/Bytestring0/WishPCB/commits/main/)。许可证待定。
