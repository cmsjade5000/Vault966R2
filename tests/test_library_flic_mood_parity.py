import re

from api.models.movie import Genre, Mood, Movie
from api.services import ask_flic


def test_library_and_flic_share_audience_and_mood_rules(client, db_session):
    family, horror = Genre(name="Family"), Genre(name="Horror")

    def mood(name):
        return db_session.query(Mood).filter_by(name=name).one_or_none() or Mood(name=name)

    scary, cozy, light = mood("Scary"), mood("Cozy"), mood("Light")
    fixtures = [
        Movie(
            id=501,
            title="Fixture Spooky Family",
            genres=[family, horror],
            moods=[scary],
            certificate=" pg ",
            runtime=95,
            gore_level="low",
        ),
        Movie(
            id=502,
            title="Fixture Adult",
            genres=[family, horror],
            moods=[scary],
            certificate="R",
        ),
        Movie(id=503, title="Fixture Unknown", genres=[family], certificate=None),
        Movie(id=504, title="Fixture Family Mood", moods=[mood("Family")], certificate="PG"),
        Movie(id=505, title="Fixture Cozy", moods=[cozy]),
        Movie(id=506, title="Fixture Light", moods=[light], genres=[horror]),
        Movie(id=507, title="Fixture Horror Only", genres=[horror]),
    ]
    for movie in fixtures:
        movie.year = 2001
        movie.tmdb_id = 900000 + movie.id
    db_session.add_all(fixtures)
    db_session.commit()

    def library(**params):
        page = client.get("/ui/movies", params={"view": "list", **params})
        assert page.status_code == 200
        return {int(x) for x in re.findall(r'data-movie-row\s+data-movie-id="(\d+)"', page.text)}

    def flic(prompt):
        return {row["id"] for row in ask_flic.search(db_session, prompt)["items"]}

    overlay = client.get("/ui/movies").text
    assert '<h3 id="filter-audience-heading">Audience</h3>' in overlay
    assert re.search(r'data-filter-value="Family"[^>]+>Family-friendly</button>', overlay)
    assert 'data-filter-value="Spooky"' in overlay
    assert library(moods="Family,Spooky", genres="Horror") == flic("family spooky horror") == {501}
    assert flic("family-friendly spooky under 100 minutes low gore") == {501}
    assert not flic("family spooky under 90 minutes low gore")
    assert not flic("family spooky under 100 minutes no gore")
    assert ask_flic.search(db_session, "family or spooky")["kind"] == "unsupported"
    assert library(moods="Spooky") == flic("spooky") == {501, 502}
    assert library(moods="Light") == flic("light") == {506}
    assert library(moods="Cozy") == flic("cozy") == {505}
    assert library(genres="Family") == {501, 502, 503}
