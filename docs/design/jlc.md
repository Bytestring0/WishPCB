# 嘉立创联动方案

2026-12-26 · 设计 v0.1 · Windows / JLCEDA Pro 4.1.140.8cc86230

## 用户在哪里操作

第一阶段用本地工作台显示对话、任务进度、影响范围和检查报告，嘉立创 EDA 专业版负责画布、选择、人工修改与复核。可见窗口用于定位与审阅，另一个无头会话只编辑新副本。工作台先用 CLI 验证协议，随后增加本地 Web 界面。后续可做轻量 EDA 扩展，在选中对象时打开[内联窗口](https://prodocs.lceda.cn/cn/api/guide/inline-frame.html)。窗口不保存模型密钥，不直接执行模型文本。

最有价值的交互是**在 EDA 里选中对象，说出要改的地方，回到同一位置看结果**。例如选中一段线并说“只把这一段加宽”。要求先解析选区类型，再区分一个线段、整条连通路径和整个网络。范围有歧义时给出带数量的选项。程序只为选定粒度产生补丁。旧原型只支持整网加宽。[任务运行时](../jobs.md)现已在副本实测按图元 ID 修改单段。可见窗口选区捕获与连续路径识别待开发。

## 四个边界不同的连接

| 连接与来源 | 能带回的事实 | 本机证据和缺口 |
| --- | --- | --- |
| 桌面 EDA 与本地工程 | 工程树、图元、网络、坐标、锁定、编辑器检查 | 已验证本地副本操作、保存复开和 [DRC 负例](../evidence/failure.json)。用户窗口的选区监听、未保存状态和跨窗口映射待测 |
| EDA 系统库 | C 编号、器件/符号/封装 UUID、规格属性与库类别 | 已按 C 编号查过实物料。批量搜索只查过接口。属性缺失或多匹配时不得默认取第一条 |
| 立创商城 | 查询时刻的型号、阶梯价、可用量、最小起订量、规格书 | [官方 MCP](https://www.szlcsc.com/news/16982.html) 支持商品和配单服务。向 https://agent.szlcsc.com/mcp 匿名发起 initialize 返回 HTTP 401，未取得工具列表，也未提交物料或 BOM |
| 嘉立创 PCB / SMT | 层文件、钻孔、BOM、坐标、工艺匹配、报价、工厂审查 | 本地导出与对表实测。在线贴装库存、工艺、价格、订单与工厂审查均未验证。按[官方匹配流程](https://www.jlc.com/portal/server_guide_19858.html)保留人工核对 |

数据连接以**物料身份**和**工程版本**为准。每个位号持有独立业务 ID。将其映射到 C 编号、制造商、完整型号、封装、引脚映射、库 UUID 和版本指纹。C 编号作为检索键，不作为可替代的充分条件。型号或引脚映射冲突阻止自动替换。供应商、商城、贴片库各自存来源、地区、查询时间与数量。商城现货不能证明 SMT 有料，EDA 的 Basic Part 标签也不能证明最终报价。官方有[库类别调整记录](https://www.jlc.com/portal/q7i50114.html)。

## 计划中的工程事务

```mermaid
sequenceDiagram
    actor U as 创客
    participant V as 可见 EDA
    participant W as WishPCB
    participant H as 无头副本
    U->>V: 选择图元，保存基线
    W->>V: 读取工程、文档和选择
    W->>W: 核对磁盘快照，计算影响范围
    W-->>U: 展示范围、保留项和冲突
    W->>H: 打开独立候选目录，按 ID 执行补丁
    H-->>W: 保存，关闭，重开，回读及检查
    W->>W: 对比基线、候选与当前工程
    alt 无越界且检查完整
        W-->>U: 以新版本打开候选并定位
    else 原工程变化或检查失败
        W-->>U: 保留原工程，显示冲突或失败证据
    end
```

1. **定位**。用 session list 过滤活动会话。按用户选择的路径、工程索引、板 UUID、文档 UUID 和会话来源绑定，禁止默认选择第一个窗口。读取选择后记录图元 ID、类型、网络及局部几何。没有可辨认的本地索引时只提供咨询，不执行写入。
2. **冻结**。要求可验证的已保存快照。比较画布摘要、磁盘语义与复制前后文件清单。若客户端无法确认未保存状态，提示在 EDA 保存再取快照。捕获用户手工锁定、位置与布线。旧版本 EDA 能力不足时列明缺口。
3. **隔离**。本地调度器对同一工程串行写入。每次写入创建独立目录，记录来源哈希。只给自建会话发写操作，受信 JS 文件由适配器固定选择。用户会话仅在用户操作定位时临时改变视图或选区，保存选区以便恢复。仅关闭自身创建的会话。
4. **落盘**。使用工程树和标签页就绪接口。原理图 Source 写后分别等待画布一致性与磁盘持久化。原理图驱动 PCB 导入前后均读网表。PCB 保存后验证文件、关闭并重开。invoke 的 ok、save 返回值和短暂等待都不能单独作为成功条件。超时先标记状态未知，核对实际状态，禁止盲重试写操作。
5. **比对**。三方比较冻结版 B、用户当前版 U 与候选 C。若 U ≠ B，首版一律暂停并基于 U 重算。禁止用 C 覆盖 U。若 EDA 重建图元，结合旧新业务 ID、层、端点、连接关系作唯一匹配，歧义则转人工。原理图、PCB、工程配置、装配变体和规则全部纳入范围。只读解析源文件做审计，常规写操作经编辑器进行。
6. **交付**。先核对实际差异、ERC 对应的原理图检查、DRC 完整性、网表和焊盘，再允许生成候选包。报告中的问题携带版本和对象锚点，版本失效时不跳至同名对象。新版本单独打开，回退只需回到原目录。

旧原型为兼容 4.1.140，会在会话关闭后补四项界面默认值。这是已知的版本特例。正式适配器须把这类修补记录为可审计差异，不能静默泛化到其他版本。参见[官方 CLI 并发与持久化说明](https://prodocs.lceda.cn/cn/api/guide/cli.html)。

## 实测和接口边界

| 工作 | 接口 | 状态 |
| --- | --- | --- |
| 选择和回读 | pcb_SelectControl.doSelectPrimitives / getAllSelectedPrimitives_PrimitiveId | 无头副本选中真实线段，回读同一 ID |
| 定位和高亮 | dmt_EditorControl.zoomToSelectedPrimitives、pcb_Net.highlightNet / unhighlightNet | 返回有效视口，高亮及取消均成功。尚未验证可见窗口交互 |
| 制造文件 | pcb_ManufactureData.getGerberFile / getBomFile / getPickAndPlaceFile | 真实导出到内存，ZIP 12 项、BOM 526 字节、坐标表 1526 字节。文件大小随内容和时间变化 |
| 内置 DFM | pcb_Dfm.getDfmAvailability | 实测 available=false，原因 NOT_PRIVATE。[官方 checkDfm](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_dfm.checkdfm.html) 仅私有化构建可用，记录 unavailable |
| 自动布局与布线 | pcb_Document.startAutoLayout、布线 JSON / SES 导入导出 | 仅确认签名，不承诺可用的全自动布线。先规划候选区域并保留锁定区 |
| 下单 | getPcbOrderUrl / getSmtComponentsOrderUrl | 只查文档，未调用。[PCB 接口](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_manufacturedata.getpcborderurl.html)会跳过 DRC，本机 SMT 接口说明会跳过器件标准化。默认不注册为 Agent 工具 |

**复现探针。** 在项目根目录执行。已有本机 runs/01 时可跳过首行，空目录克隆则先生成 Phase 0 测试工程。

```powershell
python -m wishpcb run cases/01.json runs/01
python -m probes.jlc runs/01/board/board.eprj3
```

[本机返回摘要](../evidence/jlc-probe.json)中，focus.readBack 和 focus.highlight 为真。PCB、BOM、坐标表覆盖同样 3 个位号。两张 CSV 实际均为带 BOM 的 UTF-16LE 制表符文本，BOM 未展开前是两组。H1 为非贴片，R1、R2 为贴片。ZIP 检查 CRC、板框与两面铜文件存在性，未解析所有层图形。探针仅适用专用目录下的小型单板快照、默认英文列、全量装配，每个导出限 2 MB。只输出摘要，未保存可下单资料。原件和副本文件哈希保持不变。

## 制造交付条件

- **手焊**。以封装可操作性、是否需要特殊工艺、焊接顺序、替换难度和采购量给出理由。价格缺失时保留 BOM，但不宣称已算最低成本。
- **SMT**。分别列出贴片、后焊、明确不装和待核对的位号。对表目标为该版本的装配集合。还需核验封装原点、坐标单位、角度、底面镜像、极性和工厂实际匹配结果。当前只完成基础对表。
- **DFM**。本地几何和工艺预检独立标示来源及规则版本。外部结果记录报告与对应文件摘要，换版后作废。不可用时只显示待厂商复核，不能把 DRC 成功折算为 DFM 通过。
- **外发**。模型、商城与工厂分别授权。默认只读本地资料，按需只发送用户允许的最少字段。查单个料号、上传整份 BOM、生成下单链接、提交订单分别处理。比赛首版以本地资料和人工交接为止，不自动付款。
