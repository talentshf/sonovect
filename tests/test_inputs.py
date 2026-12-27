"""Synthetic, transport-counted local input tests. Never contact a real service."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from sonovect.client import Client
from sonovect.mcp_server import create_server
from sonovect.receipts import Failure

JOB = "1" * 32
MODE = "SONOVECT_MCP_INPUT_MODE"
ROOT = "SONOVECT_MCP_INPUT_ROOT"


class Inputs(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.root = self.base / "allowed"
        self.root.mkdir()
        self.audio = self.root / "中文 音频"
        with wave.open(str(self.audio), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", ""))
            stream.writeframes(bytes(3200))
        self.data = self.audio.read_bytes()
        self.other = self.base / self.audio.name
        self.other.write_bytes(self.data[:-2] + b"AB")
        self.limits = {"max_files": 2, "max_upload_bytes": 2 * len(self.data)}
        self.posts, self.gets = [], []
        self.client = Client(token="fixture", transport=httpx.MockTransport(self.handle))
        self.addCleanup(self.client.close)

    def handle(self, request):
        if request.method == "GET":
            self.gets.append(request.url.path)
            if request.url.path == "/v1/models":
                return httpx.Response(200, json={"data": [{"id": "test"}]})
            if request.url.path == "/v1/capabilities":
                return httpx.Response(200, json=self.limits)
            return httpx.Response(200, json={"id": JOB, "status": "queued"})
        self.posts.append(request.read())
        if request.url.path.endswith("transcriptions"):
            return httpx.Response(200, json={"text": ""}, headers={"X-Sonovect-Job-ID": JOB})
        return httpx.Response(202, json={"id": JOB, "status": "queued"})

    def test_batch_limits_are_required_once_before_upload(self):
        with self.assertRaises((ValueError, Failure)):
            self.client.submit([])
        self.assertEqual(self.gets, [])
        with self.assertRaises(Failure):
            self.client.submit([self.audio] * 3)
        self.limits["max_upload_bytes"] -= 1
        with self.assertRaises(Failure) as exc:
            self.client.submit([self.audio, self.other])
        self.assertEqual(exc.exception.receipt["index"], 2)
        self.limits["max_upload_bytes"] = len(self.data) - 1
        with self.assertRaises(Failure):
            self.client.transcribe(self.audio)
        self.assertEqual(self.posts, [])
        self.limits["max_upload_bytes"] += 1
        self.client.submit([self.audio])
        self.client.transcribe(self.audio)
        self.assertEqual((self.gets.count("/v1/capabilities"), len(self.posts)), (5, 2))
        for broken in [None, True, 0, -1, "12"]:
            self.limits["max_files"] = broken
            with self.assertRaises(Failure):
                self.client.submit([self.audio])
        self.assertEqual(len(self.posts), 2)

    def test_nonlocal_empty_missing_special_or_unreadable_stops_batch(self):
        empty = self.root / "empty"
        empty.touch()
        pipe = self.root / "fifo"
        if hasattr(os, "mkfifo"):
            os.mkfifo(pipe)
        for bad in (empty, self.root, pipe, os.devnull, self.base / "unmounted", "https://invalid.example/audio", ""):
            with self.assertRaises(Failure) as exc:
                self.client.submit([self.audio, bad])
            self.assertEqual(exc.exception.receipt["index"], 2)
        with patch("os.open", side_effect=PermissionError), self.assertRaises(Failure):
            self.client.submit([self.audio])
        self.assertEqual(self.posts, [])

    def test_changed_object_cannot_be_uploaded_and_handle_is_closed(self):
        handles = []

        def mutate(*args, files, **kwargs):
            source = files[0][1][1]
            handles.append(source)
            change()
            source.read(99999)
            self.fail("changed file accepted")

        for change in [lambda: self.audio.write_bytes(self.data + b"more"),
                       lambda: self.audio.write_bytes(b"short"), lambda: self.other.replace(self.audio)]:
            self.audio.write_bytes(self.data)
            with patch.object(self.client.http, "stream", side_effect=self._intercept(mutate)), self.assertRaises(Failure):
                self.client.submit([self.audio])
            self.assertTrue(handles[-1].closed)
        self.assertEqual(self.posts, [])

    def _intercept(self, upload):
        original = self.client.http.stream
        return lambda method, *args, **kw: (upload if method == "POST" else original)(method, *args, **kw)

    def call(self, env, tool, **arguments):
        settings = {k: v for k, v in os.environ.items() if k not in {ROOT, MODE}}
        with patch.dict(os.environ, {**settings, **env}, clear=True):
            return asyncio.run(create_server(self.client).call_tool("sonovect_" + tool, arguments)).structured_content

    def refused(self, env, tool, **arguments):
        count = len(self.posts)
        with self.assertRaises(ToolError) as exc:
            self.call(env, tool, **arguments)
        self.assertEqual(len(self.posts), count)
        message = str(exc.exception)
        self.assertNotIn(str(self.base), message)
        self.assertTrue(message.startswith("{"), message)
        return json.loads(message)

    def test_mcp_configuration_denies_without_disabling_reads(self):
        for env in [{}, {MODE: "disabled"}, {MODE: "disabled", ROOT: str(self.root)},
                    {MODE: "host", ROOT: str(self.root)}, {MODE: "restricted"}, {MODE: ""},
                    {MODE: "other"}, {ROOT: ""}, {ROOT: str(self.audio)}, {ROOT: str(self.base / "gone")}]:
            expected = "input_disabled" if not env or env.get(MODE) == "disabled" else "invalid_input_configuration"
            for tool, args in [("submit", {"paths": [str(self.audio)]}), ("transcribe", {"path": str(self.audio)})]:
                self.assertEqual(self.refused(env, tool, **args)["code"], expected)
            self.assertEqual(self.call(env, "status", job_id=JOB)["id"], JOB)
        self.refused({}, "submit", paths=[str(self.audio)], mode="host")
        self.refused({}, "submit", paths=[str(self.audio)], speakers=str(self.audio))
        self.assertEqual(self.gets, ["/v1/jobs/" + JOB] * 10)

    def test_old_root_and_explicit_restricted_are_equivalent(self):
        good = self.root / "alias"
        good.symlink_to(self.audio)
        bad = self.root / "outside"
        bad.symlink_to(self.other)
        for env in [{ROOT: str(self.root)}, {MODE: "restricted", ROOT: str(self.root)}]:
            self.assertEqual(self.call(env, "transcribe", path=str(good))["text"], "")
            self.assertEqual(self.call(env, "submit", paths=[str(good)] * 2)["id"], JOB)
            self.assertEqual(self.refused(env, "submit", paths=[str(good), str(bad)])["index"], 2)
            self.assertEqual(self.refused(env, "transcribe", path=str(self.other))["code"], "outside_input_root")
        self.assertEqual(len(self.posts), 4)

    def media(self, name, *args):
        target = self.base / name
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(self.audio), *args, str(target)], check=True)
        self.limits["max_upload_bytes"] += target.stat().st_size
        return target

    def test_host_seekable_containers_audio_track_and_invalid_batch(self):
        env = {MODE: "host"}
        m4a = self.media("尾置 索引.m4a", "-c:a", "aac")
        raw = m4a.read_bytes()
        self.assertGreater(raw.index(b"moov"), raw.index(b"mdat"))
        fake = self.root / "fake.m4a"
        fake.write_text("not media")
        broken = self.root / "broken.mp4"
        broken.write_bytes(raw[:40])
        video = self.media("silent.mp4", "-f", "lavfi", "-i", "color=s=16x16:d=0.1", "-an", "-c:v", "mpeg4")
        for bad in [fake, broken, video]:
            failure = self.refused(env, "submit", paths=[str(self.audio), str(bad)])
            self.assertEqual((failure["index"], failure["accepted"]), (2, False))
        self.assertEqual(self.refused(env, "submit", paths=[str(m4a)], audio_track=1)["code"],
                         "media_audio_track_unavailable")
        for file in [self.audio, m4a, self.media("audio.mp3", "-c:a", "libmp3lame"),
                     self.media("audio.ogg", "-c:a", "libopus"), self.media("audio.webm", "-c:a", "libopus")]:
            self.assertEqual(self.call(env, "transcribe", path=str(file))["job_id"], JOB)
            self.assertIn(file.read_bytes(), self.posts[-1])
        combined = self.media("video.mp4", "-i", str(video), "-map", "1:v", "-map", "0:a", "-map", "0:a",
                              "-c:v", "copy", "-c:a", "aac")
        self.call(env, "submit", paths=[str(combined)], audio_track=1, timestamps="word", channel_mode="independent")
        self.assertIn(b'"audio_track":1', self.posts[-1])
        self.call(env, "submit", paths=[str(m4a), str(self.audio)], transcribe=False, measure_voice=True)
        self.assertLess(self.posts[-1].index(raw), self.posts[-1].index(self.data))
        self.assertIn(b'"transcribe":false', self.posts[-1])
        self.assertEqual((len(self.posts), self.gets.count("/v1/capabilities")), (7, 11))

    def test_probe_missing_does_not_enable_host_or_break_light_clients(self):
        fake = self.root / "fake.wav"
        fake.write_text("not audio")
        with patch("shutil.which", return_value=None):
            result = self.refused({MODE: "host"}, "transcribe", path=str(self.audio))
            self.assertEqual(result["code"], "media_probe_unavailable")
            self.refused({ROOT: str(self.root)}, "submit", paths=[str(fake)])
            self.call({ROOT: str(self.root)}, "submit", paths=[str(self.audio)])
            with patch.dict(os.environ, {MODE: "disabled"}):
                self.client.transcribe(self.other)
        self.assertEqual(len(self.posts), 2)

    def test_bad_options_and_empty_paths_never_contact_service(self):
        for kwargs in [{"language": "not valid"}, {"prompt": "x" * 4001}, {"idempotency_key": ""},
                       {"idempotency_key": "bad\nkey"}]:
            result = self.refused({ROOT: str(self.root)}, "transcribe", path=str(self.audio), **kwargs)
            self.assertFalse(result["accepted"])
        self.refused({ROOT: str(self.root)}, "transcribe", path="")
        self.refused({ROOT: str(self.root)}, "submit", paths=[])
        self.refused({ROOT: str(self.root)}, "submit", paths=[str(self.audio)], callback_url="http://example.invalid")
        self.refused({ROOT: str(self.root)}, "submit", paths=[str(self.audio)], idempotency_key="a" * 129)
        self.assertEqual((self.gets, self.posts), ([], []))

    def test_diagnostics_separate_local_process_from_service(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from sonovect import __version__
        from sonovect.cli import main

        out = StringIO()
        self.limits["version"] = str(self.base)
        with patch("shutil.which", return_value=None), patch.dict(os.environ, {MODE: "host"}), \
                patch("sonovect.cli.Client", return_value=self.client), redirect_stdout(out):
            self.assertEqual(main(["doctor"]), 0)
        self.assertNotIn(str(self.base), out.getvalue())
        info = json.loads(out.getvalue())
        self.assertEqual((info["input_mode"], info["probe"], info["client_version"], info["mcp_version"],
                          info["server_version"], info["readiness"]),
                         ("host", "unavailable", __version__, None, None, "unknown"))
        self.assertFalse(info["input_configured"])
        self.assertEqual(self.posts, [])

    def test_parent_move_during_probe_cannot_escape_pinned_scope(self):
        folder = self.root / "collection"
        folder.mkdir()
        media = folder / "file"
        media.write_bytes(self.data)
        outside = self.base / "moved"
        probe = subprocess.run
        seen = []

        def move(cmd, **kw):
            response = probe(cmd, **kw)
            if "-i" in cmd:
                seen.append(kw["stdin"])
                folder.rename(outside)
                folder.symlink_to(outside, target_is_directory=True)
            return response

        with patch("subprocess.run", side_effect=move):
            failure = self.refused({ROOT: str(self.root)}, "submit", paths=[str(media)])
        self.assertEqual(failure["code"], "input_changed")
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].closed)

    def test_timed_out_probe_is_local_and_releases_all_descriptors(self):
        probe = subprocess.run
        seen = []

        def bounded(cmd, **kw):
            if "-i" in cmd:
                self.assertEqual(cmd[cmd.index("-protocol_whitelist") + 1], "fd")
                self.assertEqual(cmd[-1], "fd:")
                self.assertLessEqual(kw["timeout"], 10)
                seen.append(kw["stdin"])
                if len(seen) == 2:
                    raise subprocess.TimeoutExpired(cmd, 10)
            return probe(cmd, **kw)

        with patch("subprocess.run", side_effect=bounded):
            failure = self.refused({MODE: "host"}, "submit", paths=[str(self.audio), str(self.other)])
        self.assertEqual((failure["code"], failure["index"]), ("media_probe_timeout", 2))
        self.assertTrue(all(s.closed for s in seen))

    def test_explicit_python_policy_cannot_fall_back_to_unrestricted_cli(self):
        from sonovect.inputs import Policy
        for policy in (Policy("disabled"), Policy("invalid"), Policy("restricted"), Policy("host", self.root)):
            for method, value in ((self.client.submit, [self.other]), (self.client.transcribe, self.other)):
                with self.assertRaises(Failure) as error:
                    method(value, policy=policy)
                self.assertEqual(error.exception.receipt["stage"], "configuration")
        self.assertEqual((self.gets, self.posts), ([], []))

    def test_unconfigured_host_probe_cannot_be_mistaken_for_outage(self):
        with patch("shutil.which", return_value=None):
            for tool, params in [("transcribe", {"path": str(self.audio)}), ("submit", {"paths": [str(self.audio)]})]:
                result = self.refused({MODE: "host"}, tool, **params)
                self.assertEqual(result["code"], "media_probe_unavailable")
        self.assertEqual(self.gets, [])
