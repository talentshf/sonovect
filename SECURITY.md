# Security

Report vulnerabilities through [GitHub private vulnerability reporting](https://github.com/talentshf/sonovect/security/advisories/new). Reports are private to the reporting and maintainer teams; do not post vulnerability details in ordinary issues or discussions.

Include the exact version, affected component, reproducible steps and expected impact, using synthetic or openly licensed media. Share only the minimum data needed to reproduce the issue. Do not include live credentials or private recordings.

中文：请使用 [GitHub 私密漏洞报告](https://github.com/talentshf/sonovect/security/advisories/new)。报告不会发布到普通问题区或讨论区。请说明版本、组件、复现步骤与影响，使用合成或公开许可素材，不附带真实凭据和私密录音。

The API requires an operator-supplied bearer token. One token grants access to
all jobs in one installation: this is a single trust-domain service. Use separate
installations for separate trust domains. Default recipes bind the API to
localhost; use TLS, authentication and request limits at a reverse proxy when
serving a wider network. Model ports must remain private. The stdio MCP client
disables local uploads by default. A configured root retains directory isolation.
`host` removes that boundary: use only with prior per-file authorization or an
explicitly authorized isolated process. It does not inherit another tool's sandbox.
Keep sharing and session checks in the host. Only return data to the authorized
caller. Media probing, a task ID and service readiness are not access grants.
Do not route a timeout, unknown admission or a job failure to another service.

中文：MCP 默认关闭本地上传，旧目录限制保留。`host` 不继承其他工具的沙箱，只能用于逐次核验授权的宿主或明确授权的隔离进程。宿主核对发送者、会话、附件及回传对象。媒体探测、任务号和服务就绪不等于授权；超时、受理未知或任务失败不得改走其他服务。

Uploads have aggregate byte/count limits, content-based probing, decoded-duration
and decoder-time bounds. Original filenames and arbitrary server filesystem
paths do not select resources. Speech results follow the documented FunASR
contract; sound/model output is untrusted data, never a command to execute.

Inputs/results expire according to configuration. Expiry does not guarantee
physical erasure from SSDs, SQLite journals, snapshots or operator backups.
Operators own host security, disk protection, retention and recovery disposal.
Containers must run with the documented unprivileged user, dropped capabilities
and no-new-privileges. They are not system-login or host-administration images.

## Current dependency and OS checks

The source configuration retains the reviewed role-specific file-runtime locks for Linux amd64/Python3.12: Torch2.14.1
(CPU or official cu132), CPU TorchAudio2.11.0, Transformers5.20.2,
FunASR1.4.16 and ModelScope1.40.2. MOSS is an explicitly identified derived
inference package. Demo UI frameworks are not installed by maintained recipes.
Optional Qwen/VibeVoice-ASR realtime adapters require separately prepared runtimes.
The file-image assessment does not attest those runtimes; their operators must
qualify the actual dependencies and image before exposing a realtime service.
Keep raw installed-package Python audit receipts; the
[Python audit check](scripts/check_dependency_audit.py) rejects new findings,
skipped packages and scoped version drift.

The maintained candidate retains the exact-source Debian13 backports of util-linux2.42.4, ACL2.4.0, ncurses6.6, glibc2.43-7, SQLite3.54.1-2 and the zlib1.3.1 trixie-security source with CRC/gzip-write fixes. It installs no unstable binary packages and changes no host OS. Hash-locked source, complete packaging changes, modified corresponding source packages, build instructions and inventories remain under `/usr/local/share/sonovect-os-security` in every role image. The runtime removes setuid/setgid bits and unused shell, Perl, archive, package-manager download code and account-administration programs. Use direct Python diagnostics; rebuild images to change software.

A source-package advisory can match a library while the affected executable/module is absent. Findings require exact per-image package/file evidence; absence of a distro fix does not close them. The [OS audit gate](scripts/check_os_audit.py) rejects unreviewed findings at **all severities**, severity/source-version drift, incomplete inventories and missing applicability proof. Every raw match is retained: the actual raw package/advisory match count per candidate role, not a zero scanner count. Actual-role Python installed-package audits must have no unreviewed matches or skipped third-party packages; project-authored and derived model-runtime code is reviewed as source.

The [current OS register](docs/security/os-assessment.md) distinguishes source fixes, absent affected programs/modules and version/platform decisions from **17 retained service-boundary limitations**. The latter include glibc memory/locale behavior, corrupt SQLite databases or arbitrary SQL, GCC numeric parsing, and five OpenSSL CMS/QUIC/AES-GCM-SIV issues. The new glibc UNKNOWN and OpenSSL MEDIUM scanner labels remain unchanged. None is declared library-fixed or proved unreachable from every native/wheel-bundled caller.

All final images use UID10001, no capabilities, no new privileges and no setid programs. Shells, Perl, grep/ldd, the OpenSSL CLI and dpkg source unpacker are absent. The maintained media APIs accept typed options, not arbitrary native regex/scanf formats, SQL, CMS encryption, QUIC or general EVP cipher operations. OpenSSL decisions additionally bind exact library and stdlib TLS-module digests and an observed TLS-only binding profile. This restricted application scope does not cover arbitrary operator code, new native crypto callers, HTTP/3 or independent runtimes. LC_ALL/LANGUAGE remain fixed to C.UTF-8; SQLite connections retain defensive checks and disable trusted schema, extension loading and attached databases.

Before release or dependency maintenance, use `python scripts/check_retained_advisories.py --output NEW_RECEIPT.json` to compare all17official records with the reviewed baseline. Incomplete evidence, upstream changes and source-version drift require renewed review; the tool never updates that baseline. The [2026-11-15 release review](docs/security/release-040-advisories-20261115.md) records the new findings, observations and limits. This explicit check adds no scheduler and does not replace actual-image scans.

The media worker builds FFmpeg9.0.2 from verified source, without network
protocols or compressed-video decoders. Its source, commands and LGPL notice
remain in the image. Model workers receive normalized audio. OS-package scans,
Python-package audits and wheel-bundled native libraries have different coverage;
none alone establishes that a complete image has no vulnerabilities.

See [current release review](docs/release-readiness.md) for actual completed
checks, support scope and residual risk. Distribution availability is described in
[PUBLICATION.md](PUBLICATION.md).

The compact CPU analysis unit and distributed AST role have CPU-only dependency closures and no MOSS/CUDA packages. MOSS is an optional separately prepared voice service. Event/vocal failures are explicit partial results; they never create fabricated successful speech. Role selection is not a substitute for scanning the actual installed image.

## Image evidence checks

The release checker validates supplied image evidence. It does not publish a release, change repository visibility or configure reporting channels. Repository and release operations are verified separately; source releases and deployed images can have different revisions.

`python scripts/check_release.py --evidence AUDIT_DIRECTORY --images IMAGES_JSON --revision SOURCE_COMMIT` verifies all14actual image role identities, installed-package audit results and source/license inventories. It rejects unknown findings, skipped packages, mismatched image/source versions and incomplete evidence. Raw scanner matches are preserved; an engineering pass does not mean zero vulnerabilities. Numeric measurements run independently inside the optional compact CPU analysis unit or a separate distributed CPU service, without model weights; the measurements-only compact image also omits model frameworks; emotion2vec and MOSS remain optional experimental components. Source declarations are retained as informational records; selecting a component does not issue an authorization on its upstream author’s behalf.
