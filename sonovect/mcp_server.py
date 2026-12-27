"""Official MCP SDK server over stdio. All tools call the same versioned API."""
import json
import logging
from typing import Any, Literal

from pydantic import StrictBool, StrictInt, ValidationError
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from mcp.server.mcpserver.exceptions import ToolError
from . import __version__
from .client import Client, diagnostics
from .inputs import Policy
from .models import Options
from .receipts import Failure, job_id


class ReceiptServer(MCPServer):
    async def call_tool(self, name, arguments, context=None):
        # SDK validation exceptions can include argument values. Report only
        # bounded fields and preserve the protocol's isError execution channel.
        original = job_id(arguments.get("job_id"))
        invalid = Failure("arguments", "invalid_arguments", False, action="check_options")
        if "job_id" in arguments and not original:
            raise ToolError(json.dumps(invalid.receipt))
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as error:
            cause = error.__cause__
            if isinstance(cause, Failure):
                failure = cause
            elif isinstance(cause, (ValidationError, ToolError)):
                failure = invalid
            else:
                failure = Failure("client", "client_error", job=original)
            raise ToolError(json.dumps(failure.receipt)) from None


def create_server(client=None):
    service = client or Client()
    policy = Policy.configured()
    server = ReceiptServer("sonovect", version=__version__,
                       description="Audio jobs, FunASR transcripts and independent sound analysis")
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

    @server.tool(annotations=read)
    def sonovect_diagnostics() -> dict[str, Any]:
        """Report this running client's input policy, probe, versions and service readiness. No file access grant."""
        return diagnostics(service, mcp_policy=policy)

    @server.tool(annotations=read)
    def sonovect_ready(details: StrictBool = False) -> dict[str, Any]:
        """Read readiness and bounded failure codes without loading models or retrying jobs."""
        return service.readiness(details=details)

    @server.tool(annotations=read)
    def sonovect_capabilities() -> dict[str, Any]:
        """Read supported models, limits and optional acoustic analysis availability."""
        return service.request("GET", "/v1/capabilities").json()

    @server.tool(annotations=write)
    def sonovect_transcribe(path: str, language: str | None = None, prompt: str = "",
                            idempotency_key: str | None = None) -> dict[str, Any]:
        """Transcribe one local recording, returning text and its durable task ID.

        Only use host-authorized inputs. Recover the original ID after timeout.
        """
        return service.transcribe(path, language=language, prompt=prompt, idempotency_key=idempotency_key,
                                  policy=policy.require())

    @server.tool(annotations=write)
    def sonovect_submit(paths: list[str], language: str | None = None, speakers: StrictBool = False,
                     analyze_sound: StrictBool = False, hotwords: list[str] | None = None,
                     idempotency_key: str | None = None, audio_track: StrictInt = 0, analyze_voice: StrictBool = False,
                     measure_voice: StrictBool = False, transcribe: StrictBool = True,
                     detect_speech: StrictBool = False, timestamps: Literal["none", "segment", "word"] = "none",
                     callback_url: str | None = None, translate_to: str | None = None, translation_context: str = "", classify_audio: StrictBool = False, classify_top_k: StrictInt = 5,
                     audio_question: str = "", alignment_text: str = "", channel_mode: Literal["mix","independent"] = "mix") -> dict[str, Any]:
        """Submit authorized local audio/video once. Poll the returned job ID."""
        return service.submit(paths, Options(language=language, speakers=speakers,
                              transcribe=transcribe, detect_speech=detect_speech, timestamps=timestamps,
                              translate_to=translate_to, translation_context=translation_context,
                              classify_audio=classify_audio, classify_top_k=classify_top_k, audio_question=audio_question, alignment_text=alignment_text,
                              analyze_sound=analyze_sound, analyze_voice=analyze_voice, hotwords=hotwords or [], audio_track=audio_track,
                              measure_voice=measure_voice, channel_mode=channel_mode), idempotency_key, callback_url, policy=policy.require())

    @server.tool(annotations=read)
    def sonovect_status(job_id: str) -> dict[str, Any]:
        """Read durable job state; partial and failed are not complete success."""
        return service.status(job_id)

    @server.tool(annotations=read)
    def sonovect_result(job_id: str, layer: Literal["result", "analysis", "translation", "manifest", "evidence", "attempts", "notification"] = "result",
                        format: Literal["json", "text", "srt"] = "json") -> dict[str, Any]:
        """Read a FunASR result list or its separate acoustic analysis/manifest.

        The data field contains the unmodified HTTP result. Status belongs to sonovect_status.
        """
        return {"data": service.result(job_id, layer, format)}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False))
    def sonovect_cancel(job_id: str) -> dict[str, Any]:
        """Cancel publication of a queued or running job. Active inference may finish internally."""
        return service.control(job_id, "cancel")

    @server.tool(annotations=write)
    def sonovect_retry(job_id: str) -> dict[str, Any]:
        """Explicitly reprocess a failed, partial or cancelled job while its inputs exist."""
        return service.control(job_id, "retry")

    return server


def main():
    logging.getLogger("httpx").setLevel(logging.WARNING)
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
