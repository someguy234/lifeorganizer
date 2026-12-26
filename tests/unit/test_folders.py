"""Tests for sidebar collection folders: starter seeding, DB migration, CRUD API, filtering, and YAML."""

from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from lifeorganizer.db.models import Collection, CollectionFolder, KnowledgeItem, SourcePost, Tag
from lifeorganizer.db.seed import init_database
from lifeorganizer.workflows.service import WorkflowService


def test_fresh_db_seeds_starter_folders_and_assigns_builtin_collections(client):
    folders_res = client.get("/api/v1/folders")
    assert folders_res.status_code == 200
    folders = folders_res.json()
    assert [f["slug"] for f in folders] == [
        "food-drink",
        "projects-hobbies",
        "media-entertainment",
    ]

    cols_res = client.get("/api/v1/collections")
    assert cols_res.status_code == 200
    by_slug = {c["slug"]: c for c in cols_res.json()}

    assert by_slug["recipes"]["folder_slug"] == "food-drink"
    assert by_slug["cocktails"]["folder_slug"] == "food-drink"
    assert by_slug["coding"]["folder_slug"] == "projects-hobbies"
    assert by_slug["magic-tricks"]["folder_slug"] == "projects-hobbies"
    assert by_slug["politics"]["folder_slug"] is None
    assert by_slug["tech-utilities"]["folder_slug"] is None
    assert by_slug["conceptual-interesting"]["folder_slug"] is None


