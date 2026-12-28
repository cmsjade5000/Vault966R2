"""Compare the SQLite dev/repair schema against the model DDL, on temporary files only.

Alembic remains the release migration authority. This checks the *bootstrap* contract;
it deliberately does not migrate a deployed database or rebuild legacy tables.
"""

from collections import defaultdict

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError

import api.db as db
import api.models  # noqa: F401 - register models
from api.models import flic_memory, flic_preset  # noqa: F401 - register models


def _foreign_keys(connection, table):
    # SQLAlchemy's SQLite reflection can omit ON DELETE for inline REFERENCES.
    # Read SQLite's own FK metadata so the comparison catches changed actions,
    # including the ordering of composite FK columns.
    by_id = defaultdict(list)
    for row in connection.exec_driver_sql(
        'SELECT id, seq, "table", "from", "to", on_update, on_delete, match '
        "FROM pragma_foreign_key_list(?) ORDER BY id, seq",
        (table,),
    ):
        by_id[row[0]].append(tuple(row[2:]))
    return {tuple(rows) for rows in by_id.values()}


def _schema_contract(engine, *, legacy_tables=()):
    """Return a table-keyed, semantic structural contract for useful drift diagnostics."""
    inspector = inspect(engine)
    result = {}
    with engine.connect() as connection:
        for table in inspector.get_table_names():
            pk = tuple(inspector.get_pk_constraint(table)["constrained_columns"])
            columns = {}
            for column in inspector.get_columns(table):
                name = column["name"]
                declared_type = str(column["type"])
                nullable = column["nullable"]
                if table in legacy_tables:
                    # Historical ALTER/CREATE statements use TEXT for VARCHAR and
                    # TIMESTAMP for DATETIME. SQLite does not enforce VARCHAR lengths;
                    # these pairs share affinity. Do not ignore unrelated type changes.
                    if declared_type == "TEXT" or declared_type.startswith("VARCHAR"):
                        declared_type = "TEXT"
                    if declared_type in ("DATETIME", "TIMESTAMP"):
                        declared_type = "DATETIME"
                    # A single INTEGER PRIMARY KEY aliases the rowid, even when
                    # SQLite's table_info reports notnull=0. Text/composite PKs
                    # are not rowids and must still satisfy model nullability.
                    if pk == (name,) and declared_type == "INTEGER":
                        nullable = False
                columns[name] = (declared_type, nullable, column["default"])
            result[table] = {
                "columns": columns,
                "primary key": pk,
                "indexes": {
                    index["name"]: (
                        tuple(index["column_names"]),
                        bool(index["unique"]),
                        str(index.get("dialect_options", {}).get("sqlite_where", "")),
                    )
                    for index in inspector.get_indexes(table)
                },
                # SQLAlchemy may name constraints that legacy DDL leaves unnamed.
                # Compare enforcement (ordered columns / expression), not names.
                "unique constraints": {
                    tuple(constraint["column_names"])
                    for constraint in inspector.get_unique_constraints(table)
                },
                "foreign keys": _foreign_keys(connection, table),
                "check constraints": {
                    " ".join(constraint["sqltext"].split())
                    for constraint in inspector.get_check_constraints(table)
                },
            }
    return result


def _assert_contract(actual, expected):
    differences = []
    for table in sorted(actual.keys() | expected.keys()):
        if table not in actual:
            differences.append(f"{table}: missing table")
        elif table not in expected:
            differences.append(f"{table}: unexpected table")
        else:
            for category in expected[table]:
                if actual[table][category] != expected[table][category]:
                    differences.append(
                        f"{table}: {category}\n"
                        f"  expected {expected[table][category]!r}\n"
                        f"  actual   {actual[table][category]!r}"
                    )
    assert not differences, "SQLite bootstrap/model schema drift:\n" + "\n".join(differences)


@pytest.fixture
def temp_engines(tmp_path, monkeypatch):
    """Use independent file-backed SQLite engines, never the app's configured DB."""
    engines = []

    def make(name):
        database_url = f"sqlite:///{tmp_path / name}"
        engine = create_engine(database_url)
        event.listen(engine, "connect", db._configure_sqlite_connection)
        engines.append(engine)
        return engine

    def bootstrap(engine):
        with monkeypatch.context() as patch:
            patch.setattr(db, "engine", engine)
            patch.setattr(db, "DB_URL", str(engine.url))
            # The production bootstrap guard skips pytest. Enable the path only
            # after binding the isolated engine, and restore it immediately.
            patch.delenv("PYTEST_CURRENT_TEST", raising=False)
            patch.delenv("VAULT_SQLITE_SCHEMA_MODE", raising=False)
            assert db.should_bootstrap_sqlite_schema()
            db.bootstrap_sqlite_schema()

    yield make, bootstrap
    for engine in engines:
        engine.dispose()


def _model_schema(make):
    reference = make("model.db")
    db.Base.metadata.create_all(reference)
    return reference


def _registry_rows(engine):
    with engine.connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT vault_id, source, reason, retired_at "
                    "FROM retired_vault_ids ORDER BY vault_id"
                )
            )
        ]


