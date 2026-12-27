# 0.5.0 dependency review — 2026-12-27

This is a source review, not an image receipt. [Rules](../../providers/speech/shared/os-security/advisory-policy.json) link individual records and require the exact package source and severity. The release gate also requires fresh results from each actual role. Keep the unmodified raw matches, including UNKNOWN and distribution matches for backported code.

## Changes from the 0.4.1 baseline

All twelve retained Debian tracker pages changed. We reviewed the current distribution tables, notes and affected interfaces; we do not attribute all changes to distribution churn. Debian marks glibc 2.44-7 fixed for CVE-2026-84243, CVE-2026-100290 and CVE-2026-115819. These leave the retained list. Language restrictions and the exact library check for the two previously UNKNOWN findings remain. For the newer glibc reports (145112, 146837, 146838 and 148716), use 2.44-7, not 2.44-6. Rebuild with the stable distribution compiler. The build does not install sid binary packages.

* SQLite 3.55.0-1 incorporates the reviewed upstream fixes recorded for that release. It does **not** resolve the FTS5 findings CVE-2026-152923 and CVE-2026-154739 through 154742. No supported job uses full-text search. Omit FTS5 and only its initializer from the package symbol list. Check the actual compile option, registered modules and an in-memory virtual-table request. Do not use these packages as general Debian replacements.
* Rebuild xz-utils 5.8.5-2 and libseccomp 2.6.2-2 from source for the temporary Debian records. This does not patch the host runtime or its seccomp implementation. Pin the trixie security packages for zstd and shadow. For CVE-2026-91094 require HIGH, not the prior UNKNOWN, and keep the source-unpacker absence test. For Perl require both interpreter and individual module absence. For PAM check the distribution packaging conclusion against the actual absence of libeconf and its library reference.
* The [December OpenSSL bulletin](https://openssl-library.org/news/secadv/20261222.txt) excludes branch 3.5 from CVE-2026-121481. The [source lock](../../providers/speech/shared/os-security/openssl-source-lock.json) applies the other two 3.5 branch repairs to Debian 3.5.10 security sources. The upstream CHANGES.md entry does not apply to that tarball; omit only this documentation diff, retaining code and tests. Earlier repairs are part of the newer source. Require the upstream suite, both peer-address probes, receipt/lock equality and actual library hashes. Old patch files are historical, not extra patches to apply.
* File inference roles move to filelock 4.3.0 and Transformers 5.25.0. Their resolved locks include the compatible Hub and kernels dependencies. Do not enable untrusted model code or mutable model downloads. No optional realtime runtime is qualified by these decisions.

## Residual limitations

The [retained tracker baseline](retained-advisories.json) has ten entries. Seven glibc limitations remain: application glob limits (2010-4756), regex recursion (2018-20796, 2019-9192) and the four disputed process-local issues (2019-1010022 through 1010025). No caller-supplied glob, native regex or executable is accepted. The SQLite 2021-45346 record remains open; the store does not accept arbitrary SQL or database uploads. See the [earlier assessment](os-assessment.md) for the original reasoning, not current package versions.

Debian still marks gcc-14 14.2.0-19 vulnerable for [numeric parsing](https://security-tracker.debian.org/tracker/CVE-2026-115456) and [failed stream writes](https://security-tracker.debian.org/tracker/CVE-2026-125709). The latter is a new MEDIUM limitation, not a library repair. Repeated failed byte writes in C++ may cause memory corruption or denial of service. The supported API selects neither an arbitrary native output stream nor an output destination. Keep bounded service-owned storage with headroom and stop writes on capacity or I/O errors. Both decisions require the exact libstdc++ binary and the restricted non-root, no-privileges, no-shell/compiler profile. This does not establish unreachability inside every wheel, codec, custom plugin or out-of-scope native tool. Reassess before changing the binary, storage contract or exposed operations.

中文：本次按实际版本、功能是否编入、运行边界分开复核。安全更新不代表扫描零命中。十项保留限制中新增一项 C++ 文件流写入失败风险，未声称库已修复。镜像逐角色检查、主机安全、模型推理和设备验收分别取证。

## gcc-14 follow-up · 2026-12-27 23:40 UTC

Only the two gcc-14 pages changed. Debian lists unstable fixes for CVE-2026-115456
and CVE-2026-125709 at 14.4.0-4 and 14.4.0-6 respectively. Neither applies to
the pinned trixie 14.2.0-19. Both findings remain open; `no-dsa` is not a fix.

* **Parsing:** the authenticated file API bounds uploads and validates structured
  options (`sonovect/api.py`, `sonovect/models.py`). It does not expose a native
  buffer range for `std::from_chars`. Native decoders still process caller data.
* **Writes:** the service assigns job paths and temporary files (`sonovect/store.py`,
  `sonovect/media.py`). Callers cannot select a local C++ stream or direct repeated
  writes after failure. Storage headroom and stopping on I/O failure remain required.

Replaying the two [audit rules](../../scripts/check_os_audit.py) against retained
image facts confirmed the pinned library and restricted profile. Neither rule
accepted a changed library, root UID, disabled privilege protection or compiler
headers. Keep both service-boundary decisions, not a general exemption for native
code. The other eight tracker entries matched their previous review.

中文：Debian 的两个修复版本均不适用于当前固定版本。文件接口限制上传、校验参数，
由服务分配本地路径；不能据此排除解码库内部风险。复验原镜像记录后保留两项限制，
仍要求存储有余量、写入失败时停止。其余八项公告未变。
