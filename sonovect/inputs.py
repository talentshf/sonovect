"""One client-side batch admission boundary for both file endpoints."""
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import json
import os
import shutil
import subprocess
from pathlib import Path
import stat
from urllib.parse import urlsplit

from .media import FORMATS
from .receipts import Failure


@dataclass(frozen=True)
class Policy:
    mode: str
    root: Path | None = None
    root_id: tuple | None = None

    @classmethod
    def configured(cls):
        raw = os.getenv("SONOVECT_MCP_INPUT_ROOT")
        mode = os.getenv("SONOVECT_MCP_INPUT_MODE", "disabled" if raw is None else "restricted")
        if mode == "host" and raw is None:
            return cls(mode)
        if mode in {"restricted", "disabled"}:
            if raw is None and mode == "disabled":
                return cls(mode)
            if raw and raw.strip() and not raw.startswith(("//", "\\\\")) and "://" not in raw:
                try:
                    root = Path(raw).expanduser().resolve(strict=True)
                    info = root.stat()
                    if stat.S_ISDIR(info.st_mode) and os.access(root, os.R_OK | os.X_OK):
                        return cls(mode, root, (info.st_dev, info.st_ino))
                except (RuntimeError, OSError, ValueError):
                    pass
        return cls("invalid")

    def require(self):
        restricted = self.mode == "restricted" and self.root is not None and self.root_id is not None
        direct = self.mode in {"host", "cli"} and self.root is None and self.root_id is None
        if not (restricted or direct):
            code = "input_disabled" if self.mode == "disabled" else "invalid_input_configuration"
            raise Failure("configuration", code, False, action="check_configuration")
        return self

    def host_probe(self):
        # Missing local authorization or probe must win over a network failure.
        self.require()
        if self.mode == "host":
            binary = probe_binary()
            if not binary:
                raise Failure("configuration", "media_probe_unavailable", False, action="check_configuration")
            return binary
        return None


def invalid(code, index):
    return Failure("input", code, False, action="check_input", index=index)


def validate_arguments(paths, key, callback=None):
    if not paths:
        raise Failure("arguments", "invalid_file_count", False, action="check_input")
    if key is not None and (not isinstance(key, str) or not 1 <= len(key) <= 128
                            or not key.isascii() or not key.isprintable() or key != key.strip()):
        raise Failure("arguments", "invalid_idempotency_key", False, action="check_options")
    if callback is not None:
        try:
            url = urlsplit(callback)
            if (url.scheme != "https" or not url.hostname or url.port not in (None, 443) or url.username is not None
                    or url.query or url.fragment or len(callback) > 2000 or any(c.isspace() for c in callback)):
                raise ValueError
        except (TypeError, ValueError):
            raise Failure("arguments", "callback_url_not_allowed", False, action="check_options") from None
    for index, raw in enumerate(paths, 1):
        try:
            name = os.fspath(raw)
            if not name or "\x00" in name or "://" in name or name.startswith(("//", "\\\\")):
                raise ValueError
        except (ValueError, TypeError):
            raise invalid("invalid_local_path", index) from None


def limits(client, count):
    try:
        caps = client.request("GET", "/v1/capabilities", stage="preflight").json()
        files, size = caps["max_files"], caps["max_upload_bytes"]
        if any(type(n) is not int or n <= 0 for n in (files, size)):
            raise ValueError
    except (KeyError, ValueError, TypeError, RecursionError):
        raise Failure("preflight", "invalid_limits", False, action="check_service") from None
    if count > files:
        raise invalid("invalid_file_count", files + 1)
    return size


def identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class Source:
    """A bounded httpx file field. Never reopen the path to read it."""
    def __init__(self, stream, path, info, index, policy):
        self.policy = policy
        self.stream, self.path, self.index = stream, path, index
        self.expected, self.size = identity(info), info.st_size
        self.sent = 0

    @property
    def closed(self):
        return self.stream.closed

    def check(self, uploading=False):
        try:
            # A parent can move while the same inode remains reachable through
            # a new symlink. Recheck the resolved name as well as file identity.
            if (identity(os.fstat(self.stream.fileno())) == self.expected
                    and self.path.resolve(strict=True) == self.path
                    and identity(self.path.lstat()) == self.expected):
                if not self.policy.root:
                    return
                root = self.policy.root.lstat()
                if (root.st_dev, root.st_ino) == self.policy.root_id:
                    return
        except (OSError, RuntimeError):
            pass
        if uploading:
            raise Failure("upload", "input_changed", index=self.index)
        raise invalid("input_changed", self.index)

    def fileno(self):
        self.check(True)
        return self.stream.fileno()

    def seek(self, offset):
        if offset != 0 or self.sent:
            raise Failure("upload", "input_changed", index=self.index)
        self.check(True)
        return self.stream.seek(0)

    def read(self, count):
        self.check(True)
        count = min(count, self.size - self.sent)
        try:
            block = self.stream.read(count)
        except OSError:
            raise Failure("upload", "input_unreadable", index=self.index) from None
        if len(block) != count:
            raise Failure("upload", "input_changed", index=self.index)
        self.sent += count
        self.check(True)
        return block


