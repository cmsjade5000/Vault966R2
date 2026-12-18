import re

from api.models.mood_review import MoodReviewDecision
from api.models.movie import Genre, Mood, Movie

URL = "/ui/movies/health/moods"
ORIGIN = {"Origin": "http://testserver"}


def setup_titles(db):
    risky = db.get(Movie, 1)
    risky.title = "Fixture Slasher"
    risky.vault_id = "V9101"
    risky.plot = "In a small town a killer stalks survivors."
    risky.runtime = 91
    scary = Mood(name="Scary")
    cozy = Mood(name="Cozy")
    risky.genres = [Genre(name="Horror")]
    risky.moods = [cozy, scary, *risky.moods]
    positive = db.get(Movie, 2)
    positive.title = "Fixture Warm Watch"
    positive.plot = "A heartwarming story about kindness and hope."
    positive.keywords = ["cozy", "feel-good"]
    positive.moods.append(cozy)
    db.commit()
    return risky.id, positive.id


def proof(page, action="apply"):
    if action == "undo":
        form = re.search(
            r"<form[^>]*>(?:(?!</form>).)*value=\"undo\"(?:(?!</form>).)*</form>", page.text, re.S
        )
    else:
        form = re.search(
            r"<form[^>]*action=\"" + URL + r"/decision\"[^>]*>.*?</form>", page.text, re.S
        )
    assert form, page.text[:350]
    return re.search(r'name="proof" value="([a-f0-9]{64})"', form.group(0))[1]


def send(client, movie_id, action, sig, *, lane="cozy", origin=ORIGIN):
    return client.post(
        URL + "/decision",
        data={"movie_id": movie_id, "lane": lane, "action": action, "proof": sig},
        headers=origin,
        follow_redirects=False,
    )


def names(db, movie_id):
    db.expire_all()
    return {m.name for m in db.get(Movie, movie_id).moods}


def test_read_apply_and_undo_only_cozy(client, db_session):
    movie_id, neighbor = setup_titles(db_session)
    prior, other = names(db_session, movie_id), names(db_session, neighbor)
    page = client.get(URL)
    assert page.status_code == 200
    assert page.headers["cache-control"] == "private, no-store"
    assert "Mood Review" in client.get("/ui/movies/health").text
    assert "Fixture Slasher" in page.text
    assert "Fixture Warm Watch" not in page.text
    assert "Synopsis: small town" in page.text
    assert "Current moods" in page.text and "Proposed moods" in page.text
    assert names(db_session, movie_id) == prior
    assert db_session.query(MoodReviewDecision).count() == 0
    sig = proof(page)
    assert send(client, movie_id, "apply", sig).status_code == 303
    assert names(db_session, movie_id) == prior - {"Cozy"}
    assert names(db_session, neighbor) == other
    assert send(client, movie_id, "apply", sig).status_code == 409
    undo = proof(client.get(URL), "undo")
    assert send(client, movie_id, "undo", undo).status_code == 303
    assert names(db_session, movie_id) == prior
    assert db_session.query(MoodReviewDecision).one().undone_at
    assert send(client, movie_id, "apply", sig).status_code == 409


def test_keep_is_sticky_but_skip_resurfaces_on_changed_evidence(client, db_session):
    movie_id, _ = setup_titles(db_session)
    before = names(db_session, movie_id)
    assert send(client, movie_id, "skip", proof(client.get(URL))).status_code == 303
    assert "No titles waiting" in client.get(URL).text
    db_session.get(Movie, movie_id).runtime = 92
    db_session.commit()
    assert send(client, movie_id, "keep", proof(client.get(URL))).status_code == 303
    db_session.get(Movie, movie_id).runtime = 93
    db_session.commit()
    assert "No titles waiting" in client.get(URL).text
    assert names(db_session, movie_id) == before
    assert send(client, movie_id, "undo", proof(client.get(URL), "undo")).status_code == 303
    assert "Current moods" in client.get(URL).text


