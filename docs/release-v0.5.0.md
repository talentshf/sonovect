# 0.5.0 · File admission and job recovery / 文件接入与任务恢复

Source guide, not an image or release receipt. Build all roles from the same revision. Keep the prior client, policy, skill and deployment recovery point until validated. The optional GPU admission extension is off by default and not bundled; standalone builds retain local scheduling. Historical security and inference results do not certify new builds.

## Before enabling uploads

1. Upgrade the client and skill without changing the connection. Check `sonovect doctor`, then run `sonovect_diagnostics` in the actual MCP process. Installed distribution, loaded client, active MCP and service versions may differ. `null` means unverified. Readiness is not inference.
2. Follow [agent setup](agent-setup.md) for `disabled`, `restricted` or `host`. Use host mode only with a trusted attachment binding or an isolated, authorized identity. Restart the connection after changes. Roll back to a known restricted policy or disable uploads if the file or caller cannot be verified. Keep unsafe fallback routes disabled.
3. Use a synthetic input. Files must be local, nonempty, readable and regular. The native client needs positive `max_files` and `max_upload_bytes` from the selected service. No guessed limits. The same open object is checked, rewound and streamed with bounded reads. A locally invalid batch sends no media; a change during transmission aborts the stream but cannot recall bytes already sent. Order and duplicates are preserved. FFprobe uses only the seekable descriptor protocol and allowed formats, with a 10-second timeout per file. Without that support only CLI/restricted clients can use the lightweight signature check. Final decode remains server-side. These checks do not apply to live PCM, remote protocol inputs or exports.

## Receipts

Use `sonovect transcribe FILE --idempotency-key OPERATION --error-json` for short recordings. For long or uncertain durations use `sonovect submit FILE --idempotency-key OPERATION --error-json`, persist `id` immediately, then `sonovect status JOB_ID` and `sonovect result JOB_ID --format text`. Keep time for upload and saving the receipt. Success output is unchanged. On failure read the last stderr line; MCP returns JSON text with `isError=true`. Job states such as partial retain normal stdout and exit 2. Example (synthetic ID):

```json
{"stage":"wait","code":"transcription_failed","accepted":true,"job_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","next_action":"query_job","http_status":503}
```

- `index` is one-based for file errors. Verify caller ownership before fetching any job. A valid job ID outranks status, even 408/503. Wait for queued/running; read available partial outputs and source errors. Retry only on explicit instruction while input exists. Empty speech is not an outage.
- `accepted: null` means unknown. Find the original receipt first. There is no lookup by key. Only a host with a durable operation record and confirmed service deduplication may recover once with the original key, target, exact bytes and options (including order and callback). Never substitute a transcoded copy, silently change a conflicting key, or reuse one key across independent requests. Expired results cannot be restored by replaying the key.
- `queue_full` with explicit rejection can use bounded backoff respecting `retry_after` in seconds. No automatic retries or cloud switching. Only `connect` + `service_unreachable` + `accepted: false` without an ID indicates confirmed pre-submit unreachability. Even then other providers require existing authorization for the content, destination and cost. Never use a health check, timeout, auth failure or unstructured gateway error as proof.

## 中文

这是源码说明，不是镜像发布或推理验收回执。各角色从同一提交构建。独立运行默认使用本地显卡调度，可选扩展另行提供。先保留旧包、配置、技能和恢复点，按[接入指南](agent-setup.zh-CN.md)升级。分别核对安装版本、当前终端、运行中 MCP 及服务版本。身份或来源无法核对时恢复受限设置或关闭输入，不能恢复不安全的备用路线。

文件上传要求目标服务返回有效的文件数和整批字节限制。同一已打开对象完成检查、复位和限量上传；批内本地错误按 `index`（从 1 开始）报告，整批不传，不拆分、不去重。上传中发生变化会中断，已发送字节无法收回。FFprobe 仅允许可定位的文件描述符协议及指定格式，每个文件最多 10 秒；预检不保证最终解码。实时流、远程协议输入及导出不适用。

短录音用 `transcribe`，长任务先 `submit` 保存编号。`--error-json` 在标准错误最后一行给出上方结构；MCP 错误仍标为失败。部分成功等保留原标准输出和退出码 2。有编号先核实会话再查原任务，408、503 也不例外。部分成功保留已有结果，按来源说明失败；无语音不是宕机。只有明确要求且输入尚在才重跑。

`accepted=null` 表示未知，先找原回执。没有按键查询接口。宿主确认原服务支持去重，且原操作键、目标、字节、顺序、参数和回调完全一致时才可同键恢复一次。转码前后不可混用，409 不换键，过期不靠重放恢复，独立新请求使用新键。队列满明确拒绝时按 `retry_after` 秒在预算内退避。只有 `connect`、`service_unreachable`、`accepted=false` 且无编号才表示确认提交前不可达；备用处理还须已有内容、供应方和费用授权。超时、健康检查、认证失败和非结构化错误都不是切换依据。