def open_checked(path, policy, flags):
    # Resolve legitimate in-root links first, then prohibit new symlinks in every
    # component. Anchor the traversal to the root identity selected at startup.
    if not policy.root:
        return os.open(path, flags)
    if os.name != "posix":
        # No dir_fd on Windows. Require a stable file ID and compare the
        # canonical path, root and handle before any content can be read.
        if not path.lstat().st_ino or not policy.root_id[1]:
            raise OSError("file identity unavailable")
        return os.open(path, flags)
    parts = path.relative_to(policy.root).parts
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(policy.root, directory)
    try:
        info = os.fstat(parent)
        if (info.st_dev, info.st_ino) != policy.root_id:
            raise OSError("root changed")
        for part in parts[:-1]:
            child = os.open(part, directory, dir_fd=parent)
            os.close(parent)
            parent = child
        return os.open(parts[-1], flags, dir_fd=parent)
    finally:
        os.close(parent)


def open_source(stack, raw, index, policy):
    try:
        path = Path(raw).expanduser().resolve(strict=True)
        if policy.root and not path.is_relative_to(policy.root):
            raise invalid("outside_input_root", index)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise invalid("not_regular_file", index)
        if not info.st_size:
            raise invalid("empty_audio", index)
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        stream = stack.enter_context(open(path, "rb", buffering=0, opener=lambda name, _: open_checked(path, policy, flags)))
        source = Source(stream, path, info, index, policy)
        source.check()
        return source
    except Failure:
        raise
    except (OSError, RuntimeError, TypeError, ValueError):
        raise invalid("input_unreadable", index) from None


def probe_binary():
    binary = shutil.which("ffprobe")
    if binary:
        try:
            info = subprocess.run([binary, "-hide_banner", "-h", "protocol=fd"], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, env={})
            if info.returncode == 0 and b"-fd " in info.stdout:
                return binary
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def media_header(header):
    # Only a coarse filter for installations without seekable fd support.
    return (header.startswith((b"fLaC", b"OggS", b"ID3", b"\x1aE\xdf\xa3"))
            or header[:4] in (b"RIFF", b"RF64", b"BW64", b"RIFX") and header[8:12] in (b"WAVE", b"AVI ")
            or header[:4] == b"FORM" and header[8:12] in (b"AIFF", b"AIFC")
            or header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free")
            or len(header) >= 4 and header[0] == 255 and header[1] & 224 == 224)


def probe(source, binary, track):
    source.check()
    try:
        if not binary:
            if not media_header(source.stream.read(min(source.size, 16))):
                raise invalid("media_decode_failed", source.index)
        else:
            # stdin is the open regular file, not a pipe. fd: supports seeking
            # (including tail indexes); file, network and playlists are excluded.
            result = subprocess.run([
                binary, "-v", "error", "-protocol_whitelist", "fd", "-format_whitelist", FORMATS,
                "-fd", "0", "-max_streams", "128", "-probesize", "5000000", "-analyzeduration", "5000000",
                "-select_streams", "a", "-show_entries", "stream=codec_name,channels", "-of", "json", "-i", "fd:",
            ], stdin=source.stream, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, env={})
            if result.returncode:
                raise invalid("media_decode_failed", source.index)
            audio = json.loads(result.stdout)["streams"]
            if not audio:
                raise invalid("media_no_audio", source.index)
            if track >= len(audio):
                raise invalid("media_audio_track_unavailable", source.index)
            if not audio[track].get("codec_name") or not audio[track].get("channels"):
                raise invalid("media_decode_failed", source.index)
        source.stream.seek(0)
    except subprocess.TimeoutExpired:
        raise invalid("media_probe_timeout", source.index) from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise invalid("media_probe_failed", source.index) from None
    source.check()


@contextmanager
def inputs(client, paths, policy, track=0):
    host_probe = policy.host_probe()
    remaining = limits(client, len(paths))
    with ExitStack() as stack:
        files = []
        for index, path in enumerate(paths, 1):
            audio = open_source(stack, path, index, policy)
            remaining -= audio.size
            if remaining < 0:
                raise invalid("upload_limit_exceeded", index)
            files.append(audio)
        binary = host_probe or probe_binary()
        for source in files:
            probe(source, binary, track)
        for source in files:
            source.check()
        yield files
