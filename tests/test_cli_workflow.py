"""Exercise the documented Skill/CLI workflow against the real job API/store.

Only model inference is replaced; this is an interface regression, not an
accuracy evaluation.
"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

from fastapi.testclient import TestClient
import httpx
from sonovect import __version__
from sonovect.api import create_app
from sonovect.cli import main
from sonovect.client import Client
from sonovect.receipts import Failure
from sonovect.config import Settings
from sonovect.worker import Worker


class SpeechOnly:
    def process(self, path, key, options):
        return ({"key": key, "text": "Hello.", "timestamp": [[0, 500]],
                 "sentence_info": [{"text": "Hello.", "start": 0, "end": 500, "spk": 0}]},
                {"key": key, "status": "not_requested", "events": [], "emotions": [], "voice": []})


class CLIWorkflowTests(unittest.TestCase):
    def test_lost_receipt_recovers_same_job_across_endpoints_and_restart(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings = Settings(data_dir=root / "state", token="test-local", backend="funasr", sync_timeout=.02)
            engine = SpeechOnly()
            worker = Worker(settings, engine)
            audio = root / "test.wav"
            with wave.open(str(audio), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", ""))
                stream.writeframes(bytes(3200))
            lost, posts = [], []

            def handle(request):
                response = api.request(request.method, request.url.path, content=request.content,
                                       headers=dict(request.headers), params=request.url.params)
                if request.method == "POST":
                    posts.append(request.url.path)
                    if len(posts) == 1:
                        lost.append(response.json()["id"])
                        raise httpx.ReadError("lost after admission")
                return httpx.Response(response.status_code, headers=response.headers, content=response.content)

            def connect():
                return Client(token=settings.token, transport=httpx.MockTransport(handle))

            with TestClient(create_app(settings)) as api:
                first = connect()
                with self.assertRaises(Failure) as failure:
                    first.submit([audio], idempotency_key="operation-1")
                self.assertIsNone(failure.exception.receipt["accepted"])
                self.assertEqual(len(posts), 1)
                first.close()
            with TestClient(create_app(settings)) as api, patch.object(engine, "process", wraps=engine.process) as infer:
                client = connect()
                self.addCleanup(client.close)
                with self.assertRaises(Failure) as timeout:
                    client.transcribe(audio, idempotency_key="operation-1")
                job = timeout.exception.receipt["job_id"]
                self.assertEqual([job], lost)
                self.assertEqual(timeout.exception.receipt["http_status"], 408)
                self.assertTrue(worker.run_once())
                self.assertEqual(client.status(job)["status"], "succeeded")
                self.assertTrue(callable(getattr(client, "result", None)))
                self.assertEqual(client.result(job, format="text"), "Hello.")
                self.assertEqual(len(posts), 2)
                self.assertEqual(client.transcribe(audio, idempotency_key="operation-1")["job_id"], job)
                with worker.store.connect() as con:
                    self.assertEqual(con.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
                    con.execute("UPDATE jobs SET input_expires=0.1 WHERE id=?", (job,))
                self.assertEqual(client.result(job)[0]["text"], "Hello.")
                with worker.store.connect() as con:
                    con.execute("UPDATE jobs SET expires=0.1 WHERE id=?", (job,))
                with self.assertRaises(Failure) as expired:
                    client.result(job)
                self.assertEqual(expired.exception.receipt["code"], "result_expired")
                self.assertEqual(client.submit([audio], idempotency_key="operation-1")["status"], "expired")
                self.assertFalse(worker.run_once())
                self.assertEqual(infer.call_count, 1)
                new = client.submit([audio], idempotency_key="operation-2")
                self.assertNotEqual(new["id"], job)
                self.assertTrue(worker.run_once())
                self.assertEqual(infer.call_count, 2)

    def test_concurrent_replay_queue_and_failed_job_recovery(self):
        from concurrent.futures import ThreadPoolExecutor
        from sonovect.media import MediaError

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings = Settings(data_dir=root / "state", token="test-local", backend="funasr", max_queued=1)
            engine = SpeechOnly()
            worker = Worker(settings, engine)
            audio = root / "input.wav"
            with wave.open(str(audio), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", ""))
                stream.writeframes(bytes(3200))
            with TestClient(create_app(settings)) as api:
                def handle(request):
                    response = api.request(request.method, request.url.path, content=request.content,
                                           headers=dict(request.headers))
                    return httpx.Response(response.status_code, headers=response.headers, content=response.content)

                client = Client(token=settings.token, transport=httpx.MockTransport(handle))
                self.addCleanup(client.close)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    jobs = list(pool.map(lambda key: client.submit([audio], idempotency_key=key), ["op", "op"]))
                job = jobs[0]["id"]
                self.assertEqual(jobs[1]["id"], job)
                with self.assertRaises(Failure) as full:
                    client.submit([audio], idempotency_key="next")
                self.assertEqual((full.exception.receipt["code"], full.exception.receipt["retry_after"]), ("queue_full", 2))
                with patch("sonovect.worker.prepare_media", side_effect=MediaError("media_decode_failed")) as decode:
                    self.assertTrue(worker.run_once())
                    self.assertEqual(decode.call_count, 1)
                with self.assertRaises(Failure) as failed:
                    client.transcribe(audio, idempotency_key="op")
                receipt = failed.exception.receipt
                self.assertEqual((receipt["job_id"], receipt["accepted"], receipt["http_status"]), (job, True, 503))
                self.assertEqual(client.status(job)["sources"][0]["error"], "media_decode_failed")
                with worker.store.connect() as con:
                    self.assertEqual(con.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
                    con.execute("UPDATE jobs SET input_expires=0.1 WHERE id=?", (job,))
                with self.assertRaises(Failure) as expired:
                    client.control(job, "retry")
                self.assertEqual(expired.exception.receipt["code"], "input_expired_submit_new_job")
                self.assertFalse(worker.run_once())

    def test_submission_polling_layers_formats_and_verified_export(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings = Settings(data_dir=root / "state", token="cli-fixture-token", backend="funasr")
            worker = Worker(settings, SpeechOnly())
            audio = root / "input.wav"
            with wave.open(str(audio), "wb") as stream:
                stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(16000)
                stream.writeframes(b"\0\0" * 8000)
            with TestClient(create_app(settings)) as api:
                def handle(request):
                    response = api.request(request.method, str(request.url), content=request.content,
                                           headers=dict(request.headers))
                    return httpx.Response(response.status_code, content=response.content, headers=response.headers)

                def invoke(*args):
                    out, err = StringIO(), StringIO()
                    with patch("sonovect.cli.Client", side_effect=lambda: Client(
                            token=settings.token, transport=httpx.MockTransport(handle))), \
                            redirect_stdout(out), redirect_stderr(err):
                        code = main(list(args))
                    self.assertEqual(code, 0, err.getvalue())
                    return out.getvalue()

                self.assertEqual(json.loads(invoke("capabilities"))["version"], __version__)
                job = json.loads(invoke("submit", str(audio), "--idempotency-key", "cli-flow"))
                self.assertEqual(job["status"], "queued")
                self.assertTrue(worker.run_once())
                worker.announce()
                self.assertEqual(json.loads(invoke("wait", job["id"], "--timeout", "1"))["status"], "succeeded")
                self.assertEqual(json.loads(invoke("ready"))["status"], "ready")
                same = json.loads(invoke("submit", str(audio), "--idempotency-key", "cli-flow"))
                self.assertEqual(same["id"], job["id"])
                result = json.loads(invoke("result", job["id"]))
                self.assertEqual(result[0]["text"], "Hello.")
                self.assertNotIn("measurements", result[0])
                self.assertEqual(invoke("result", job["id"], "--format", "text"), "Hello.")
                self.assertIn("00:00:00,000 --> 00:00:00,500", invoke("result", job["id"], "--format", "srt"))
                analysis = json.loads(invoke("analysis", job["id"]))
                self.assertEqual(analysis[0]["status"], "not_requested")
                manifest = json.loads(invoke("export", job["id"], str(root / "export")))
                self.assertTrue(manifest["artifacts"])
                self.assertEqual(json.loads((root / "export/result.json").read_text()), result)


if __name__ == "__main__":
    unittest.main()