def test_stale_preview_and_later_edits_block_undo(client, db_session):
    movie_id, _ = setup_titles(db_session)
    old = proof(client.get(URL))
    movie = db_session.get(Movie, movie_id)
    movie.runtime = 105
    db_session.commit()
    assert send(client, movie_id, "apply", old).status_code == 409
    assert send(client, movie_id, "apply", proof(client.get(URL))).status_code == 303
    undo = proof(client.get(URL), "undo")
    movie = db_session.get(Movie, movie_id)
    movie.moods.append(Mood(name="Light"))
    db_session.commit()
    assert send(client, movie_id, "undo", undo).status_code == 409
    assert "Cozy" not in names(db_session, movie_id)
    assert "Light" in names(db_session, movie_id)


def test_admin_and_same_origin_gate(client, db_session, login_profile):
    movie_id, _ = setup_titles(db_session)
    old = proof(client.get(URL))
    assert send(client, movie_id, "apply", old, origin={}).status_code == 403
    assert (
        send(client, movie_id, "apply", old, origin={"Origin": "https://other.test"}).status_code
        == 403
    )
    login_profile(2)
    assert client.get(URL).status_code == 403
    assert send(client, movie_id, "apply", old).status_code == 403


def test_untagged_lane_omits_apply_without_good_evidence(client, db_session):
    film = db_session.get(Movie, 1)
    film.moods = []
    db_session.commit()
    page = client.get(URL, params={"lane": "untagged"})
    assert "No suggestion" in page.text
    assert 'value="apply"' not in page.text
    assert ("too weak" in page.text) and (names(db_session, 1) == set())
    assert send(client, 1, "apply", proof(page), lane="untagged").status_code == 409


def test_untagged_multi_source_suggestion(client, db_session):
    film = db_session.get(Movie, 1)
    film.moods = []
    film.genres = [Genre(name="Thriller")]
    film.plot = "The detective must survive a deadly threat."
    film.keywords = ["assassin", "revenge"]
    db_session.add(Mood(name="Intense"))
    db_session.commit()
    page = client.get(URL, params={"lane": "untagged"})
    assert "Recorded cues from multiple sources" in page.text
    assert send(client, 1, "apply", proof(page), lane="untagged").status_code == 303
    assert names(db_session, 1) == {"Intense"}


def test_manual_untagged_label_is_validated_and_undoable(client, db_session):
    db_session.get(Movie, 1).moods = []
    db_session.commit()
    page = client.get(URL, params={"lane": "untagged"})
    assert "Choose a mood yourself" in page.text
    data = {"movie_id": 1, "lane": "untagged", "action": "label", "proof": proof(page)}
    for bad in ["Made up", "General"]:
        response = client.post(URL + "/decision", data={**data, "label": bad}, headers=ORIGIN)
        assert response.status_code == 422
    response = client.post(
        URL + "/decision",
        data={**data, "label": "Thoughtful"},
        headers=ORIGIN,
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert names(db_session, 1) == {"Thoughtful"}
    page = client.get(URL, params={"lane": "untagged"})
    assert send(client, 1, "undo", proof(page, "undo"), lane="untagged").status_code == 303
    assert names(db_session, 1) == set()


def test_release_migration_is_additive_for_previous_head(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    from pathlib import Path

    path = tmp_path / "vault-mood-migration.sqlite"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path}"}
    root = Path(__file__).resolve().parents[1]

    def migrate(direction, revision):
        subprocess.run(
            [sys.executable, "-m", "alembic", direction, revision],
            cwd=root,
            env=env,
            check=True,
            timeout=60,
            capture_output=True,
        )

    migrate("upgrade", "202612090002")
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO movies (id, title) VALUES (820001, 'Fixture only')")
        db.execute("INSERT INTO moods (id, name) VALUES (820001, 'Cozy')")
        db.execute("INSERT INTO movie_moods VALUES (820001, 820001)")
    migrate("upgrade", "202612180001")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT * FROM movie_moods").fetchall() == [(820001, 820001)]
        assert db.execute("SELECT count(*) FROM mood_review_decisions").fetchone() == (0,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    migrate("downgrade", "202612090002")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT * FROM movie_moods").fetchall() == [(820001, 820001)]
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name='mood_review_decisions'"
        ).fetchall()