def test_fresh_sqlite_bootstrap_matches_registered_model_schema(temp_engines):
    make, bootstrap = temp_engines
    reference = _model_schema(make)
    actual = make("bootstrap.db")

    bootstrap(actual)
    expected = _schema_contract(reference)
    _assert_contract(_schema_contract(actual), expected)
    registry = _registry_rows(actual)
    assert {row[0] for row in registry} == set(db.LEGACY_RETIRED_VAULT_IDS)
    assert all(row[1] == "legacy_gap" for row in registry)

    bootstrap(actual)
    _assert_contract(_schema_contract(actual), expected)
    assert _registry_rows(actual) == registry


def test_legacy_bootstrap_adds_columns_without_rewriting_existing_rows(temp_engines):
    make, bootstrap = temp_engines
    reference = _model_schema(make)
    actual = make("legacy.db")

    # A deliberately old subset of the schema, not a user database or exported
    # snapshot. These tables already exist, so create_all will leave them alone.
    statements = (
        """CREATE TABLE movies (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, year INTEGER,
            runtime INTEGER, plot TEXT, imdb_id TEXT, tmdb_id INTEGER,
            poster_url TEXT, backdrop_url TEXT
        )""",
        "CREATE INDEX ix_movies_id ON movies (id)",
        "CREATE INDEX ix_movies_year ON movies (year)",
        "CREATE INDEX ix_movies_title ON movies (title)",
        """CREATE TABLE profiles (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL DEFAULT 'reviewer',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE app_setup (
            id INTEGER PRIMARY KEY, completed BOOLEAN NOT NULL DEFAULT false,
            completed_at TIMESTAMP,
            owner_profile_id INTEGER REFERENCES profiles(id) ON DELETE SET NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE movie_flags (
            movie_id INTEGER PRIMARY KEY REFERENCES movies(id) ON DELETE CASCADE,
            reason TEXT, notes TEXT, created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        )""",
        """INSERT INTO movies (id, title, year, runtime, plot, imdb_id, tmdb_id)
            VALUES (101, 'Synthetic title', 2001, 90, 'Synthetic plot', 'tt0000001', 1)""",
        "INSERT INTO profiles (id, name, role) VALUES (7, 'Synthetic owner', 'owner')",
        "INSERT INTO app_setup (id, completed, owner_profile_id) VALUES (1, true, 7)",
        """INSERT INTO movie_flags (movie_id, reason, notes, created_at, updated_at)
            VALUES (101, 'Synthetic reason', 'Synthetic note', CURRENT_TIMESTAMP,
            CURRENT_TIMESTAMP)""",
    )
    with actual.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)

    # Preserve all original column values, including generated timestamps, and
    # assert new defaults/FKs are usable without changing ownership/history.
    legacy_tables = {"movies", "profiles", "app_setup", "movie_flags"}
    with actual.connect() as connection:
        original_columns = {
            table: tuple(column["name"] for column in inspect(connection).get_columns(table))
            for table in legacy_tables
        }
        originals = {
            table: connection.exec_driver_sql(f"SELECT * FROM {table}").all()
            for table in legacy_tables
        }

    bootstrap(actual)
    expected = _schema_contract(reference, legacy_tables=legacy_tables)
    # Existing SQLite tables are repaired additively, not rebuilt to retrofit
    # these two movie range checks. Alembic remains responsible for schema
    # migrations; a new missing check is NOT automatically ignored.
    expected["movies"]["check constraints"].remove("imdb_rating BETWEEN 0 AND 10")
    expected["movies"]["check constraints"].remove("metascore BETWEEN 0 AND 100")
    _assert_contract(_schema_contract(actual, legacy_tables=legacy_tables), expected)

    with actual.connect() as connection:
        for table, columns in original_columns.items():
            assert (
                connection.exec_driver_sql(f"SELECT {', '.join(columns)} FROM {table}").all()
                == originals[table]
            )
        assert connection.execute(
            text("SELECT personal_sign_in_only, local_setup_only, unlock_revision FROM app_setup")
        ).one() == (0, 0, 0)
        assert connection.execute(text("SELECT session_revision FROM profiles")).scalar_one() == 0
        assert (
            connection.execute(text("SELECT reported_by_profile_id FROM movie_flags")).scalar_one()
            is None
        )
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []

    with actual.begin() as connection:
        connection.execute(
            text("INSERT INTO retired_vault_ids (vault_id, source) VALUES ('V9999', 'synthetic')")
        )
    registry = _registry_rows(actual)
    bootstrap(actual)
    _assert_contract(_schema_contract(actual, legacy_tables=legacy_tables), expected)
    assert _registry_rows(actual) == registry
    with actual.connect() as connection:
        for table, columns in original_columns.items():
            assert (
                connection.exec_driver_sql(f"SELECT {', '.join(columns)} FROM {table}").all()
                == originals[table]
            )


