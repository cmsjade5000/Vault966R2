"""Synthetic fixtures only. Run with python -m unittest discover -s tests."""

import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from api.main import app  # noqa: F401  register the production models
from api.db import Base
from api.models.movie import Genre, Mood, Movie
from api.models.person import Person, Role, RoleType
from api.services.ui.library_search_examples import _plot_phrase, library_search_examples
from core.movie_filters import MovieFilterParams, apply_filters


class LibraryExamplesTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.movies = self.db.query(Movie)

    def test_all_six_categories_search_the_eligible_movie(self):
        film = Movie(
            title="Signal & Snow",
            year=2004,
            owned_4k=True,
            genres=[Genre(name="Horror")],
            moods=[Mood(name="Scary")],
            plot="A radio tower above the valley receives a strange transmission.",
            keywords=["near miss", "Radio Tower"],
            roles=[
                Role(role_type=RoleType.ACTOR, person=Person(name="Lee O’Day")),
                Role(role_type=RoleType.DIRECTOR, person=Person(name="Rae Mint")),
            ],
        )
        self.db.add_all([film, Movie(title="Excluded", owned_4k=None)])
        self.db.flush()
        filtered = apply_filters(
            self.movies,
            MovieFilterParams(owned_4k=True, genres=("Horror",), moods=("Scary",)),
        )
        terms = library_search_examples(filtered)
        self.assertCountEqual(
            terms, ["Signal & Snow", "2004", "Horror", "radio tower", "Lee O’Day", "Rae Mint"]
        )
        for term in terms:
            self.assertEqual(apply_filters(filtered, MovieFilterParams(q=term)).all(), [film])

    def test_no_static_fallback_and_new_inserts(self):
        self.assertEqual(library_search_examples(self.movies), [])
        self.db.add(Movie(title="The Untagged Film"))
        self.db.flush()
        self.assertEqual(library_search_examples(self.movies), ["The Untagged Film"])
        self.db.add(Movie(title="Different Film"))
        self.db.flush()
        self.assertCountEqual(
            library_search_examples(self.movies), ["The Untagged Film", "Different Film"]
        )

    def test_only_filtered_eligible_terms(self):
        self.db.add_all(
            [
                Movie(title="Outside Scope", owned_4k=False),
                Movie(title="Still Eligible", owned_4k=True),
            ]
        )
        self.db.flush()
        self.assertEqual(
            library_search_examples(apply_filters(self.movies, MovieFilterParams(owned_4k=True))),
            ["Still Eligible"],
        )

    def test_duplicates_long_and_untypable_strings(self):
        self.db.add_all(Movie(title=t) for t in ("Echo", "Echo", " ", "X\nY", "🎟" * 61))
        self.db.flush()
        self.assertEqual(library_search_examples(self.movies), ["Echo"])

    def test_optional_query_failure_returns_neutral(self):
        with patch.object(self.db, "execute", side_effect=OperationalError("", {}, Exception())):
            self.assertEqual(library_search_examples(self.movies), [])

    def test_plot_is_a_whole_early_phrase(self):
        for plot, tags in [
            ("The opening. Later, a radio tower", ["radio tower"]),
            ("No tag", None),
            ("a radio tower", "radio tower"),
            ("a radio tower", ["unrelated tag"]),
            ("radio towers", ["radio tower"]),
            ("x " * 88 + "radio tower", ["radio tower"]),
            ("a tower", ["tower"]),
        ]:
            self.assertIsNone(_plot_phrase(plot, tags))

    def test_sample_bounded_and_not_paginated(self):
        self.db.add_all(Movie(title=f"Entry {i}", year=1920 + i) for i in range(90))
        self.db.flush()
        statements = []
        event.listen(
            self.db.bind, "before_cursor_execute", lambda c, cur, sql, *a: statements.append(sql)
        )
        # Inject deterministic order only into the outer film sample. Mocking
        # func.random globally also replaced the genre subquery ORDER BY with
        # the correlated Movie.id, unsupported by some SQLite versions.
        with patch(
            "api.services.ui.library_search_examples._movie_sample_order",
            return_value=Movie.id.desc(),
        ):
            terms = library_search_examples(self.movies)
        self.assertEqual(len(statements), 2)
        self.assertEqual(len(terms), 6)
        self.assertTrue(all(int(t.split()[-1]) >= 66 for t in terms if t.startswith("Entry ")))