def test_existing_db_migration_groups_custom_collections_once(tmp_path):
    db_file = tmp_path / "legacy_folders.db"
    engine = create_engine(f"sqlite:///{db_file}")

    init_database(engine)
    # Simulate a pre-folder DB with custom collections (food stuff, DIY, TV recs, music, film)
    with Session(engine) as session:
        for slug, name in [
            ("food-stuff", "Food Stuff"),
            ("diy", "DIY"),
            ("tv-recs", "TV Recs"),
            ("music", "Music"),
            ("film", "Film"),
        ]:
            session.add(Collection(slug=slug, name=name))
        session.commit()

    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = OFF")
        conn.exec_driver_sql("DROP TABLE collection_folders")
        conn.exec_driver_sql(
            """
            CREATE TABLE collections_legacy (
                id VARCHAR(36) NOT NULL PRIMARY KEY,
                slug VARCHAR(80) NOT NULL UNIQUE,
                name VARCHAR(120) NOT NULL,
                icon VARCHAR(32),
                description TEXT,
                extraction_instructions TEXT,
                workflow_id VARCHAR(36),
                source_resolution_mode VARCHAR(32),
                auto_created BOOLEAN NOT NULL DEFAULT 0,
                is_builtin BOOLEAN NOT NULL DEFAULT 0,
                default_view VARCHAR(16) NOT NULL DEFAULT 'table',
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
        conn.exec_driver_sql(
            """
            INSERT INTO collections_legacy (
                id, slug, name, icon, description, extraction_instructions,
                workflow_id, source_resolution_mode, auto_created, is_builtin,
                default_view, sort_order, created_at, updated_at
            )
            SELECT
                id, slug, name, icon, description, extraction_instructions,
                workflow_id, source_resolution_mode, auto_created, is_builtin,
                default_view, sort_order, created_at, updated_at
            FROM collections
            """
        )
        conn.exec_driver_sql("DROP TABLE collections")
        conn.exec_driver_sql("ALTER TABLE collections_legacy RENAME TO collections")
        conn.exec_driver_sql("PRAGMA foreign_keys = ON")

    # Re-running init_database adds folder_id, seeds the 3 starter folders, and groups matching collections
    init_database(engine)
    with Session(engine) as session:
        folders = {f.slug: f for f in session.scalars(select(CollectionFolder)).all()}
        assert set(folders) == {"food-drink", "projects-hobbies", "media-entertainment"}

        cols = {c.slug: c for c in session.scalars(select(Collection)).all()}
        assert cols["recipes"].folder_id == folders["food-drink"].id
        assert cols["cocktails"].folder_id == folders["food-drink"].id
        assert cols["food-stuff"].folder_id == folders["food-drink"].id

        assert cols["diy"].folder_id == folders["projects-hobbies"].id
        assert cols["coding"].folder_id == folders["projects-hobbies"].id
        assert cols["magic-tricks"].folder_id == folders["projects-hobbies"].id

        assert cols["tv-recs"].folder_id == folders["media-entertainment"].id
        assert cols["music"].folder_id == folders["media-entertainment"].id
        assert cols["film"].folder_id == folders["media-entertainment"].id

        assert cols["politics"].folder_id is None

    # Deleting a folder and ungrouping a collection persists across subsequent restarts
    with Session(engine) as session:
        media = session.scalar(
            select(CollectionFolder).where(CollectionFolder.slug == "media-entertainment")
        )
        assert media is not None
        for c in session.scalars(select(Collection).where(Collection.folder_id == media.id)).all():
            c.folder_id = None
        session.delete(media)
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        assert coding is not None
        coding.folder_id = None
        session.commit()

    init_database(engine)
    with Session(engine) as session:
        folder_slugs = {f.slug for f in session.scalars(select(CollectionFolder)).all()}
        assert "media-entertainment" not in folder_slugs
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        assert coding is not None
        assert coding.folder_id is None
    engine.dispose()


def test_folder_crud_and_collection_assignment(client):
    cols = {c["slug"]: c for c in client.get("/api/v1/collections").json()}

    # Create a custom folder with an initial collection
    create_res = client.post(
        "/api/v1/folders",
        json={
            "name": "Reading & Ideas",
            "icon": "📚",
            "collection_ids": [cols["politics"]["id"]],
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["slug"] == "reading-ideas"
    assert created["icon"] == "📚"
    assert created["collection_count"] == 1

    # Duplicate slug fails cleanly
    dup_res = client.post("/api/v1/folders", json={"name": "Reading & Ideas"})
    assert dup_res.status_code == 400

    # Rename, re-order, and update membership via PATCH /folders/{id}
    patch_res = client.patch(
        f"/api/v1/folders/{created['id']}",
        json={
            "name": "Ideas & Policy",
            "icon": "💡",
            "sort_order": 5,
            "collection_ids": [
                cols["politics"]["id"],
                cols["conceptual-interesting"]["id"],
            ],
        },
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["name"] == "Ideas & Policy"
    assert updated["icon"] == "💡"
    assert updated["sort_order"] == 5
    assert updated["collection_count"] == 2

    # Move a single collection back to top-level via PATCH /collections/{id}
    ungroup_res = client.patch(
        f"/api/v1/collections/{cols['politics']['id']}",
        json={"folder_id": None},
    )
    assert ungroup_res.status_code == 200
    assert ungroup_res.json()["folder_id"] is None

    # Delete folder keeps remaining collections intact and moves them to top-level
    del_res = client.delete(f"/api/v1/folders/{created['id']}")
    assert del_res.status_code == 204

    cols_after = {c["slug"]: c for c in client.get("/api/v1/collections").json()}
    assert "conceptual-interesting" in cols_after
    assert cols_after["conceptual-interesting"]["folder_id"] is None


def test_items_and_tags_filter_by_folder(client):
    app = client.app
    with app.state.session_factory() as session:
        recipes = session.scalar(select(Collection).where(Collection.slug == "recipes"))
        cocktails = session.scalar(select(Collection).where(Collection.slug == "cocktails"))
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        assert recipes and cocktails and coding

        post = SourcePost(
            canonical_url="https://example.com/folder-test",
            submitted_url="https://example.com/folder-test",
            platform="web",
            title="Test",
        )
        session.add(post)
        session.flush()

        tag_food = Tag(slug="dinner", name="Dinner", color="orange")
        tag_drink = Tag(slug="bourbon", name="Bourbon", color="brown")
        tag_code = Tag(slug="python", name="Python", color="blue")
        session.add_all([tag_food, tag_drink, tag_code])
        session.flush()

        session.add_all(
            [
                KnowledgeItem(
                    source_post_id=post.id,
                    collection_id=recipes.id,
                    title="Pasta Carbonara",
                    summary_what="Classic Roman pasta",
                    summary_good_for="Weeknight dinner",
                    tags=[tag_food],
                ),
                KnowledgeItem(
                    source_post_id=post.id,
                    collection_id=cocktails.id,
                    title="Old Fashioned",
                    summary_what="Stirred bourbon cocktail",
                    summary_good_for="Nightcap",
                    tags=[tag_drink],
                ),
                KnowledgeItem(
                    source_post_id=post.id,
                    collection_id=coding.id,
                    title="Ruff",
                    summary_what="Fast Python linter",
                    summary_good_for="Linting Python code",
                    tags=[tag_code],
                ),
            ]
        )
        session.commit()

    # Folder item_count should aggregate across recipes + cocktails
    folders = {f["slug"]: f for f in client.get("/api/v1/folders").json()}
    assert folders["food-drink"]["item_count"] == 2
    assert folders["projects-hobbies"]["item_count"] == 1

    # Filtering items by folder returns both recipe and cocktail, not coding
    food_items = client.get("/api/v1/items?folder=food-drink").json()
    assert food_items["total"] == 2
    assert {i["title"] for i in food_items["items"]} == {"Pasta Carbonara", "Old Fashioned"}

    # Filtering tags by folder returns only tags from collections in that folder
    food_tags = client.get("/api/v1/tags?folder=food-drink").json()
    assert {t["slug"] for t in food_tags} == {"dinner", "bourbon"}


def test_yaml_export_and_import_preserves_folders(db_session_factory):
    svc = WorkflowService()
    with db_session_factory() as session:
        exported = svc.export_yaml(session)
        assert "folders:" in exported
        assert "food-drink" in exported
        assert "folder_slug: food-drink" in exported

        # Clear folder assignments and delete a folder, then re-import YAML
        food_folder = session.scalar(
            select(CollectionFolder).where(CollectionFolder.slug == "food-drink")
        )
        assert food_folder is not None
        for col in session.scalars(select(Collection)).all():
            col.folder_id = None
        session.delete(food_folder)
        session.flush()

        svc.import_yaml(session, exported)
        restored_folder = session.scalar(
            select(CollectionFolder).where(CollectionFolder.slug == "food-drink")
        )
        assert restored_folder is not None
        recipes = session.scalar(select(Collection).where(Collection.slug == "recipes"))
        assert recipes is not None
        assert recipes.folder_id == restored_folder.id
