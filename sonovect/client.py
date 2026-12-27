"""Shared HTTP client for CLI and MCP; no host-specific credential lookup."""
from pathlib import Path
import hashlib
import json
import math
import os
import time
import httpx

from .inputs import inputs, Policy, validate_arguments
from .models import Options
from .receipts import Failure, WaitTimeout, job_id, rejection, response_job, transport_failure
from .auth import token_from_env
from .store import TERMINAL


class Client:
    def __init__(self, url=None, token=None, transport=None):
        self.url = (url or os.getenv("SONOVECT_URL", "http://127.0.0.1:8096")).rstrip("/")
        token = token or token_from_env()
        if not token:
            raise ValueError("SONOVECT_TOKEN is required")
        self.http = httpx.Client(base_url=self.url, headers={"Authorization": "Bearer " + token},
                                 timeout=300, trust_env=False, transport=transport)

    def close(self):
        self.http.close()

    def request(self, method, path, *, stage="query", **kwargs):
        job = job_id(path.split("/")[3]) if path.startswith("/v1/jobs/") else None
        try:
            with self.http.stream(method, path, **kwargs) as response:
                if stage == "submit":
                    job = response_job(response)
                try:
                    response.read()
                except httpx.HTTPError:
                    raise Failure("response", "response_interrupted", job=job) from None
                if not response.is_success:
                    raise rejection(response, job, stage)
                return response
        except httpx.HTTPError as error:
            raise transport_failure(error, stage, job) from None

    def _transcription_model(self):
        try:
            choices = self.request("GET", "/v1/models", stage="preflight").json()["data"]
            choices = [x for x in choices if "transcription" in x.get("sonovect", {}).get("tasks", ["transcription"])]
            if len(choices) != 1 or not isinstance(choices[0]["id"], str) or not choices[0]["id"].strip():
                raise ValueError
            return choices[0]["id"]
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
            raise Failure("preflight", "select_transcription_model", False, action="check_service") from None

    def transcribe(self, path, *, model=None, language=None, prompt="", idempotency_key=None, policy=Policy("cli")):
        validate_arguments([path], idempotency_key)
        try:
            Options(language=language, context=prompt)
            if model is not None and (not isinstance(model, str) or not model.strip()):
                raise ValueError
        except ValueError:
            raise Failure("arguments", "invalid_options", False, action="check_options") from None
        with inputs(self, [path], policy) as (audio,):
            fields = {"model": model or self._transcription_model(), "response_format": "json"}
            if language:
                fields["language"] = language
            if prompt:
                fields["prompt"] = prompt
            audio.check()
            response = self.request("POST", "/v1/audio/transcriptions", stage="submit", data=fields,
                files={"file": ("audio", audio, "application/octet-stream")},
                headers={"Idempotency-Key": idempotency_key} if idempotency_key else {})
        job = response_job(response)
        try:
            text = response.json()["text"]
            if not isinstance(text, str):
                raise ValueError
        except (TypeError, KeyError, ValueError, RecursionError):
            raise Failure("response", "invalid_transcription_result", job=job) from None
        return {"text": text, "job_id": job}

    def readiness(self, details=False):
        """Only a validated readiness 503 is a report rather than a request error."""
        from .readiness import CODES, COMPONENTS, SCOPE, Report, Summary
        path = "/v1/diagnostics/readiness" if details else "/ready"
        def read(path):
            with self.http.stream("GET", path, timeout=8, follow_redirects=False) as response:
                status = response.status_code
                if status == 404 and details:
                    return status, None
                if status not in {200, 503}:
                    raise ValueError("invalid_readiness_response")
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 32 * 1024:
                        raise ValueError("invalid_readiness_response")
            return status, json.loads(body)
        try:
            status, value = read(path)
            unsupported = details and status == 404
            if unsupported:
                status, value = read("/ready")
            if status not in {200, 503}:
                raise ValueError("invalid_readiness_response")
            expected = "ready" if status == 200 else "not_ready"
            if not isinstance(value, dict) or value.get("scope") != SCOPE or value.get("status") != expected:
                raise ValueError("invalid_readiness_response")
            # Older servers had no code, component or failure worker count.
            value.setdefault("code", "ready" if expected == "ready" else "service_not_ready")
            value.setdefault("component", "service")
            value.setdefault("available_workers", None)
            value.setdefault("model_inference_verified", False)
            if value["code"] not in CODES or value["component"] not in COMPONENTS:
                raise ValueError("invalid_readiness_response")
            if details and not unsupported:
                value = Report.model_validate(value).model_dump(by_alias=True)
                for row in value["checks"] + value["errors"] + value["warnings"]:
                    if row["component"] not in COMPONENTS or (row.get("code") and row["code"] not in CODES):
                        raise ValueError("invalid_readiness_response")
                for row in value["checks"]:
                    if row.get("action") not in {None, "check_container_gpu_access", "check_worker_presence", "check_queue_storage"}:
                        raise ValueError("invalid_readiness_response")
            else:
                value = Summary.model_validate(value).model_dump()
            if unsupported:
                value["details_supported"] = False
            return value
        except httpx.HTTPError:
            raise RuntimeError("readiness_request_failed") from None
        except (ValueError, TypeError, KeyError):
            raise RuntimeError("invalid_readiness_response") from None

    def submit(self, paths, options=None, idempotency_key=None, callback_url=None, *, policy=Policy("cli")):
        selected = options or Options()
        paths = list(paths)
        validate_arguments(paths, idempotency_key, callback_url)
        with inputs(self, paths, policy, selected.audio_track) as batch:
            files = [("files", ("audio.wav", audio, "application/octet-stream")) for audio in batch]
            headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
            fields = {"options": json.dumps(selected.wire(), separators=(",", ":"))}
            if callback_url:
                fields["callback_url"] = callback_url
            response = self.request("POST", "/v1/jobs", stage="submit", files=files, data=fields, headers=headers)
        return self._job(response, response_job(response))

    @staticmethod
    def _job(response, expected):
        try:
            value = response.json()
            received = job_id(value.get("id"))
            if not received or (expected and expected != received):
                raise ValueError
            expected = received
            if value["status"] not in TERMINAL | {"queued", "running"}:
                raise ValueError
            return value
        except (AttributeError, ValueError, TypeError, KeyError, RecursionError):
            raise Failure("response", "invalid_job_response", job=expected) from None

    def status(self, job_id):
        return self._job(self.request("GET", f"/v1/jobs/{job_id}"), job_id)

    def control(self, job, command):
        if not job_id(job) or command not in ("cancel", "retry"):
            raise Failure("arguments", "invalid_arguments", False, action="check_options")
        return self._job(self.request("POST", f"/v1/jobs/{job}/{command}"), job)

    def result(self, job, layer="result", format="json"):
        """Read an existing artifact; this method never submits or retries."""
        if (not job_id(job) or layer not in {"result", "analysis", "translation", "manifest", "evidence", "attempts", "notification"}
                or format not in {"json", "text", "srt"} or (layer != "result" and format != "json")):
            raise Failure("arguments", "invalid_arguments", False, action="check_options")
        response = self.request("GET", f"/v1/jobs/{job}/{layer}", params={"format": format} if layer == "result" else {})
        if format != "json":
            media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
            expected = "text/plain" if format == "text" else "application/x-subrip"
            if media_type != expected:
                raise Failure("response", "invalid_job_response", job=job)
            return response.text
        try:
            value = response.json()
            if layer == "result" and (not isinstance(value, list) or any(
                    not isinstance(row, dict) or not isinstance(row.get("text"), str) for row in value)):
                raise ValueError
            return value
        except (ValueError, RecursionError):
            raise Failure("response", "invalid_job_response", job=job) from None

    def wait(self, job_id, timeout=7200):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Wait timeout must be finite and positive")
        deadline = time.monotonic() + timeout
        terminal_events = {"job." + state for state in TERMINAL}

        def remaining():
            budget = deadline - time.monotonic()
            if budget <= 0:
                raise WaitTimeout("wait", "wait_timeout", job=job_id)
            return budget

        def current():
            return self._job(self.request("GET", f"/v1/jobs/{job_id}", timeout=remaining(), stage="wait"), job_id)

        value = current()
        if value["status"] in TERMINAL:
            return value
        try:
            budget = remaining()
            with self.http.stream("GET", f"/v1/jobs/{job_id}/events", headers={"Accept": "text/event-stream"},
                                  timeout=httpx.Timeout(budget, read=min(20, budget))) as response:
                if response.status_code != 200:
                    raise Failure("wait", "wait_unavailable", job=job_id, http_status=response.status_code)
                for line in response.iter_lines():
                    remaining()
                    if line.startswith("event: ") and line[7:] in terminal_events:
                        return current()
                    if line.startswith("data: ") and len(line) <= 131072:
                        event = json.loads(line[6:])
                        if not isinstance(event, dict):
                            raise ValueError
                        if event.get("type") in terminal_events:
                            return current()
        except httpx.TimeoutException:
            raise WaitTimeout("wait", "wait_timeout", job=job_id) from None
        except (httpx.HTTPError, ValueError, RecursionError, TypeError):
            raise Failure("wait", "wait_connection_failed", job=job_id) from None
        value = current()
        if value["status"] in TERMINAL:
            return value
        raise Failure("wait", "wait_interrupted", job=job_id)

    def export(self, job_id, directory):
        manifest = self.request("GET", f"/v1/jobs/{job_id}/manifest").json()
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        for artifact in manifest["artifacts"]:
            name = artifact["name"]
            # Never follow file names or off-origin URLs supplied by a remote endpoint.
            if name not in {"result.json", "analysis.json", "translation.json"}:
                raise ValueError("Invalid artifact name")
            layer = name.removesuffix(".json")
            data = self.request("GET", f"/v1/jobs/{job_id}/{layer}").content
            if len(data) != artifact["size"] or hashlib.sha256(data).hexdigest() != artifact["sha256"]:
                raise ValueError("Artifact integrity check failed")
            path = directory / name
            with path.open("xb") as target:
                os.chmod(path, 0o600)
                target.write(data)
        path = directory / "manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        os.chmod(path, 0o600)
        return manifest


def diagnostics(client, *, mcp_policy=None):
    """Local installation and read-only service checks; no path or capability mutation."""
    from importlib.metadata import PackageNotFoundError, version
    import re
    from . import __version__
    from .inputs import probe_binary

    def release(value):
        return value if isinstance(value, str) and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", value) else None

    try:
        installed = release(version("sonovect"))
    except PackageNotFoundError:
        installed = None
    policy = mcp_policy or Policy.configured()
    probe = bool(probe_binary())
    result = dict(installed_version=installed, client_version=__version__,
                  mcp_version=__version__ if mcp_policy else None, server_version=None,
                  input_mode=policy.mode, probe="ffprobe_fd" if probe else "unavailable",
                  input_configured=policy.mode == "restricted" or (policy.mode == "host" and probe),
                  readiness="unknown", model_inference_verified=False)
    if client:
        try:
            caps = client.request("GET", "/v1/capabilities", timeout=8).json()
            result["server_version"] = release(caps.get("version"))
        except (Failure, ValueError, AttributeError, RecursionError):
            pass
        try:
            result["readiness"] = client.readiness()["status"]
        except RuntimeError:
            pass
    return result
