"""Tests for the post-review Evaluator Agent and auto-trigger on needs_review edits."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from lifeorganizer.api.app import create_app
from lifeorganizer.config import Settings
from lifeorganizer.db.engine import create_db_engine, create_session_factory
from lifeorganizer.db.models import (
    Collection,
    ExtractionEvaluation,
    IngestionJob,
    KnowledgeItem,
    SourcePost,
)
from lifeorganizer.db.seed import init_database
from lifeorganizer.extraction.evaluator import EvaluationReport, run_evaluation


@dataclass
class _FakeAgentResult:
    output: EvaluationReport


class _FakeEvaluatorAgent:
    def __init__(self, report: EvaluationReport) -> None:
        self._report = report
        self.prompts: list[str] = []

    async def run(self, prompt: str, deps=None, usage_limits=None) -> _FakeAgentResult:
        self.prompts.append(prompt)
        return _FakeAgentResult(output=self._report)


def _seed_needs_review_item(session) -> tuple[KnowledgeItem, SourcePost, IngestionJob]:
    col = session.query(Collection).filter(Collection.slug == "coding").first()
    sp = SourcePost(
        canonical_url="https://www.instagram.com/reel/DhIRYTRolXX/",
        submitted_url="https://www.instagram.com/reel/DhIRYTRolXX/",
        platform="instagram",
        title="Video by morensaraev",
        caption_text="It's called RIP GPT 6.3 Astra, a free open-source GitHub repo.",
    )
    session.add(sp)
    session.flush()

    job = IngestionJob(
        source_post_id=sp.id,
        status="needs_review",
        agent_trace_json=json.dumps(
            [
                {"turn": 4, "tool": "search_github_repos", "args_summary": "query='rip-gpt'", "result_summary": "0 repos", "duration_ms": 86},
                {"turn": 5, "tool": "web_search", "args_summary": "query='RIP GPT 6.3 Astra'", "result_summary": "0 hits", "duration_ms": 594},
            ]
        ),
    )
    session.add(job)
    session.flush()

    item = KnowledgeItem(
        collection_id=col.id,
        source_post_id=sp.id,
        title="RIP GPT 6.3 Astra",
        summary_what="Local AI setup tool.",
        summary_good_for="Running local Ollama models.",
        item_date=date.today(),
        source_url=None,
        source_url_confidence="none",
        review_status="needs_review",
    )
    session.add(item)
    session.flush()
    return item, sp, job


@pytest.mark.asyncio
async def test_run_evaluation_persists_report(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "eval.db")
    init_database(engine)
    sf = create_session_factory(engine)

    with sf() as session:
        item, sp, job = _seed_needs_review_item(session)
        item.source_url = "https://github.com/STARMEXXX/rip-gpt-6.3-astra"
        ev = ExtractionEvaluation(
            knowledge_item_id=item.id,
            source_post_id=sp.id,
            ingestion_job_id=job.id,
            status="running",
            changes_json=json.dumps(
                {
                    "source_url": {
                        "before": None,
                        "after": "https://github.com/STARMEXXX/rip-gpt-6.3-astra",
                    }
                }
            ),
        )
        session.add(ev)
        session.commit()
        eval_id = ev.id

    fake_report = EvaluationReport(
        root_cause_category="search_query_mismatch",
        summary="GitHub search used short partial queries instead of the slugified repo name.",
        diagnosis_markdown="The extractor queried `rip-gpt` and `RIP GPT` which returned 0 hits.",
        suggested_prompt_fix="Try slugified hyphenated repo names (e.g. rip-gpt-6.3-astra) when searching GitHub.",
        suggested_tool_fix="Set GITHUB_TOKEN and expose HTTP 403/429 rate-limit errors instead of returning [].",
    )
    fake_agent = _FakeEvaluatorAgent(fake_report)
    settings = Settings(_env_file=None, LIFEORG_DB_PATH=tmp_path / "eval.db")

    await run_evaluation(
        eval_id=eval_id,
        session_factory=sf,
        settings=settings,
        agent_override=fake_agent,
    )

    assert len(fake_agent.prompts) == 1
    assert "STARMEXXX/rip-gpt-6.3-astra" in fake_agent.prompts[0]
    assert "search_github_repos" in fake_agent.prompts[0]

    with sf() as session:
        saved = session.get(ExtractionEvaluation, eval_id)
        assert saved is not None
        assert saved.status == "completed"
        assert saved.root_cause_category == "search_query_mismatch"
        assert saved.suggested_prompt_fix is not None
        assert saved.suggested_tool_fix is not None
        assert saved.completed_at is not None

    engine.dispose()


def test_patch_needs_review_auto_triggers_evaluation(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, LIFEORG_DB_PATH=tmp_path / "api_eval.db")
    app = create_app(settings=settings, start_worker=False)

    with app.state.session_factory() as session:
        item, _, _ = _seed_needs_review_item(session)
        session.commit()
        item_id = item.id

    called_ids: list[str] = []

    async def _stub_run_evaluation(*, eval_id: str, **kwargs) -> None:
        called_ids.append(eval_id)

    with patch("lifeorganizer.api.routes.items.run_evaluation", side_effect=_stub_run_evaluation):
        client = TestClient(app)
        res = client.patch(
            f"/api/v1/items/{item_id}",
            json={
                "source_url": "https://github.com/STARMEXXX/rip-gpt-6.3-astra",
                "review_status": "approved",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert "triggered_evaluation_id" in body
        eval_id = body["triggered_evaluation_id"]
        assert called_ids == [eval_id]

        # Editing an already-approved item should NOT auto-trigger another evaluation
        res2 = client.patch(f"/api/v1/items/{item_id}", json={"title": "RIP GPT 6.3 Astra (CLI)"})
        assert res2.status_code == 200
        assert "triggered_evaluation_id" not in res2.json()

        # Listing and deleting evaluations works
        ev_list = client.get(f"/api/v1/evaluations?knowledge_item_id={item_id}")
        assert ev_list.status_code == 200
        rows = ev_list.json()
        assert len(rows) == 1
        assert rows[0]["changes"]["source_url"]["after"] == "https://github.com/STARMEXXX/rip-gpt-6.3-astra"

        del_res = client.delete(f"/api/v1/evaluations/{eval_id}")
        assert del_res.status_code == 204
