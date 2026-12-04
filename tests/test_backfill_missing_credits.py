"""Synthetic SQLite tests; no production DB or provider calls."""

import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import traceback

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from api.db import Base
import api.models  # noqa: F401
from api.models.movie import Movie, MovieIngestProvenance
from api.models.movie_flag import MovieFlag
from api.models.person import Person, Role, RoleType

SPEC = importlib.util.spec_from_file_location(
    "missing_credits", Path(__file__).parents[1] / "scripts/backfill_missing_credits.py"
)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


def state(db):
    c = sqlite3.connect(db)
    schema = c.execute("SELECT * FROM sqlite_master ORDER BY type,name").fetchall()
    tables = {
        name: c.execute('SELECT * FROM "' + name + '"').fetchall()
        for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    c.close()
    return schema, tables


@pytest.fixture()
def catalog(tmp_path, monkeypatch):
    db = tmp_path / "private.db"
    engine = create_engine("sqlite:///" + str(db))
    Base.metadata.create_all(engine)
    monkeypatch.setattr(
        m, "excluded_ids", lambda s: set(s.execute(select(MovieFlag.movie_id)).scalars())
    )
    with Session(engine) as s:
        movie = Movie(
            vault_id="V0001",
            title="Example (Unrated)",
            year=2000,
            imdb_id="tt1234567",
            tmdb_id=101,
            plot="Manual synopsis",
            certificate="R",
        )
        director = Person(name="Original Director", tmdb_id=20)
        s.add_all([movie, director])
        s.flush()
        s.add(Role(movie_id=movie.id, person_id=director.id, role_type=RoleType.DIRECTOR))
        s.add(MovieIngestProvenance(movie_id=movie.id, provider="manual", notes="Keep original"))
        s.commit()
        identity = {f: getattr(movie, f) for f in m.IDENTITY_FIELDS}
    item = {
        "expected": identity,
        "proof": {"tmdb_id": 101, "imdb_id": "tt1234567", "years": [2000], "titles": ["Example"]},
        "role_types": ["ACTOR", "DIRECTOR"],
        "credits": [
            {
                "person_tmdb_id": 30,
                "name": "New Actor",
                "role_type": "ACTOR",
                "character_name": "A",
                "billing_order": 0,
            },
            {
                "person_tmdb_id": 40,
                "name": "New Director",
                "role_type": "DIRECTOR",
                "character_name": None,
                "billing_order": None,
            },
        ],
        "credits_payload_sha256": "a" * 64,
        "source_url": "https://api.themoviedb.org/3/movie/101/credits",
    }
    return db, engine, {"format": m.FORMAT, "items": [item]}, tmp_path / "backups"


def test_preserves_populated_roles_and_all_existing_rows(catalog):
    db, engine, plan, backups = catalog
    before = state(db)
    result = m.apply_plan(db, plan, backups)
    assert result["role_rows_added"] == {"ACTOR": 1}
    assert result["titles_filled"] == {"ACTOR": 1, "DIRECTOR": 0}
    after = state(db)
    assert before[0] == after[0]
    for table, rows in before[1].items():
        assert all(row in after[1][table] for row in rows)
        if table not in {"roles", "people", "movie_ingest_provenance"}:
            assert after[1][table] == rows
    assert len(after[1]["roles"]) == 2
    assert len(after[1]["people"]) == 2
    assert Path(result["backup"]).is_file()
    with Session(engine) as s:
        assert s.get(Movie, 1).plot == "Manual synopsis"
        assert s.get(Movie, 1).certificate == "R"


def test_repeat_is_noop(catalog):
    db, _, plan, backups = catalog
    m.apply_plan(db, plan, backups)
    before = state(db)
    result = m.apply_plan(db, plan, backups)
    assert result["role_rows_added"] == {}
    assert result["people_added"] == [] and result["provenance_added"] == []
    assert state(db) == before


@pytest.mark.parametrize("mode", ["dry", "injected"])
def test_rollback_whole_database(catalog, mode):
    db, _, plan, backups = catalog
    before = state(db)
    if mode == "dry":
        m.apply_plan(db, plan, backups, dry_run=True)
    else:
        with pytest.raises(m.CreditsError, match="injected rollback"):
            m.apply_plan(db, plan, backups, inject_failure_after=1)
    assert state(db) == before


@pytest.mark.parametrize("conflict", ["id", "year", "title", "flag", "person", "duplicate"])
def test_conflicts_refuse_and_preserve(catalog, conflict):
    db, engine, plan, backups = catalog
    with Session(engine) as s:
        if conflict == "id":
            s.get(Movie, 1).imdb_id = "tt9999999"
        if conflict == "year":
            plan["items"][0]["proof"]["years"] = [2001]
        if conflict == "title":
            plan["items"][0]["proof"]["titles"] = ["Different Movie"]
        if conflict == "flag":
            s.add(MovieFlag(movie_id=1, reason="Human review"))
        if conflict == "person":
            s.add(Person(name="Different Person", tmdb_id=30))
        if conflict == "duplicate":
            plan["items"][0]["credits"].append(dict(plan["items"][0]["credits"][0]))
        s.commit()
    before = state(db)
    with pytest.raises(m.CreditsError):
        m.apply_plan(db, plan, backups)
    assert state(db) == before


def test_exact_director_not_art_director_or_writer():
    data = {
        "cast": [{"id": 1, "name": "A", "order": 0}, {"id": 1, "name": "A"}],
        "crew": [
            {"id": 2, "name": "B", "job": "Art Director"},
            {"id": 3, "name": "C", "job": "Director"},
            {"id": 4, "name": "D", "job": "Writer"},
        ],
    }
    out = m.selected_credits(data, ["ACTOR", "DIRECTOR"])
    assert [(x["person_tmdb_id"], x["role_type"]) for x in out] == [(1, "ACTOR"), (3, "DIRECTOR")]


def test_existing_exact_person_reused_without_edits(catalog):
    db, engine, plan, backups = catalog
    with Session(engine) as s:
        s.add(Person(name="New Actor", tmdb_id=30, imdb_id="nm1234567"))
        s.commit()
    old = state(db)[1]["people"]
    result = m.apply_plan(db, plan, backups)
    assert result["people_added"] == []
    assert state(db)[1]["people"] == old


def test_source_preparation_requires_exact_identity_before_credits(catalog, monkeypatch):
    db, _, _, _ = catalog
    calls = []

    def fake(client, path, key, **params):
        calls.append(path)
        if "/credits" in path:
            pytest.fail("Credits must not be fetched for conflicting film")
        return {"id": 101, "imdb_id": "tt9999999", "title": "Example", "release_date": "2000-01-01"}

    original_client = httpx.Client

    def unexpected_request(request):
        pytest.fail("The synthetic preparation must not make a network request")

    monkeypatch.setattr(
        m.httpx,
        "Client",
        lambda: original_client(transport=httpx.MockTransport(unexpected_request)),
    )
    monkeypatch.setattr(m, "provider_json", fake)
    before = state(db)
    plan = m.prepare_plan(db, ["V0001"], "synthetic-test-key")
    assert plan["items"] == [] and "identity conflict" in plan["holds"][0]["reason"]
    assert state(db) == before


def test_fill_only_missing_director_preserving_existing_cast(catalog):
    db, engine, plan, backups = catalog
    with Session(engine) as s:
        s.query(Role).delete()
        s.add(Role(movie_id=1, person_id=1, role_type=RoleType.ACTOR, character_name="Manual cast"))
        s.commit()
    original = state(db)
    result = m.apply_plan(db, plan, backups)
    assert result["role_rows_added"] == {"DIRECTOR": 1}
    assert result["titles_filled"] == {"ACTOR": 0, "DIRECTOR": 1}
    assert all(row in state(db)[1]["roles"] for row in original[1]["roles"])


def test_late_conflict_rolls_back_earlier_movie(catalog):
    db, engine, plan, backups = catalog
    with Session(engine) as s:
        movie = Movie(vault_id="V0002", title="Second", year=2000, imdb_id="tt7654321", tmdb_id=102)
        s.add(movie)
        s.commit()
        second = json.loads(json.dumps(plan["items"][0]))
        second["expected"] = {f: getattr(movie, f) for f in m.IDENTITY_FIELDS}
        second["proof"] = {
            "tmdb_id": 102,
            "imdb_id": "tt7654321",
            "years": [2001],
            "titles": ["Second"],
        }
        plan["items"].append(second)
    before = state(db)
    with pytest.raises(m.CreditsError, match="year conflict"):
        m.apply_plan(db, plan, backups)
    assert state(db) == before


@pytest.mark.parametrize("status", [401, 429, 503])
def test_provider_status_error_does_not_expose_credentials(status):
    token = "fixture-credential-not-a-real-key"

    def handle(request):
        assert request.url.params["api_key"] == token
        return httpx.Response(status, text=f"provider echoed {token}")

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(m.CreditsError, match=f"HTTP {status}") as err:
            m.provider_json(client, "movie/101", token)
    assert token not in "".join(traceback.format_exception(err.value))


def test_provider_transport_error_does_not_expose_credentials():
    token = "fixture-transport-secret"

    def handle(request):
        raise httpx.ConnectError(f"failed {request.url}", request=request)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(m.CreditsError, match="Provider request failed") as err:
            m.provider_json(client, "movie/101", token)
    assert token not in "".join(traceback.format_exception(err.value))


def test_title_matches_only_verified_catalog_names():
    stored = dict(vault_id="FIXTURE-1", title="Example Movie", year=2000, tmdb_id=101)
    proof = dict(tmdb_id=101, years=[2000], titles=["Another Movie"])
    with pytest.raises(m.CreditsError, match="title conflict"):
        m.validate_identity(stored, proof)


@pytest.mark.parametrize("commit", [False, True])
def test_cli_apply_requires_explicit_commit(catalog, tmp_path, monkeypatch, commit):
    db, _, plan, backups = catalog
    before = state(db)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan))
    digest = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    receipt = tmp_path / "receipt.json"
    argv = [
        "backfill_missing_credits",
        "apply",
        "--database",
        str(db),
        "--plan",
        str(plan_path),
        "--plan-sha256",
        digest,
        "--backup-dir",
        str(backups),
        "--receipt",
        str(receipt),
    ]
    if commit:
        argv.append("--commit")
    monkeypatch.setattr(sys, "argv", argv)
    assert m.main() == 0
    expected = "committed" if commit else "dry_run_rolled_back"
    assert json.loads(receipt.read_text())["status"] == expected
    assert (state(db) != before) == commit
