"""Alternate CLI agent harness backend (e.g., `claude -p --output-format json --json-schema ...`)."""

from __future__ import annotations

import asyncio
import json
import shutil

from lifeorganizer.extraction.base import (
    CollectionSpec,
    ExtractionResult,
    ExtractionSchemaError,
    NormalizedSourceContext,
)
from lifeorganizer.extraction.prompts import build_system_prompt, build_user_prompt
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig


class CliAgentExtractorBackend:
    """Delegates extraction + web research to a local CLI agent subprocess."""

    name = "cli_agent"

    def __init__(self, *, cli_cmd: str = "claude", timeout_sec: int = 180) -> None:
        self.cli_cmd = cli_cmd
        self.timeout_sec = timeout_sec

    async def extract(
        self,
        source: NormalizedSourceContext,
        collections: list[CollectionSpec],
        existing_tags: list[str],
        *,
        allow_auto_create_categories: bool = True,
        workflow: ParsingWorkflowConfig | None = None,
    ) -> ExtractionResult:
        exe = shutil.which(self.cli_cmd)
        if exe is None:
            raise ExtractionSchemaError(
                f"CLI agent command {self.cli_cmd!r} not found on PATH"
            )

        schema_json = json.dumps(ExtractionResult.model_json_schema())
        system_prompt = build_system_prompt(
            collections,
            existing_tags,
            allow_auto_create_categories=allow_auto_create_categories,
            workflow=workflow,
        )
        user_prompt = build_user_prompt(
            source, inline_transcript_limit=24000, inline_caption_limit=32000
        )
        combined_stdin = f"{system_prompt}\n\n---\n\n{user_prompt}\n"

        argv = [
            exe,
            "-p",
            "--output-format",
            "json",
            "--json-schema",
            schema_json,
        ]
        if workflow and workflow.model_override:
            argv.extend(["--model", workflow.model_override])

        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(combined_stdin.encode("utf-8")),
                timeout=self.timeout_sec,
            )
        except TimeoutError as exc:
            proc.kill()
            raise ExtractionSchemaError(
                f"CLI agent timed out after {self.timeout_sec}s"
            ) from exc

        if proc.returncode != 0:
            err = stderr_b.decode("utf-8", errors="replace").strip()[:400]
            raise ExtractionSchemaError(
                f"CLI agent exited with code {proc.returncode}: {err}"
            )

        raw = stdout_b.decode("utf-8", errors="replace").strip()
        try:
            envelope = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ExtractionSchemaError(f"CLI agent returned non-JSON stdout: {exc}") from exc

        # Claude CLI `--output-format json --json-schema` may wrap result in `structured_output` or `result`
        candidate: object = envelope
        if isinstance(envelope, dict):
            if "structured_output" in envelope and isinstance(envelope["structured_output"], dict):
                candidate = envelope["structured_output"]
            elif "result" in envelope:
                res_val = envelope["result"]
                if isinstance(res_val, str):
                    try:
                        candidate = json.loads(res_val)
                    except json.JSONDecodeError as exc:
                        raise ExtractionSchemaError(
                            f"CLI agent `result` field is not valid JSON: {exc}"
                        ) from exc
                elif isinstance(res_val, dict):
                    candidate = res_val

        try:
            parsed = ExtractionResult.model_validate(candidate)
        except Exception as exc:
            raise ExtractionSchemaError(
                f"CLI agent output failed ExtractionResult validation: {exc}"
            ) from exc

        if not parsed.extractor_model:
            parsed.extractor_model = f"cli:{self.cli_cmd}"
        return parsed
