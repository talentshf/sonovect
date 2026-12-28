# Changelog

## Unreleased

## 0.5.1

- Recheck model file contents on every verification. A rewrite can keep the same length and timestamps, so metadata alone cannot establish that the file is unchanged. Repeated checks of large models may take longer.
- 每次校验都重新读取模型文件。修复同长度改写且时间戳未变时可能沿用旧结果的问题。反复校验大模型可能需要更长时间。

## 0.5.0 — 2026-12-27

- Explicit MCP input policy, shared file checks and bounded batch uploads; CLI and MCP recovery receipts and local diagnostics. No job schema or default permission expansion. [Migration and limitations](docs/release-v0.5.0.md).
- MCP 显式输入策略、单文件与批量共用预检和上传、客户端诊断及任务恢复回执。保留原任务合同，不自动扩大权限。可选显卡调度接口默认不启用。

## 0.4.1 — 2026-11-15

- Refresh compatible certificate, upload-parser, validation and CLI dependency patches across maintained runtime locks; keep model-framework and protocol major versions at their qualified baseline.

- Backport the five November OpenSSL fixes from its official 3.5 branch; include upstream regression tests and corresponding source, run the package test suite, and qualify actual installed library bytes instead of relying on a TLS-only applicability exception.
- Retire the obsolete 0.3 runtime overlay and its duplicate transport lock. Full role Dockerfiles remain the maintained build path.

## 0.4.0 — 2026-11-15

- Require OpenTelemetry API1.45.2 in maintained locks and MCP clients; assess newly observed OS findings against exact image evidence, remove unused crypto/source-unpacking CLI code, and retain explicit upstream limitations.

- Include the channel-selection filter in the bounded FFmpeg build and verify independent stereo decoding in each maintained media image, closing a gap exposed by actual-image qualification.
- Add standard OpenAI file transcription, English translation and audio-input text Chat Completions; retain source transcripts separately from translations and sound answers.
- Add shared-model OpenAI transcription sessions with manual commits or optional neural CPU speech endpoints, real file-stream deltas, Deepgram file/final-turn WebSockets, FunASR offline PCM turns, HF audio classification and an optional official-library Wyoming bridge.
- Make ordinary STT lightweight: no speaker features, forced alignment or optional analysis unless requested; keep the recognition model resident for30 idle minutes. Re-listen without vocabulary context when a context echo is suspected.
- Support independent speech/speaker intervals, supplied-text alignment, raw AudioSet classes, sound measurements, configured audio understanding and up to8 independent channels. Keep experimental voice/emotion outputs distinct.
- Add a pinned, text-only Qwen2.5-Omni Thinker using the existing model runtime. Its audio frontend follows the native processor, bounds padding to the input and avoids unused vision/generation processors; GPU ownership is handed off and released per request.
- Persist speech before auxiliary work, preserve successful sources/stages across retry, bound queue admission, expose replayable task events and signed completion delivery. Native client waiting consumes SSE rather than polling.
- Split client/server dependencies, expand CLI/MCP processing options and document supported protocol subsets and unavailable confidence/diagnostics. Old experimental realtime protocols require explicit selection.

## 0.3.0 — 2026-11-09

- Retain the newly observed low-severity GCC parser finding as an explicit residual service limitation, bound to the exact library and observed restrictions; do not claim a library fix or decoder unreachability.

- Add pinned VibeVoice Streaming 1.5B assets and a native realtime route with stateful 16kHz-to-24kHz resampling, checkpoint-specific chunk/lookahead buffering, tail flushing and session-local speaker segments.
- Document VibeVoice 1.5B as an on-demand alternative, disable automatic container restart and retain the default Qwen file route.
- Add an opt-in VibeVoice vLLM file backend with bounded duration, recording-local speakers and sentence-only timing; preserve the durable job and compatible result flows.
- Add authenticated Qwen live PCM sessions and `sonovect stream` for WAV or raw PCM stdin. The isolated optional upstream SDK runtime supplies revisable text and a final tail flush; timestamps, speakers, session resumption and Sayflit UI are not provided. No model/GPU/deployment qualification is implied.
- Declare the WebSocket transport in the test and isolated realtime runtimes, so clean installations can exercise the service and CLI without relying on host packages.

## 0.2.0 — 2026-11-07

- Rebuild fixed SQLite 3.54.1 and Debian security zlib sources; retain CRC fixes, remove unused APT download code and disable build-time APT retries. Refresh exact-source advisory decisions and retain the remaining explicit service boundaries.

- Add an opt-in single-file DashScope-compatible asynchronous interface with controlled HTTPS inputs, durable engine-bound tasks, signed results and preserved word evidence. Native speech and analysis results remain separate.
- Add a deployment overlay and report pinned segmentation model revisions for compatible admission. No runtime upgrade or public network route is implied by these source changes.

## 0.1.1 — 2026-11-01

- Update hydra-core to 1.3.8 for the current upstream advisory and qualify the new gettext locale limitation with fixed C locale and checked image evidence.

- Add safe readiness failure codes and authenticated component diagnostics, including GPU device access failures, worker presence and optional-service warnings.
- Preserve expected readiness failures in CLI, MCP and container checks; support older servers and retain existing 200/503 semantics.
- Bound and parallelize provider discovery, cap responses, distinguish GPU probe failures and reap timed-out probe processes. Model inference and job recovery behavior are unchanged.


## 0.1.0

First Sonovect release candidate.

- Local audio/video-soundtrack ASR with FunASR CPU and Qwen3-ASR GPU routes.
- Durable tasks, timestamps, anonymous speakers and FunASR-compatible JSON, text and SRT.
- Independent AST events, optional experimental emotion2vec/MOSS vocals and weight-free pitch/energy.
- Selected-only model downloads and loading; offline inference after preparation.
- Compact deployment with two base containers, an optional CPU analysis container and independently optional MOSS; distributed recipes remain available.
- One HTTP/CLI/MCP task workflow, a portable agent skill, bilingual setup guides and dated benchmark references.

See [publication status](PUBLICATION.md) for availability.
