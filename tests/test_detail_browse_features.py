import html
import json
import re

from api.models.movie import Movie
from api.models.person import Person, Role, RoleType
from core.collection_identity_rules import expected_collection, identity_groups, uncertainty_reason


def test_detail_credit_pills_are_identical_and_filter_by_role(client, db_session):
    actor = Person(name="Ari Example", tmdb_id=90001)
    director = Person(name="Ari Example", tmdb_id=90002)
    bond = Movie(
        title="Goldfinger",
        year=1964,
        imdb_id="tt0058150",
        tmdb_id=658,
        owned_4k=True,
        imdb_rating=7.7,
        rt_score=99,
        roles=[Role(person=actor, role_type=RoleType.ACTOR, character_name="Bond")],
    )
    other = Movie(
        title="Example sequel", owned_4k=False, roles=[Role(person=actor, role_type=RoleType.ACTOR)]
    )
    wrong = Movie(
        title="Different film",
        year=2022,
        runtime=100,
        imdb_id="tt9999902",
        tmdb_id=9999902,
        roles=[Role(person=director, role_type=RoleType.DIRECTOR)],
    )
    db_session.add_all([bond, other, wrong])
    db_session.commit()
    p = client.get(f"/ui/movies/{bond.id}")
    assert p.status_code == 200
    assert p.text.count(f"actor_id={actor.id}") == 2
    assert "data-story-group-pill" in p.text and "story_group=bond-connery" in p.text
    assert 'data-rating-band="strong"' in p.text
    assert 'aria-label="Writers"' not in p.text
    assert '<h3 class="cast-crew-summary__label">Mood</h3>' not in p.text
    assert (
        'data-browse-filter="actor_id"'
        in client.get("/ui/movies", params={"actor_id": actor.id}).text
    )
    r = client.get("/ui/movies", params={"actor_id": actor.id, "owned_4k": 1})
    assert r.status_code == 200
    assert "Actor: Ari Example" in r.text
    samples = json.loads(html.unescape(re.search(r"data-examples='(.*?)'", r.text).group(1)))
    assert "Goldfinger" in samples
    assert "Example sequel" not in samples and "Different film" not in samples
    assert (
        client.get("/movies/picks", params={"actor_id": actor.id, "owned_4k": 1}).json()["id"]
        == bond.id
    )
    assert client.get("/movies/picks", params={"director_id": director.id}).json()["id"] == wrong.id
    assert client.get("/movies/picks", params={"actor_id": director.id}).status_code == 404


def test_curated_group_requires_exact_public_identity(client, db_session):
    exact = Movie(title="Goldfinger", year=1964, imdb_id="tt0058150", tmdb_id=658)
    conflict = Movie(title="Goldfinger", year=1964, imdb_id="tt9999901", tmdb_id=9999901)
    db_session.add_all([exact, conflict])
    db_session.commit()
    assert identity_groups(exact) == {"bond", "bond-connery"}
    assert expected_collection(exact) == "James Bond Collection"
    assert not identity_groups(conflict)
    assert uncertainty_reason(conflict)
    assert "story_group=bond-connery" in client.get(f"/ui/movies/{exact.id}").text
    assert "story_group=bond-connery" not in client.get(f"/ui/movies/{conflict.id}").text
    assert (
        client.get("/movies/picks", params={"story_group": "bond-connery"}).json()["id"] == exact.id
    )


def test_admin_content_editor_saves_only_labels(client, db_session, login_profile):
    movie = Movie(title="A quiet example", year=2022, imdb_id="tt9999903", tmdb_id=9999903)
    db_session.add(movie)
    db_session.commit()
    movie_id = movie.id
    login_profile(1)
    page = client.get(f"/ui/movies/{movie_id}")
    assert page.status_code == 200
    proof = re.search(r'name="revision" value="([a-f0-9]{64})"', page.text).group(1)
    assert page.text.index("data-content-editor") > page.text.index("data-edit-dialog")
    route = f"/ui/movies/{movie_id}/content-levels"
    data = {"revision": proof, "scare_level": "low", "gore_level": "moderate"}
    assert (
        client.post(
            route, data=data, headers={"Origin": "https://other.invalid"}, follow_redirects=False
        ).status_code
        == 403
    )
    saved = client.post(
        route, data=data, headers={"Origin": "http://testserver"}, follow_redirects=False
    )
    assert saved.status_code == 303
    db_session.expire_all()
    current = db_session.get(Movie, movie_id)
    assert current.scare_level == "low" and current.gore_level == "moderate"
    assert current.title == "A quiet example" and current.imdb_id == "tt9999903"
    assert (
        client.post(
            route, data=data, headers={"Origin": "http://testserver"}, follow_redirects=False
        ).status_code
        == 409
    )
