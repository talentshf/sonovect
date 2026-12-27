"""A task receipt outranks transport status. Only synthetic responses here."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import errno
import json
import unittest
import tempfile
import wave
from unittest.mock import patch

import httpx
from sonovect.cli import main
from sonovect.client import Client

JOB = "ab" * 16
SECRET = "/private/never-echo"


class Receipts(unittest.TestCase):

    def setUp(self):
        file = tempfile.NamedTemporaryFile()
        self.addCleanup(file.close)
        self.audio = file.name
        with wave.open(self.audio, "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", ""))
            stream.writeframes(bytes(3200))

    def invoke(self, reply, *args):
        out, err = StringIO(), StringIO()
        self.calls = []

        def handle(request):
            if request.url.path == "/v1/capabilities" and request.method == "GET":
                return httpx.Response(200, json={"max_files": 2, "max_upload_bytes": 5000})
            self.calls.append(request.url.path)
            if isinstance(reply, Exception):
                raise reply
            return reply(request) if callable(reply) else reply

        service = Client(token="fixture", transport=httpx.MockTransport(handle))
        with patch("sonovect.cli.Client", return_value=service), redirect_stderr(err), redirect_stdout(out):
            try:
                rc = main([*args, "--error-json"])
            except SystemExit:
                self.fail("CLI did not return a machine receipt")
        self.assertNotIn(SECRET, err.getvalue())
        self.assertIn(rc, (1, 2))
        if rc == 1:
            self.assertEqual(out.getvalue(), "")
        return json.loads(err.getvalue().splitlines()[-1])

    def test_recover_header_even_on_failed_result_read(self):
        class Interrupted(httpx.SyncByteStream):
            def __iter__(self):
                yield b"{"
                raise httpx.ReadError(SECRET)

        for status, code in [(408, "transcription_wait_timeout"), (503, "transcription_failed"),
                             (200, "response_interrupted")]:
            response = httpx.Response(status, headers={"X-Sonovect-Job-ID": JOB}, **(
                {"stream": Interrupted()} if status == 200 else {"json": {"error": {"code": code, "message": SECRET}}}))
            result = self.invoke(response, "transcribe", self.audio, "--model", "test")
            self.assertEqual((result["job_id"], result["accepted"], result["code"], result["next_action"]),
                             (JOB, True, code, "query_job"))

    def test_only_proven_connect_failure_allows_unreachable(self):
        def refused(request):
            raise httpx.ConnectError(SECRET) from ConnectionRefusedError(errno.ECONNREFUSED, SECRET)

        for reply in [httpx.ReadTimeout(SECRET), httpx.ConnectTimeout(SECRET), httpx.ConnectError(SECRET),
                      httpx.WriteError(SECRET), httpx.Response(503, content=SECRET), httpx.Response(502, json=[]),
                      httpx.Response(503, json={"code": SECRET, "accepted": False}),
                      httpx.Response(200, headers={"X-Sonovect-Job-ID": SECRET}, json={"text": {}})]:
            result = self.invoke(reply, "transcribe", self.audio, "--model", "test")
            self.assertIsNone(result["accepted"])
            self.assertIsNone(result["job_id"])
            self.assertNotEqual(result["code"], "service_unreachable")
        result = self.invoke(refused, "submit", self.audio)
        self.assertEqual((result["stage"], result["code"], result["accepted"]),
                         ("connect", "service_unreachable", False))
        result = self.invoke(refused, "result", JOB, "--format", "text")
        self.assertEqual((result["job_id"], result["next_action"]), (JOB, "query_job"))
        self.assertNotEqual(result["code"], "service_unreachable")

    def test_admission_signals_are_bounded_and_never_retry(self):
        for status, code in [(429, "queue_full"), (409, "idempotency_key_reused_with_different_input"),
                             (401, "authentication_required"), (422, "invalid_options")]:
            response = httpx.Response(status, json={"code": code}, headers={"Retry-After": "2"})
            result = self.invoke(response, "submit", self.audio)
            self.assertEqual((result["code"], result["accepted"]), (code, False))
            self.assertEqual(self.calls, ["/v1/jobs"])
            if status == 429:
                self.assertEqual(result["retry_after"], 2)
        for value in [{"error": "bad"}, {"code": []}, {"code": "queue_full"}, {"code": "service_unreachable"}]:
            self.assertIsNone(self.invoke(httpx.Response(503, json=value), "submit", self.audio)["accepted"])

    def test_async_preserves_id_across_broken_and_terminal_responses(self):
        result = self.invoke(httpx.Response(202, content=b"{", headers={"Location": "/v1/jobs/" + JOB}),
                             "submit", self.audio)
        self.assertEqual((result["job_id"], result["accepted"]), (JOB, True))
        result = self.invoke(httpx.Response(202, json={"id": SECRET, "status": "queued"}), "submit", self.audio)
        self.assertIsNone(result["job_id"])
        for state in ["partial", "cancelled", "failed", "expired", "queued"]:
            def reply(request):
                if request.method == "POST":
                    return httpx.Response(202, json={"id": JOB, "status": "queued"})
                if request.url.path.endswith("/events"):
                    raise httpx.ReadTimeout(SECRET)
                return httpx.Response(200, json={"id": JOB, "status": state})
            result = self.invoke(reply, "submit", self.audio, "--wait")
            self.assertEqual((result["job_id"], result["accepted"]), (JOB, True))
            self.assertEqual(self.calls.count("/v1/jobs"), 1)
            if state != "queued":
                self.assertEqual(result["code"], state)

    def test_invalid_arguments_do_not_echo_inputs(self):
        result = self.invoke(None, "submit", self.audio, "--audio-track", SECRET)
        self.assertEqual((result["accepted"], self.calls), (False, []))

    def test_valid_body_receipt_beats_ambiguous_gateway_status(self):
        for body in [{"job_id": JOB, "code": "transcription_failed"},
                     {"error": {"job_id": JOB, "code": SECRET, "message": SECRET}}]:
            response = httpx.Response(503, json=body)
            result = self.invoke(response, "transcribe", self.audio, "--model", "test")
            self.assertEqual((result["accepted"], result["job_id"]), (True, JOB))

    def test_event_failure_respects_wait_budget_and_returns_original_id(self):
        from sonovect.receipts import Failure
        budgets = []

        def handle(request):
            budgets.append(request.extensions["timeout"]["read"])
            if request.url.path.endswith("/events"):
                return httpx.Response(200, text="data: []\n\n")
            return httpx.Response(200, json={"id": JOB, "status": "queued"})

        client = Client(token="test", transport=httpx.MockTransport(handle))
        self.addCleanup(client.close)
        with self.assertRaises(Failure) as error:
            client.wait(JOB, timeout=2)
        self.assertEqual(error.exception.receipt["job_id"], JOB)
        self.assertLessEqual(max(budgets), 2)

    def test_control_response_cannot_switch_original_job(self):
        for command in ("retry", "cancel"):
            result = self.invoke(httpx.Response(200, json={"id": "b" * 32, "status": "queued"}), command, JOB)
            self.assertEqual((result["job_id"], result["code"]), (JOB, "invalid_job_response"))

    def test_gateway_success_is_not_transcript_or_subtitle(self):
        for fmt in ("text", "srt"):
            for reply in (httpx.Response(200, text=SECRET, headers={"Content-Type": "text/html"}),
                          httpx.Response(200, json={"error": SECRET})):
                result = self.invoke(reply, "result", JOB, "--format", fmt)
                self.assertEqual((result["code"], result["job_id"]), ("invalid_job_response", JOB))
