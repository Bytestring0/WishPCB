# 大模型如何接入 WishPCB

两条路径共用任务日志、图元匹配、范围审计和嘉立创适配器。可以让 WishPCB 直接调用模型，也可让已有 Agent 使用本地 [MCP 工具](mcp.md)。后者无需在 WishPCB 再配模型。

## 直接调用

`python -m wishpcb providers` 只显示路由。选定 WISH_PROVIDER 后，WISH_MODEL 填服务实际提供的模型 ID。云端服务还需在本机环境中设置 WISH_API_KEY。切换厂商时请同步切换密钥。避免将密钥写进仓库、愿望或命令历史。每次请求只发送内置说明和这一次的原话。调用方须自行确认端点与数据处理条款。

| WISH_PROVIDER | 接口和地址 | 本次验证 |
| --- | --- | --- |
| [lmstudio](https://lmstudio.ai/docs/developer/openai-compat/structured-output) | 本机 1234，Chat Completions，线宽任务带 JSON Schema | 真实本地推理和 EDA 复验 |
| [ollama](https://docs.ollama.com/api/chat) | 本机 11434，原生 /api/chat，非流式 | 模拟协议 |
| [openai](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) | Chat Completions | 模拟协议 |
| [anthropic](https://platform.claude.com/docs/en/api/messages/create) | Messages，仅读取 text 块 | 模拟协议 |
| [gemini](https://ai.google.dev/api/generate-content) | generateContent，模型 ID 不含 models/ 前缀 | 模拟协议 |
| [deepseek](https://api-docs.deepseek.com/) | Chat Completions | 模拟协议 |
| [qwen](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope) | 百炼兼容接口，另填控制台给出的 WISH_BASE_URL，含版本前缀 | 模拟协议 |
| [openrouter](https://openrouter.ai/docs/quickstart) | Chat Completions，填完整路由名 | 模拟协议 |
| compatible 或不设置 | 自定义 Chat Completions，必填 WISH_BASE_URL，密钥可选 | 模拟协议 |

固定预设忽略 WISH_BASE_URL。两个本机预设不发送密钥。自定义地址应指向可信服务，远端只接受 HTTPS，拒绝 HTTP 重定向。当前适配文本 JSON，尚未逐一验证各模型的参数支持、付费范围和实际可用性。模型身份以服务回报及本地加载记录为准。

下面的 PowerShell 示例要求 LM Studio 已启动本地服务且加载了模型。将模型名改为本机标识。任务目录每次选一个新名字。

```powershell
$env:WISH_PROVIDER = 'lmstudio'
$env:WISH_MODEL = 'wishpcb-local-check'
python -m wishpcb job start runs/intent docs/evidence/segment/before.json --wish "请将 MID 整网线宽改到 16mil"
python -m wishpcb job resume runs/intent --compare docs/evidence/local-model/after.json
```

复跑五条固定输入可用 `python -m wishpcb.evaluate runs/score1`。每条最多调用两次模型，云端可能计费。评测只读取仓库中的回读记录。期望状态和提案均吻合才计分，任一项不达标退出码为 1。各任务及 checks.json 留在输出目录。对外分享前应检查服务回报、模型文本和日志，尤其不要直接上传 runs。

## 首次本地模型到工程实验

[模型文件名、时间和执行日志摘要](evidence/local-model/summary.json) · [五条逐项结果](evidence/local-model/checks.json) · [候选回读](evidence/local-model/after.json)

使用社区 MiniCPM5 1B Q8_0、4096 上下文和 LM Studio，实例名 wishpcb-local-check。模型文件名中的其他品牌词不代表调用了对应厂商。本次作为一个本地模型实验，云厂商实测数仍为零。开发中出现过漏提目标、照抄示例和网络名大小写变化，均未用于写入。调试后固定的五条输入属于功能回归，不能推断泛化准确率。

- 两次整网、一次单段提案正确。缺量值未有效追问，换封装未有效拒绝，两次都因输出不合规停在 failed。合计 3/5。
- 另在嘉立创专业版 4.1.140 上，用案例 01 的真实工程运行下列流程。模型抽取 MID 和 16mil，检查计划后才在副本上执行。原始工程哈希保持一致。3 段由 10mil 加宽到 16mil，另外 6 段及原理图不变，4 处关联泪滴变化。
- 保存后重新打开，ERC 返回空列表，DRC 返回 passed 和 0 项违规。格式验证仍有 1 条 COMPANION_MISSING 警告和 2 条 REF_UNVERIFIABLE 信息。尚无可制造性或通电结论。

```powershell
python -m wishpcb job start runs/model-edit runs/01/board/board.eprj3 --wish "请将 MID 整网线宽改到 16mil"
python -m wishpcb job status runs/model-edit
# 仅当网络、图元列表和宽度均符合预期，且状态为 planned 时执行下一条
python -m wishpcb job resume runs/model-edit --apply
```

基线可用 `python -m wishpcb run cases/01.json runs/01` 新建。新建的图元 ID 可能不同。无需模型和桌面端也能对公开记录做离线核对，历史基线与本次实验的快照版本相同。

```powershell
python -m wishpcb review docs/evidence/segment/before.json --net MID --width 16mil --compare docs/evidence/local-model/after.json
```
