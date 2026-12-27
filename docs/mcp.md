# MCP integration

Product version **0.5.0**; maintained dependency lock **MCP Python SDK 2.3.0**. The server runs with `sonovect-mcp` over stdio and calls the same `/v1` HTTP task service. For executable configuration, authentication, skill installation and a complete example, use [agent setup](agent-setup.md) / [中文接入指南](agent-setup.zh-CN.md).

Use native secure settings for the executable, `SONOVECT_URL` and one of `SONOVECT_TOKEN` or `SONOVECT_TOKEN_FILE`. The process reads its connection policy at startup: no settings means no local uploads, an existing valid root remains restricted, and `host` requires explicit authorization, no root and seekable FFprobe. See [migration](agent-setup.md#2-register-the-mcp-server) before enabling host access. Tool arguments cannot change this policy. / 进程启动时读取连接策略；未配置时关闭本地提交，原有目录继续受限。启用 `host` 前须验证宿主授权与探测条件，不能通过工具参数自行授权。

| Tool | Inputs | Result |
| --- | --- | --- |
| `sonovect_diagnostics` | none | Local policy/probe, installed, running and server versions, readiness; no paths or credentials |
| `sonovect_ready` | optional strict boolean `details=false` | Readiness report, including expected not-ready reasons |
| `sonovect_capabilities` | none | Current capability object |
| `sonovect_transcribe` | local path, optional language/prompt/idempotency key | Text plus durable task ID in one call |
| `sonovect_submit` | paths and shared strict job options; optional idempotency key | Task metadata/ID |
| `sonovect_status` | job_id | State and source details |
| `sonovect_result` | job_id, layer=result/analysis/translation/manifest/evidence/attempts/notification, format=json/text/srt | Original result inside `data` |
| `sonovect_cancel` | job_id | Current/cancelled state |
| `sonovect_retry` | job_id | Explicit requeued state |

Only the speech layer supports text/SRT; other layers require JSON. `measure_voice`, `analyze_sound`, `analyze_voice` default false and are independent. Query capability discovery first. Use one-call `sonovect_transcribe` for ordinary speech; for longer work keep the returned ID and query that task, never silently resubmit. CLI waiting uses replayable SSE. Diagnostics use stderr and stdout is reserved for protocol messages. All tools declare input/output schemas and action annotations.

The project-owned [skill](../skills/sonovect/SKILL.md) and its [workflow](../skills/sonovect/references/usage.md) explain functional choices and reading results. The skill uses configured MCP tools or CLI; [installation](agent-setup.md#3-install-the-skill) is separate from installing the Python client. This release supports stdio, not an unauthenticated HTTP MCP transport.

A `not_ready` report is a successful diagnostic tool result. It does not submit audio, load models or authorize repairs. See [readiness](readiness.md) for failure codes, authentication, optional warnings and old-server fallback.

`sonovect_submit` exposes independent transcription, timestamps, speakers, speech activity, classification, environment/vocal/measurement analysis, `translate_to`, `translation_context`, `audio_question`, supplied `alignment_text`, `channel_mode` and optional allowlisted callback selection. Disable `transcribe` for independent sound processing or supplied-text alignment. These tools use deployment capability checks and do not configure models or callback receivers.

Execution errors use `isError=true` with a JSON text receipt, not a successful `data` object. See [recovery](release-v0.5.0.md). An error with a `job_id` calls for checking that original job, even on 408 or 503. / 工具失败时读取 JSON 错误回执；即使返回 408 或 503，有任务号也要先查原任务。
