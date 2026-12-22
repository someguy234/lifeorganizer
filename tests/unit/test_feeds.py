"""Tests for FeedPoller, including Instagram Saved Collection polling."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from lifeorganizer.config import Settings
from lifeorganizer.db.engine import create_db_engine, create_session_factory
from lifeorganizer.db.models import FeedSource
from lifeorganizer.db.seed import init_database
from lifeorganizer.pipeline.queue import JobQueue
from lifeorganizer.sync.feeds import FeedPoller, InstagramSessionExpiredError


def _write_cookies(path: Path, *, include_sessionid: bool = True) -> Path:
    lines = ["# Netscape HTTP Cookie File"]
    if include_sessionid:
        lines.append(".instagram.com\tTRUE\t/\tTRUE\t2147483647\tsessionid\tabc123session")
    lines.append(".instagram.com\tTRUE\t/\tTRUE\t2147483647\tcsrftoken\tcsrf456")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _make_db(tmp_path: Path):
    engine = create_db_engine(tmp_path / "test.db")
    init_database(engine)
    return engine, create_session_factory(engine)


@pytest.mark.asyncio
async def test_instagram_saved_named_collection_enqueues_and_dedupes(tmp_path: Path) -> None:
    cookies_file = _write_cookies(tmp_path / "ig_cookies.txt")
    engine, sf = _make_db(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/collections/list/":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"collection_id": "111", "collection_name": "Recipes"},
                        {"collection_id": "222", "collection_name": "Coding"},
                    ]
                },
            )
        if request.url.path == "/api/v1/feed/collection/222/posts/":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"media": {"code": "REEL1", "product_type": "clips"}},
                        {"media": {"code": "POST2", "product_type": "feed"}},
                    ],
                    "more_available": False,
                },
            )
        return httpx.Response(404)

    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "test.db",
        LIFEORG_INSTAGRAM_COOKIES_FILE=cookies_file,
    )
    poller = FeedPoller(
        settings=settings,
        queue=JobQueue(),
        transport=httpx.MockTransport(handler),
    )

    with sf() as session:
        feed = FeedSource(
            name="IG Coding",
            platform="instagram_saved",
            config_json=json.dumps({"collection_name": "coding"}),
        )
        session.add(feed)
        session.flush()

        first = await poller.poll_feed(session, feed)
        assert first == {"discovered": 2, "enqueued": 2, "duplicates": 0}
        assert feed.last_error is None

        second = await poller.poll_feed(session, feed)
        assert second == {"discovered": 2, "enqueued": 0, "duplicates": 2}

    engine.dispose()


@pytest.mark.asyncio
async def test_instagram_saved_all_posts_when_no_collection_name(tmp_path: Path) -> None:
    cookies_file = _write_cookies(tmp_path / "ig_cookies.txt")
    engine, sf = _make_db(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/feed/saved/posts/"
        return httpx.Response(
            200,
            json={"items": [{"media": {"code": "ALL1", "product_type": "clips"}}]},
        )

    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "test.db",
        LIFEORG_INSTAGRAM_COOKIES_FILE=cookies_file,
    )
    poller = FeedPoller(
        settings=settings,
        queue=JobQueue(),
        transport=httpx.MockTransport(handler),
    )

    with sf() as session:
        feed = FeedSource(name="IG All", platform="instagram_saved", config_json="{}")
        session.add(feed)
        session.flush()

        res = await poller.poll_feed(session, feed)
        assert res == {"discovered": 1, "enqueued": 1, "duplicates": 0}

    engine.dispose()


@pytest.mark.asyncio
async def test_instagram_saved_detects_expired_session(tmp_path: Path) -> None:
    cookies_file = _write_cookies(tmp_path / "ig_cookies.txt")
    engine, sf = _make_db(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html><body>Log in to Instagram</body></html>",
        )

    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "test.db",
        LIFEORG_INSTAGRAM_COOKIES_FILE=cookies_file,
    )
    poller = FeedPoller(
        settings=settings,
        queue=JobQueue(),
        transport=httpx.MockTransport(handler),
    )

    with sf() as session:
        feed = FeedSource(name="IG All", platform="instagram_saved", config_json="{}")
        session.add(feed)
        session.flush()

        with pytest.raises(InstagramSessionExpiredError):
            await poller.poll_feed(session, feed)
        assert feed.last_error is not None
        assert "cookies.txt" in feed.last_error

    engine.dispose()


@pytest.mark.asyncio
async def test_instagram_saved_unknown_collection_lists_available(tmp_path: Path) -> None:
    cookies_file = _write_cookies(tmp_path / "ig_cookies.txt")
    engine, sf = _make_db(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"items": [{"collection_id": "111", "collection_name": "Recipes"}]},
        )

    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "test.db",
        LIFEORG_INSTAGRAM_COOKIES_FILE=cookies_file,
    )
    poller = FeedPoller(
        settings=settings,
        queue=JobQueue(),
        transport=httpx.MockTransport(handler),
    )

    with sf() as session:
        feed = FeedSource(
            name="IG Missing",
            platform="instagram_saved",
            config_json=json.dumps({"collection_name": "Nonexistent"}),
        )
        session.add(feed)
        session.flush()

        with pytest.raises(ValueError, match="Recipes"):
            await poller.poll_feed(session, feed)

    engine.dispose()


@pytest.mark.asyncio
async def test_instagram_saved_collection_url_extracts_id(tmp_path: Path) -> None:
    cookies_file = _write_cookies(tmp_path / "ig_cookies.txt")
    engine, sf = _make_db(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/feed/collection/12345678901234567/posts/"
        assert request.headers.get("x-requested-with") == "XMLHttpRequest"
        return httpx.Response(
            200,
            json={"items": [{"media": {"code": "URL1", "product_type": "clips"}}]},
        )

    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "test.db",
        LIFEORG_INSTAGRAM_COOKIES_FILE=cookies_file,
    )
    poller = FeedPoller(
        settings=settings,
        queue=JobQueue(),
        transport=httpx.MockTransport(handler),
    )

    with sf() as session:
        feed = FeedSource(
            name="IG Coding URL",
            platform="instagram_saved",
            config_json=json.dumps(
                {"collection_name": "https://www.instagram.com/user/saved/coding/12345678901234567/"}
            ),
        )
        session.add(feed)
        session.flush()

        res = await poller.poll_feed(session, feed)
        assert res == {"discovered": 1, "enqueued": 1, "duplicates": 0}

    engine.dispose()
