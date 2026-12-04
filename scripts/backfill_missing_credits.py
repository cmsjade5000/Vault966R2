#!/usr/bin/env python3
"""Prepare exact-identity TMDb credits, then apply insert-only missing role types.

No schema/service changes. Preparation is read-only; apply requires a frozen plan
hash and a fresh verified online backup. Existing people/roles are never updated.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import api.models  # noqa: F401
from api.config import settings
from api.models.movie import Movie, MovieIngestProvenance
from api.models.movie_flag import MovieFlag
from api.models.person import Person, Role, RoleType
from api.services.movie_review import get_review_queue
from api.services.source_sync import get_source_review_queue
from api.utils.provider_errors import run_provider_cli, sanitize_provider_diagnostic
from scripts.backfill_posters import normalize_title
from scripts.sqlite_maintenance import create_backup

IDENTITY_FIELDS = ("id", "vault_id", "title", "year", "imdb_id", "tmdb_id")
ROLE_TYPES = {"ACTOR", "DIRECTOR"}
FORMAT = "vault966-missing-credits-v1"


class CreditsError(RuntimeError):
    """A failed precondition; never retry a failed application blindly."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CreditsError(message)


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def row_hash(row) -> str:
    return hashlib.sha256(repr(tuple(row)).encode()).hexdigest()


def snapshot(connection):
    schema = tuple(
        tuple(r)
        for r in connection.exec_driver_sql(
            "SELECT type,name,tbl_name,sql FROM sqlite_master "
            "WHERE lower(name) NOT GLOB 'sqlite_*' ORDER BY type,name"
        )
    )
    tables = {}
    for (name,) in connection.exec_driver_sql(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ):
        quoted = '"' + name.replace('"', '""') + '"'
        tables[name] = Counter(
            row_hash(r) for r in connection.exec_driver_sql(f"SELECT * FROM {quoted}")
        )
    return schema, tables


def snapshot_summary(value):
    return {
        "schema_sha256": digest(value[0]),
        "tables": {
            name: {"rows": sum(rows.values()), "sha256": digest(sorted(rows.items()))}
            for name, rows in value[1].items()
        },
    }


def excluded_ids(session: Session) -> set[int]:
    result = {x.movie.id for x in get_source_review_queue(session) if x.movie}
    result.update(x.movie.id for x in get_review_queue(session)[0])
    result.update(session.execute(select(MovieFlag.movie_id)).scalars())
    return result


def normalized_title(value: str) -> str:
    value = re.sub(r"\s*\((?:unrated edition|unrated director's cut)\)\s*$", "", value, flags=re.I)
    value = re.sub(r":\s*Recut, Extended, Unrated\s*$", "", value, flags=re.I)
    words = normalize_title(value).split()
    if words and words[0] in {"a", "an", "the"}:
        words = words[1:]
    roman = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6"}
    return " ".join(roman.get(word, word) for word in words)


def validate_identity(expected: dict, proof: dict) -> None:
    tid = proof.get("tmdb_id")
    require(
        isinstance(tid, int) and not isinstance(tid, bool) and tid > 0, "Invalid provider film ID"
    )
    require(
        bool(expected.get("tmdb_id") or expected.get("imdb_id")),
        "No stored exact external identity",
    )
    if expected.get("tmdb_id"):
        require(tid == expected["tmdb_id"], "TMDb identity conflict")
    if expected.get("imdb_id"):
        require(proof.get("imdb_id") == expected["imdb_id"], "IMDb/TMDb identity conflict")
    require(expected.get("year") in proof.get("years", []), "Film year conflict")
    title = expected["title"]
    require(
        any(
            normalized_title(title) == normalized_title(x)
            for x in proof.get("titles", [])
            if isinstance(x, str)
        ),
        "Canonical/official-alias title conflict",
    )


def provider_json(client, path: str, key: str, **params) -> dict:
    try:
        response = client.get(
            "https://api.themoviedb.org/3/" + path,
            params={**params, "api_key": key},
            timeout=15,
        )
        if response.status_code in {401, 402, 403}:
            raise CreditsError(f"Provider access stopped: HTTP {response.status_code}")
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise CreditsError(f"Provider request failed: HTTP {error.response.status_code}") from None
    except httpx.HTTPError:
        # Never include the exception, request URL, response body, or API key.
        raise CreditsError("Provider request failed") from None
    try:
        payload = response.json()
    except ValueError:
        raise CreditsError("Provider returned invalid JSON") from None
    require(isinstance(payload, dict), "Provider returned an unexpected JSON shape")
    return payload