def test_standalone_legacy_repair_table_definitions_match_models(temp_engines, monkeypatch):
    make, _ = temp_engines
    reference = _model_schema(make)
    actual = make("legacy-repair.db")
    # Build prerequisite tables with the model DDL then exercise the manual
    # CREATE TABLE fallbacks directly. Full bootstrap usually creates these
    # tables via metadata first, otherwise the duplicate DDL isn't covered.
    db.Base.metadata.create_all(
        actual,
        tables=[db.Base.metadata.tables[name] for name in ("movies", "profiles", "people")],
    )
    monkeypatch.setattr(db, "engine", actual)
    monkeypatch.setattr(db, "DB_URL", str(actual.url))
    db._ensure_sqlite_movie_columns()

    prerequisites = {"movies", "profiles", "people"}
    repaired = {
        "ai_cache",
        "app_setup",
        "maintenance_jobs",
        "movie_cast",
        "movie_crew",
        "movie_documents",
        "movie_flags",
        "movie_identity_repairs",
        "movie_ingest_provenance",
        "movie_review_checks",
        "profile_archive_batches",
        "profile_credentials",
        "retired_vault_ids",
        "setup_grants",
    }
    expected = _schema_contract(reference, legacy_tables=repaired)
    expected = {
        table: contract for table, contract in expected.items() if table in prerequisites | repaired
    }
    # The raw SQLite fallback intentionally omits the vector embedding index;
    # the model declares a Postgres IVFFlat index and fresh SQLite happens to
    # render it as a normal JSON index. Legacy SQLite doesn't need that index.
    del expected["movie_documents"]["indexes"]["ix_movie_documents_embedding"]
    _assert_contract(_schema_contract(actual, legacy_tables=repaired), expected)

    # TEXT PRIMARY KEY alone allows NULL in ordinary SQLite tables. These keys
    # must reject NULL even in manual repair-created tables, just like metadata.
    for table, insert in (
        ("ai_cache", "INSERT INTO ai_cache (cache_key, value) VALUES (NULL, '{}')"),
        (
            "profile_archive_batches",
            "INSERT INTO profile_archive_batches (id, previous_setup_completed, "
            "previous_personal_sign_in_only, previous_local_setup_only, created_at) "
            "VALUES (NULL, false, false, false, CURRENT_TIMESTAMP)",
        ),
        (
            "retired_vault_ids",
            "INSERT INTO retired_vault_ids (vault_id, source) VALUES (NULL, 'test')",
        ),
    ):
        with pytest.raises(IntegrityError, match=f"NOT NULL constraint failed: {table}"):
            with actual.begin() as connection:
                connection.exec_driver_sql(insert)


@pytest.mark.parametrize(
    ("statements", "diagnostic"),
    (
        (("DROP TABLE genres",), "genres: missing table"),
        (("ALTER TABLE movies DROP COLUMN plot",), "movies: columns"),
        (
            ("DROP INDEX ix_movies_imdb_id", "CREATE INDEX ix_movies_imdb_id ON movies (imdb_id)"),
            "movies: indexes",
        ),
        (
            (
                "DROP INDEX ix_movies_imdb_id",
                "CREATE UNIQUE INDEX ix_movies_imdb_id ON movies (tmdb_id)",
            ),
            "movies: indexes",
        ),
    ),
)
def test_schema_contract_detects_table_column_and_index_drift(temp_engines, statements, diagnostic):
    make, bootstrap = temp_engines
    actual = make("negative.db")
    reference = _model_schema(make)
    bootstrap(actual)
    with actual.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)
    with pytest.raises(AssertionError, match=diagnostic):
        _assert_contract(_schema_contract(actual), _schema_contract(reference))


@pytest.mark.parametrize(
    ("table", "original", "replacement", "diagnostic"),
    (
        ("movie_flags", "ON DELETE CASCADE", "ON DELETE RESTRICT", "foreign keys"),
        (
            "movie_cast",
            "PRIMARY KEY (movie_id, person_id)",
            "PRIMARY KEY (person_id, movie_id)",
            "primary key",
        ),
        (
            "ai_cache",
            "VARCHAR(120) NOT NULL",
            "VARCHAR(120)",
            "columns",
        ),
        (
            "movie_review_checks",
            "UNIQUE (movie_id, issue_type, issue_fingerprint)",
            "CHECK (1)",
            "unique constraints",
        ),
        (
            "movies",
            "imdb_rating BETWEEN 0 AND 10",
            "imdb_rating BETWEEN 0 AND 100",
            "check constraints",
        ),
    ),
)
def test_schema_contract_detects_constraint_drift(
    temp_engines, table, original, replacement, diagnostic
):
    make, bootstrap = temp_engines
    reference = _model_schema(make)
    actual = make("negative.db")
    bootstrap(actual)
    with actual.begin() as connection:
        ddl = connection.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"),
            {"name": table},
        ).scalar_one()
        assert original in ddl
        connection.exec_driver_sql(f"DROP TABLE {table}")
        connection.exec_driver_sql(ddl.replace(original, replacement, 1))
        # Rebuild the table's indexes, so the reported constraint drift isn't
        # merely a consequence of missing indexes.
        for index in db.Base.metadata.tables[table].indexes:
            index.create(connection)
    with pytest.raises(AssertionError, match=f"{table}: {diagnostic}"):
        _assert_contract(_schema_contract(actual), _schema_contract(reference))
