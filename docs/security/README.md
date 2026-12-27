# Security evidence

- [0.5.0 source review](advisory-review-20261227.md): rebuilt libraries, disabled extensions, retained restrictions and role locks.

- [0.4.1 OpenSSL source fixes](release-041-advisories-20261115.md): official 3.5 fixes, upstream tests and actual-library verification.

- [v0.2.0 dependency update](release-020-advisories-20261107.md): fixed SQLite/zlib sources, removed APT entry points, retained Perl absence and manually reviewed page changes.
- [OS advisory assessment](os-assessment.md): exact source versions, individual advisory decisions and retained service-boundary limitations.
- [ASR runtime advisory review](asr-runtime-advisories-20261102.md): new SQLite/C++ findings, actual caller/connection/export evidence and qualification limits.
- [Machine-readable OS policy](../../providers/speech/shared/os-security/advisory-policy.json): scoped proof predicates, with raw matches retained.
- [Retained advisory snapshots](retained-advisories.json) and [explicit drift check](../../scripts/check_retained_advisories.py): require renewed review when official records or accepted source versions change; never auto-accept findings.
- [Python audit policy](dependency-dispositions.json): current accepted exception list is empty; unknown/skipped findings fail.
- [Media build](media-build.json): pinned decoder build and scope.
- [Component source declarations](model-sources.json): dated fixed-source evidence; component information is separate from functional qualification.
- [Release readiness](../release-readiness.md): current candidate acceptance and limits.

An absent-code disposition requires actual per-image file evidence. Source repairs, absent code and accepted service-boundary limits are distinct. No single scanner covers all upstream source, bundled native libraries or the host.