def selected_credits(payload: dict, wanted: list[str]) -> list[dict]:
    result = []
    seen = set()
    # Same bounded cast depth as the existing backfill, with exact Director job.
    members = [(x, "ACTOR") for x in (payload.get("cast") or [])[:12]]
    members += [
        (x, "DIRECTOR")
        for x in payload.get("crew") or []
        if str(x.get("job", "")).strip().casefold() == "director"
    ]
    for member, kind in members:
        pid, name = member.get("id"), str(member.get("name") or "").strip()
        if kind not in wanted or not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            continue
        if not name or len(name) > 200 or (kind, pid) in seen:
            continue
        seen.add((kind, pid))
        order = member.get("order") if kind == "ACTOR" else None
        if not isinstance(order, int) or isinstance(order, bool) or order < 0:
            order = None
        character = str(member.get("character") or "").strip() if kind == "ACTOR" else ""
        result.append(
            {
                "person_tmdb_id": pid,
                "name": name,
                "role_type": kind,
                "character_name": character[:200] or None,
                "billing_order": order,
            }
        )
    return result


def prepare_plan(database: Path, vault_ids: list[str], key: str) -> dict:
    require(bool(key), "Existing TMDb access is not configured")
    require(
        bool(vault_ids) and len(set(vault_ids)) == len(vault_ids),
        "An explicit unique Vault-ID selection is required",
    )

    def readonly():
        c = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
        c.execute("PRAGMA query_only=ON")
        return c

    engine = create_engine("sqlite://", creator=readonly)
    items, holds = [], []
    with Session(engine) as session, httpx.Client() as client:
        excluded = excluded_ids(session)
        catalog_count = session.query(Movie).count()
        for vault_id in vault_ids:
            movie = session.execute(select(Movie).where(Movie.vault_id == vault_id)).scalar_one()
            expected = {field: getattr(movie, field) for field in IDENTITY_FIELDS}
            wanted = sorted(ROLE_TYPES - {r.role_type.value for r in movie.roles})
            if not wanted:
                continue
            if movie.id in excluded:
                holds.append(
                    {
                        "vault_id": vault_id,
                        "title": movie.title,
                        "reason": "Existing review hold",
                        "missing_types": wanted,
                    }
                )
                continue
            try:
                tid = movie.tmdb_id
                if not tid:
                    require(bool(movie.imdb_id), "No stored exact external identity")
                    found = provider_json(
                        client, f"find/{movie.imdb_id}", key, external_source="imdb_id"
                    ).get("movie_results", [])
                    require(len(found) == 1, "Exact IMDb find did not return one movie")
                    tid = found[0]["id"]
                detail = provider_json(
                    client,
                    f"movie/{tid}",
                    key,
                    append_to_response="release_dates,alternative_titles",
                )
                years = (
                    {int(detail["release_date"][:4])}
                    if str(detail.get("release_date", ""))[:4].isdigit()
                    else set()
                )
                for territory in detail.get("release_dates", {}).get("results", []):
                    if territory.get("iso_3166_1") == "US":
                        years.update(
                            int(x["release_date"][:4])
                            for x in territory.get("release_dates", [])
                            if str(x.get("release_date", ""))[:4].isdigit()
                        )
                proof = {
                    "tmdb_id": detail.get("id"),
                    "imdb_id": detail.get("imdb_id"),
                    "years": sorted(years),
                    "titles": [detail.get("title", ""), detail.get("original_title", "")]
                    + [
                        x.get("title", "")
                        for x in detail.get("alternative_titles", {}).get("titles", [])
                    ],
                    "detail_payload_sha256": digest(detail),
                    "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                }
                validate_identity(expected, proof)
                credits = provider_json(client, f"movie/{tid}/credits", key)
                require(credits.get("id") == tid, "Credits response film ID conflict")
                selected = selected_credits(credits, wanted)
                available = sorted({x["role_type"] for x in selected})
                if not selected:
                    holds.append(
                        {
                            "vault_id": vault_id,
                            "title": movie.title,
                            "reason": "Provider has no usable requested credits",
                            "missing_types": wanted,
                        }
                    )
                    continue
                # A conflicting existing person ID/name is a hold, never a person edit.
                for credit in selected:
                    people = (
                        session.execute(
                            select(Person).where(Person.tmdb_id == credit["person_tmdb_id"])
                        )
                        .scalars()
                        .all()
                    )
                    require(
                        not people or any(p.name == credit["name"] for p in people),
                        "Existing person provider-ID/name conflict",
                    )
                items.append(
                    {
                        "expected": expected,
                        "proof": proof,
                        "role_types": available,
                        "credits": selected,
                        "credits_payload_sha256": digest(credits),
                        "source_url": f"https://api.themoviedb.org/3/movie/{tid}/credits",
                    }
                )
                for unavailable in set(wanted) - set(available):
                    holds.append(
                        {
                            "vault_id": vault_id,
                            "title": movie.title,
                            "reason": "Provider has no usable requested credits",
                            "missing_types": [unavailable],
                        }
                    )
            except CreditsError as error:
                if str(error).startswith("Provider access stopped"):
                    raise
                holds.append(
                    {
                        "vault_id": vault_id,
                        "title": movie.title,
                        "reason": str(error),
                        "missing_types": wanted,
                    }
                )
            except httpx.HTTPError as error:
                holds.append(
                    {
                        "vault_id": vault_id,
                        "title": movie.title,
                        "reason": "Provider " + type(error).__name__,
                        "missing_types": wanted,
                    }
                )
    return {
        "format": FORMAT,
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "requested_title_count": len(vault_ids),
        "catalog_movie_count": catalog_count,
        "items": items,
        "holds": holds,
    }


def apply_plan(
    database: Path,
    plan: dict,
    backup_dir: Path,
    *,
    dry_run=False,
    inject_failure_after: int | None = None,
) -> dict:
    require(plan.get("format") == FORMAT, "Unsupported plan")
    items = plan["items"]
    require(len({x["expected"]["id"] for x in items}) == len(items), "Duplicate movie target")
    # Online backup validates source and copied image; never migrate or create tables.
    backup = create_backup(database.resolve(), backup_dir.resolve(), keep=1000)
    engine = create_engine("sqlite:///" + str(database.resolve()))
    inserted_roles, inserted_people, provenance, skipped = [], [], [], []
    provider = "tmdb_credits_" + digest(plan)[:16]
    with Session(engine) as session:
        connection = session.connection()
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        before = snapshot(connection)
        require(not any(row[0] == "trigger" for row in before[0]), "Triggers are unsupported")
        ids = tuple(connection.exec_driver_sql("SELECT id,vault_id FROM movies ORDER BY id"))
        require(len(ids) == plan.get("catalog_movie_count", len(ids)), "Catalog count changed")
        excluded = excluded_ids(session)
        expected = {name: rows.copy() for name, rows in before[1].items()}
        for item in items:
            identity = item["expected"]
            movie = session.get(Movie, identity["id"])
            require(
                movie is not None
                and all(getattr(movie, f) == identity[f] for f in IDENTITY_FIELDS),
                "Live film identity changed",
            )
            validate_identity(identity, item["proof"])
            require(movie.id not in excluded, "Target entered a review hold")
            require(
                set(item["role_types"]) <= ROLE_TYPES and item["role_types"],
                "Unsupported requested role type",
            )
            populated = {r.role_type.value for r in movie.roles}
            fill = set(item["role_types"]) - populated
            if not fill:
                skipped.append(movie.vault_id)
                continue
            require(
                not session.execute(
                    select(MovieIngestProvenance.id).where(
                        MovieIngestProvenance.movie_id == movie.id,
                        MovieIngestProvenance.provider == provider,
                    )
                ).first(),
                "Partial repeat requires review",
            )
            require(
                item["source_url"]
                == f"https://api.themoviedb.org/3/movie/{item['proof']['tmdb_id']}/credits",
                "Unexpected credits source URL",
            )
            require(
                bool(re.fullmatch(r"[a-f0-9]{64}", item["credits_payload_sha256"])),
                "Invalid credits source fingerprint",
            )
            credits = [x for x in item["credits"] if x["role_type"] in fill]
            require({x["role_type"] for x in credits} == fill, "Requested credits are empty")
            seen = set()
            for credit in credits:
                pid, name = credit["person_tmdb_id"], credit["name"]
                require(
                    isinstance(pid, int)
                    and not isinstance(pid, bool)
                    and pid > 0
                    and isinstance(name, str)
                    and 0 < len(name.strip()) <= 200,
                    "Invalid person identity",
                )
                require(
                    name == name.strip()
                    and (
                        credit["character_name"] is None
                        or isinstance(credit["character_name"], str)
                        and len(credit["character_name"]) <= 200
                    ),
                    "Invalid credit character/name",
                )
                order = credit["billing_order"]
                require(
                    order is None
                    or isinstance(order, int)
                    and not isinstance(order, bool)
                    and order >= 0,
                    "Invalid credit billing order",
                )
                pair = (credit["role_type"], pid)
                require(pair not in seen, "Duplicate provider credit")
                seen.add(pair)
                people = (
                    session.execute(select(Person).where(Person.tmdb_id == pid)).scalars().all()
                )
                exact = sorted((p for p in people if p.name == name), key=lambda p: p.id)
                require(not people or bool(exact), "Existing person provider-ID/name conflict")
                if exact:
                    person = exact[0]
                else:
                    person = Person(name=name, tmdb_id=pid, imdb_id=None)
                    session.add(person)
                    session.flush()
                    raw = connection.exec_driver_sql(
                        "SELECT * FROM people WHERE id=?", (person.id,)
                    ).one()
                    expected["people"].update({row_hash(raw): 1})
                    inserted_people.append(person.id)
                role = Role(
                    movie_id=movie.id,
                    person_id=person.id,
                    role_type=RoleType(credit["role_type"]),
                    character_name=credit["character_name"],
                    billing_order=credit["billing_order"],
                )
                session.add(role)
                session.flush()
                raw = connection.exec_driver_sql("SELECT * FROM roles WHERE id=?", (role.id,)).one()
                expected["roles"].update({row_hash(raw): 1})
                inserted_roles.append(
                    {
                        "id": role.id,
                        "movie_id": movie.id,
                        "vault_id": movie.vault_id,
                        "role_type": credit["role_type"],
                    }
                )
                if inject_failure_after and len(inserted_roles) >= inject_failure_after:
                    raise CreditsError("Test-only injected rollback")
            evidence = {
                "proof": item["proof"],
                "role_types_filled": sorted(fill),
                "credits_payload_sha256": item["credits_payload_sha256"],
                "policy": "Only empty ACTOR/DIRECTOR types; exact Director job; insert-only",
            }
            record = MovieIngestProvenance(
                movie_id=movie.id,
                provider=provider,
                provider_id=str(item["proof"]["tmdb_id"]),
                source_url=item["source_url"],
                payload_sha=item["credits_payload_sha256"],
                notes=json.dumps(evidence, sort_keys=True),
            )
            session.add(record)
            session.flush()
            raw = connection.exec_driver_sql(
                "SELECT * FROM movie_ingest_provenance WHERE id=?", (record.id,)
            ).one()
            expected["movie_ingest_provenance"].update({row_hash(raw): 1})
            provenance.append(record.id)
        after = snapshot(connection)
        require(before[0] == after[0] and expected == after[1], "Unexpected schema or row change")
        require(
            tuple(connection.exec_driver_sql("SELECT id,vault_id FROM movies ORDER BY id")) == ids,
            "Movies or stable IDs changed",
        )
        require(
            [r[0] for r in connection.exec_driver_sql("PRAGMA integrity_check")] == ["ok"],
            "Database integrity failed",
        )
        require(
            not connection.exec_driver_sql("PRAGMA foreign_key_check").all(),
            "Foreign-key validation failed",
        )
        if dry_run:
            session.rollback()
        else:
            session.commit()
    return {
        "status": "dry_run_rolled_back" if dry_run else "committed",
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "backup": backup.backup,
        "provider": provider,
        "movie_count": len(ids),
        "role_rows_added": dict(Counter(x["role_type"] for x in inserted_roles)),
        "titles_filled": dict(
            (kind, len({x["movie_id"] for x in inserted_roles if x["role_type"] == kind}))
            for kind in sorted(ROLE_TYPES)
        ),
        "roles_added": inserted_roles,
        "people_added": inserted_people,
        "provenance_added": provenance,
        "populated_titles_skipped": skipped,
        "before": snapshot_summary(before),
        "after": snapshot_summary(after),
        "existing_rows_schema_and_movies_preserved": True,
        "integrity_check": "ok",
        "foreign_key_errors": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "apply"))
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--vault-ids", help="Explicit comma-separated IDs for preparation")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--receipt", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview and roll back (default)")
    mode.add_argument("--commit", action="store_true", help="Explicitly commit the reviewed plan")
    args = parser.parse_args()
    require(args.database.is_file(), "Database must already exist")
    if args.command == "prepare":
        require(not (args.commit or args.dry_run), "Apply flags do not belong to prepare")
        require(bool(args.vault_ids), "Explicit selection required")
        plan = prepare_plan(args.database, args.vault_ids.split(","), settings.tmdb_api_key)
        with args.plan.open("x", encoding="utf-8") as handle:
            json.dump(plan, handle, indent=2)
            handle.write("\n")
        print(
            json.dumps(
                {
                    "planned_titles": len(plan["items"]),
                    "holds": len(plan["holds"]),
                    "plan_sha256": hashlib.sha256(args.plan.read_bytes()).hexdigest(),
                }
            )
        )
    else:
        require(args.backup_dir is not None and args.receipt is not None, "Backup/receipt required")
        require(not args.receipt.exists(), "Receipt exists; inspect before retrying")
        data = args.plan.read_bytes()
        require(hashlib.sha256(data).hexdigest() == args.plan_sha256, "Plan hash mismatch")
        result = apply_plan(
            args.database, json.loads(data), args.backup_dir, dry_run=not args.commit
        )
        result["plan_sha256"] = args.plan_sha256
        args.receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    k: v
                    for k, v in result.items()
                    if k
                    not in {"before", "after", "roles_added", "people_added", "provenance_added"}
                }
            )
        )
    return 0


def cli() -> int:
    # HTTPX INFO logging would include query parameters on legacy TMDb authentication.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        return run_provider_cli(main)
    except CreditsError as error:
        print(sanitize_provider_diagnostic(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(cli())
