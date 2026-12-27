"""Bounded client failures; never put remote messages or file names in receipts."""
import errno
import re
import socket

import httpx


def job_id(value):
    if isinstance(value, str) and re.fullmatch("[a-f0-9]{32}", value):
        return value
    return None


class Failure(RuntimeError):
    def __init__(self, stage, code, accepted=None, job=None, action="check_receipt", **extra):
        job = job_id(job)
        if job:
            accepted, action = True, "query_job"
        self.receipt = dict(stage=stage, code=code, accepted=accepted, job_id=job,
                            next_action=action, **extra)
        prefix = f"HTTP {extra['http_status']}: " if "http_status" in extra else ""
        super().__init__(prefix + code + (f"; job_id={job}" if job else ""))


class WaitTimeout(Failure, TimeoutError):
    """Preserve the Python timeout contract as well as the receipt."""


def response_job(response):
    location = response.headers.get("location", "")
    return job_id(response.headers.get("x-sonovect-job-id")) or (
        job_id(location[9:]) if location.startswith("/v1/jobs/") else None)


# Only paired, documented codes establish rejection. A gateway status alone never does.
REJECTED = {
    400: {"model_not_available", "invalid_transcription_options", "prompt_not_supported_by_model"},
    401: {"authentication_required"},
    409: {"idempotency_key_reused_with_different_input"},
    413: {"upload_limit_exceeded", "request_too_large"},
    422: {"invalid_options", "invalid_request", "invalid_file_count", "empty_audio", "language_not_supported",
          "classification_not_configured", "understanding_not_configured", "translation_not_configured",
          "independent_processing_not_configured", "sound_backend_not_configured", "voice_backend_not_configured",
          "measurements_backend_not_configured", "callback_url_not_allowed", "context_not_supported_by_model"},
    429: {"queue_full"},
}
JOB_CODES = {"transcription_wait_timeout", "transcription_failed", "transcription_partial", "transcription_cancelled",
             "result_expired", "result_unavailable", "transcription_not_requested", "translation_not_requested",
             "input_expired_submit_new_job", "job_not_found", "job_not_retryable", "invalid_transcription_result",
             "media_decode_failed", "subtitle_timing_unavailable_or_multiple_sources"}


def rejection(response, job, stage):
    try:
        value = response.json()
        nested = value.get("error")
        if not isinstance(nested, dict):
            nested = {}
        if not job and stage == "submit":
            job = job_id(value.get("job_id")) or job_id(nested.get("job_id"))
        code = value.get("code") or nested.get("code")
    except (AttributeError, ValueError, TypeError, KeyError, RecursionError):
        code = None
    status = response.status_code
    extra = {"http_status": status}
    accepted, action = None, "check_receipt"
    if not isinstance(code, str):
        code = None
    if code in REJECTED.get(status, ()):
        if stage in {"preflight", "submit"} and not job:
            accepted = False
            action = {401: "check_auth", 409: "check_original_request", 429: "backoff"}.get(status, "check_input")
            delay = response.headers.get("retry-after", "")
            if status == 429 and re.fullmatch("[0-9]{1,5}", delay):
                extra["retry_after"] = int(delay)
    elif code not in JOB_CODES:
        code = "request_failed"
    if job and stage == "submit":
        stage = "wait"
    return Failure(stage, code, accepted, job, action, **extra)


def transport_failure(error, stage, job):
    if isinstance(error, httpx.ConnectError) and stage in {"preflight", "submit"} and not job:
        cause = error
        for _ in range(8):
            if cause is None:
                break
            if isinstance(cause, socket.gaierror) or (isinstance(cause, OSError) and cause.errno in {
                    errno.ECONNREFUSED, errno.EHOSTUNREACH, errno.ENETUNREACH}):
                return Failure("connect", "service_unreachable", False, action="check_service")
            cause = cause.__cause__ or cause.__context__
    code = "request_timeout" if isinstance(error, httpx.TimeoutException) else "transport_error"
    return Failure(stage, code, job=job)
