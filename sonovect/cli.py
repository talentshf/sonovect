"""Portable command line client. Standard output contains only result data."""
import argparse
import json
import sys
from .client import Client, diagnostics
from .receipts import Failure, job_id
from .models import Options
from pydantic import ValidationError
from . import __version__


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in {"setup", "models"}:
        if argv[0] == "setup":
            from .setup import main as operator_main
        else:
            from .assets import main as operator_main
        return operator_main(argv[1:])
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            if "--error-json" in argv:
                raise Failure("arguments", "invalid_arguments", False, action="check_options")
            super().error(message)

    parser = Parser(prog="sonovect")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="Select deployment models and generate private configuration")
    commands.add_parser("models", help="List, prepare or verify pinned model assets")
    transcribe = commands.add_parser("transcribe", help="Upload one recording and return text using the standard file endpoint")
    transcribe.add_argument("file")
    transcribe.add_argument("--model")
    transcribe.add_argument("--language")
    transcribe.add_argument("--prompt", default="")
    transcribe.add_argument("--idempotency-key")
    submit = commands.add_parser("submit", help="Upload audio or video soundtracks and create a durable job")
    submit.add_argument("files", nargs="+")
    submit.add_argument("--language")
    submit.add_argument("--speakers", action=argparse.BooleanOptionalAction, default=False)
    submit.add_argument("--timestamps", choices=["none", "segment", "word"], default="none")
    submit.add_argument("--transcribe", action=argparse.BooleanOptionalAction, default=True)
    submit.add_argument("--detect-speech", action="store_true")
    submit.add_argument("--classify-audio", action="store_true", help="Unfiltered AudioSet class scores")
    submit.add_argument("--classify-top-k", type=int, default=5)
    submit.add_argument("--audio-question", default="", help="Question for the configured audio understanding model")
    submit.add_argument("--alignment-text", default="", help="Align supplied text; requires --no-transcribe and --language")
    submit.add_argument("--translate-to", help="Translate speech into the selected target language")
    submit.add_argument("--translation-context", default="", help="Quoted spelling/context hints for translation")
    submit.add_argument("--analyze-sound", action="store_true", help="AST environment events only")
    submit.add_argument("--analyze-voice", action="store_true", help="Deployment-selected experimental vocal observations")
    submit.add_argument("--measure-voice", action=argparse.BooleanOptionalAction, default=False,
                        help="Independent weight-free pitch/energy; off unless explicitly requested")
    submit.add_argument("--hotword", action="append", default=[])
    submit.add_argument("--channel-mode", choices=["mix", "independent"], default="mix")
    submit.add_argument("--audio-track", type=int, default=0, help="Zero-based audio stream index (default: 0)")
    submit.add_argument("--idempotency-key")
    submit.add_argument("--wait", action="store_true")
    submit.add_argument("--callback-url", help="Allowlisted HTTPS receiver for signed completion events")
    for name in ("status", "wait", "cancel", "retry", "result", "analysis", "translation", "export"):
        sub = commands.add_parser(name)
        sub.add_argument("job_id")
        if name == "result":
            sub.add_argument("--format", choices=["json", "text", "srt"], default="json")
        if name == "export":
            sub.add_argument("directory")
        if name == "wait":
            sub.add_argument("--timeout", type=float, default=7200)
    commands.add_parser("capabilities")
    commands.add_parser("doctor", help="Check local client, MCP environment and service without uploading")
    stream = commands.add_parser("stream", help="Stream 24kHz mono PCM16 WAV or live PCM stdin; emit OpenAI NDJSON events")
    stream.add_argument("file", nargs="?")
    stream.add_argument("--stdin", action="store_true", help="Read raw little-endian PCM16 mono 24kHz from stdin")
    stream.add_argument("--language")
    stream.add_argument("--hotword", action="append", default=[])
    ready = commands.add_parser("ready", help="Check service/worker readiness without loading models")
    ready.add_argument("--details", action="store_true", help="Include authenticated component diagnostics")
    for command in commands.choices.values():
        command.add_argument("--error-json", action="store_true", help="Emit a machine-readable failure receipt on stderr")
    try:
        args = parser.parse_args(argv)
    except Failure as error:
        print(json.dumps(error.receipt), file=sys.stderr)
        return 2
    original = job_id(getattr(args, "job_id", None))
    client = None
    try:
        if hasattr(args, "job_id") and not original:
            raise Failure("arguments", "invalid_job_id", False, action="check_receipt")
        try:
            client = Client()
        except ValueError:
            if args.command != "doctor":
                raise
        if args.command == "doctor":
            value = diagnostics(client)
        elif args.command == "stream":
            if bool(args.file) == bool(args.stdin):
                raise ValueError("select_one_stream_input")
            from .stream_client import run
            for event in run(client, args.file, sys.stdin.buffer if args.stdin else None,
                             language=args.language, hotwords=args.hotword):
                print(json.dumps(event, ensure_ascii=False), flush=True)
            return 0
        elif args.command == "transcribe":
            value = client.transcribe(args.file, model=args.model, language=args.language, prompt=args.prompt,
                                      idempotency_key=args.idempotency_key)
        elif args.command == "submit":
            selected = Options(language=args.language, speakers=args.speakers, timestamps=args.timestamps,
                               transcribe=args.transcribe, detect_speech=args.detect_speech,
                               translate_to=args.translate_to, translation_context=args.translation_context,
                               classify_audio=args.classify_audio, classify_top_k=args.classify_top_k, audio_question=args.audio_question, alignment_text=args.alignment_text,
                               analyze_sound=args.analyze_sound, analyze_voice=args.analyze_voice, hotwords=args.hotword, audio_track=args.audio_track,
                               measure_voice=args.measure_voice, channel_mode=args.channel_mode)
            value = client.submit(args.files, selected, args.idempotency_key, args.callback_url)
            original = value["id"]
            if args.wait:
                value = client.wait(value["id"])
        elif args.command == "status":
            value = client.status(args.job_id)
        elif args.command == "wait":
            value = client.wait(args.job_id, timeout=args.timeout)
        elif args.command == "export":
            value = client.export(args.job_id, args.directory)
        elif args.command in {"cancel", "retry"}:
            value = client.control(args.job_id, args.command)
        elif args.command == "ready":
            value = client.readiness(details=args.details)
        elif args.command == "capabilities":
            value = client.request("GET", "/v1/capabilities").json()
        else:
            value = client.result(args.job_id, args.command, getattr(args, "format", "json"))
            if args.command == "result" and args.format != "json":
                sys.stdout.write(value)
                return 0
        print(json.dumps(value, ensure_ascii=False, indent=2))
        if args.command == "ready" and value["status"] != "ready":
            if args.error_json:
                print(json.dumps(Failure("ready", "not_ready", action="check_service").receipt), file=sys.stderr)
            return 1
        if isinstance(value, dict) and value.get("status") in {"partial", "failed", "cancelled", "expired"}:
            if args.error_json:
                print(json.dumps(Failure("job", value["status"], job=original).receipt), file=sys.stderr)
            return 2
        return 0
    except Exception as error:
        # Validation errors can include paths and submitted values.
        if not isinstance(error, Failure):
            if original:
                code = "wait_timeout" if isinstance(error, TimeoutError) else "query_failed"
                error = Failure("query", code, job=original)
            elif isinstance(error, ValidationError):
                error = Failure("arguments", "invalid_options", False, action="check_options")
            elif not client:
                error = Failure("configuration", "client_configuration_error", False, action="check_configuration")
            else:
                error = Failure("client", "client_error")
        message = str(error)
        receipt = error.receipt
        print(json.dumps(receipt if args.error_json else {"error": message}), file=sys.stderr)
        return 1
    finally:
        if client:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
