"""Exact-film collection and era rules; no actor-name or fuzzy title matching.

Sources: public film identity pairs, https://www.007.com/the-films/,
individual IMDb title URLs (https://www.imdb.com/title/<imdb_id>/), and Halloween
Ends film classification https://ifco.ie/en/ifco/pages/ED133F860033B9BA.
New imports inherit these groups automatically at read/query time, without
duplicating or overwriting provider collection metadata.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FilmIdentity:
    titles: tuple[str, ...]
    year: int
    imdb_id: str
    tmdb_id: int | None
    groups: tuple[str, ...]


IDENTITY_RULES = (
    FilmIdentity(("Die Another Day",), 2002, "tt0246460", 36669, ("bond-brosnan", "bond")),
    FilmIdentity(
        ("Fantastic Beasts and Where to Find Them",),
        2016,
        "tt3183660",
        259316,
        ("wizarding-world",),
    ),
    FilmIdentity(
        ("Fantastic Beasts: The Crimes of Grindelwald",),
        2018,
        "tt4123430",
        338952,
        ("wizarding-world",),
    ),
    FilmIdentity(
        ("Fantastic Beasts: The Secrets of Dumbledore",),
        2022,
        "tt4123432",
        338953,
        ("wizarding-world",),
    ),
    FilmIdentity(("GoldenEye",), 1995, "tt0113189", 710, ("bond-brosnan", "bond")),
    FilmIdentity(
        ("Halloween (2018)", "Halloween"),
        2018,
        "tt1502407",
        424139,
        ("halloween-timeline", "halloween"),
    ),
    FilmIdentity(
        ("Halloween Kills (Extended Cut)", "Halloween Kills"),
        2021,
        "tt10665338",
        610253,
        ("halloween-timeline", "halloween"),
    ),
    FilmIdentity(
        ("Harry Potter and the Chamber of Secrets",), 2002, "tt0295297", 672, ("wizarding-world",)
    ),
    FilmIdentity(
        (
            "Harry Potter and the Deathly Hallows – Part 1",
            "Harry Potter and the Deathly Hallows: Part 1",
        ),
        2010,
        "tt0926084",
        12444,
        ("wizarding-world",),
    ),
    FilmIdentity(
        (
            "Harry Potter and the Deathly Hallows, Part 2",
            "Harry Potter and the Deathly Hallows: Part 2",
        ),
        2011,
        "tt1201607",
        12445,
        ("wizarding-world",),
    ),
    FilmIdentity(
        ("Harry Potter and the Goblet of Fire",), 2005, "tt0330373", 674, ("wizarding-world",)
    ),
    FilmIdentity(
        ("Harry Potter and the Half-Blood Prince",), 2009, "tt0417741", 767, ("wizarding-world",)
    ),
    FilmIdentity(
        ("Harry Potter and the Order of the Phoenix",), 2007, "tt0373889", 675, ("wizarding-world",)
    ),
    FilmIdentity(
        ("Harry Potter and the Prisoner of Azkaban",), 2004, "tt0304141", 673, ("wizarding-world",)
    ),
    FilmIdentity(
        ("Harry Potter and the Sorcerer's Stone",), 2001, "tt0241527", 671, ("wizarding-world",)
    ),
    FilmIdentity(("Skyfall",), 2012, "tt1074638", 37724, ("bond-craig", "bond")),
    FilmIdentity(("Spectre",), 2015, "tt2379713", 206647, ("bond-craig", "bond")),
    FilmIdentity(("Spider-Man",), 2002, "tt0145487", 557, ("spider-man", "spider-man-maguire")),
    FilmIdentity(("Spider-Man 2",), 2004, "tt0316654", 558, ("spider-man", "spider-man-maguire")),
    FilmIdentity(("Spider-Man 3",), 2007, "tt0413300", 559, ("spider-man", "spider-man-maguire")),
    FilmIdentity(
        ("Spider-Man: Across the Spider-Verse",),
        2023,
        "tt9362722",
        569094,
        ("spider-man", "spider-man-verse"),
    ),
    FilmIdentity(
        ("Spider-Man: Far From Home",),
        2019,
        "tt6320628",
        429617,
        ("spider-man", "spider-man-holland"),
    ),
    FilmIdentity(
        ("Spider-Man: No Way Home",),
        2021,
        "tt10872600",
        634649,
        ("spider-man", "spider-man-holland"),
    ),
    FilmIdentity(
        ("Star Trek Beyond",), 2016, "tt2660888", 188927, ("star-trek", "star-trek-kelvin")
    ),
    FilmIdentity(
        ("Star Trek Into Darkness",), 2013, "tt1408101", 54138, ("star-trek", "star-trek-kelvin")
    ),
    FilmIdentity(
        ("The Amazing Spider-Man 2",),
        2014,
        "tt1872181",
        102382,
        ("spider-man", "spider-man-garfield"),
    ),
    FilmIdentity(("The World Is Not Enough",), 1999, "tt0143145", 36643, ("bond-brosnan", "bond")),
    FilmIdentity(("Tomorrow Never Dies",), 1997, "tt0120347", 714, ("bond-brosnan", "bond")),
    FilmIdentity(("X-Men",), 2000, "tt0120903", 36657, ("x-men-original", "x-men")),
    FilmIdentity(
        ("X-Men: Dark Phoenix",), 2019, "tt6565702", 320288, ("x-men-first-class", "x-men")
    ),
    FilmIdentity(
        ("X-Men: Days of Future Past",), 2014, "tt1877832", 127585, ("x-men-first-class", "x-men")
    ),
    FilmIdentity(("X-Men: First Class",), 2011, "tt1270798", 49538, ("x-men-first-class", "x-men")),
    FilmIdentity(("X-Men: The Last Stand",), 2006, "tt0376994", 36668, ("x-men-original", "x-men")),
    FilmIdentity(("X2: X-Men United", "X2"), 2003, "tt0290334", 36658, ("x-men-original", "x-men")),
    FilmIdentity(
        ("Clear and Present Danger",), 1994, "tt0109444", 9331, ("jack-ryan-ford", "jack-ryan")
    ),
    FilmIdentity(
        ("The Hunt for Red October",), 1990, "tt0099810", 1669, ("jack-ryan-baldwin", "jack-ryan")
    ),
    FilmIdentity(("Halloween",), 1978, "tt0077651", 948, ("halloween-timeline", "halloween")),
    FilmIdentity(("No Time to Die",), 2021, "tt2382320", 370172, ("bond-craig", "bond")),
    FilmIdentity(("Patriot Games",), 1992, "tt0105112", 9869, ("jack-ryan-ford", "jack-ryan")),
    FilmIdentity(
        ("Spider-Man: Homecoming",), 2017, "tt2250912", 315635, ("spider-man", "spider-man-holland")
    ),
    FilmIdentity(("X-Men: Apocalypse",), 2016, "tt3385516", 246655, ("x-men-first-class", "x-men")),
    FilmIdentity(
        ("Star Trek II: The Wrath of Khan",),
        1982,
        "tt0084726",
        154,
        ("star-trek", "star-trek-original"),
    ),
    FilmIdentity(
        ("Star Trek V: The Final Frontier",),
        1989,
        "tt0098382",
        172,
        ("star-trek", "star-trek-original"),
    ),
    FilmIdentity(
        ("Star Trek: The Motion Picture",),
        1979,
        "tt0079945",
        152,
        ("star-trek", "star-trek-original"),
    ),
    FilmIdentity(("Star Trek: Nemesis",), 2002, "tt0253754", 201, ("star-trek", "star-trek-tng")),
    FilmIdentity(
        ("Star Trek VI: The Undiscovered Country",),
        1991,
        "tt0102975",
        174,
        ("star-trek", "star-trek-original"),
    ),
    FilmIdentity(
        ("Star Trek IV: The Voyage Home",),
        1986,
        "tt0092007",
        168,
        ("star-trek", "star-trek-original"),
    ),
    FilmIdentity(
        ("Star Trek: Insurrection",), 1998, "tt0120844", 200, ("star-trek", "star-trek-tng")
    ),
    FilmIdentity(
        ("Star Trek III: The Search for Spock",),
        1984,
        "tt0088170",
        157,
        ("star-trek", "star-trek-original"),
    ),
    FilmIdentity(
        ("Star Trek: First Contact",), 1996, "tt0117731", 199, ("star-trek", "star-trek-tng")
    ),
    FilmIdentity(
        ("Star Trek: Generations",), 1994, "tt0111280", 193, ("star-trek", "star-trek-tng")
    ),
    FilmIdentity(("Casino Royale",), 2006, "tt0381061", 36557, ("bond-craig", "bond")),
    FilmIdentity(("Quantum of Solace",), 2008, "tt0830515", 10764, ("bond-craig", "bond")),
    FilmIdentity(("Dr. No",), 1962, "tt0055928", 646, ("bond-connery", "bond")),
    FilmIdentity(("From Russia with Love",), 1963, "tt0057076", 657, ("bond-connery", "bond")),
    FilmIdentity(("Goldfinger",), 1964, "tt0058150", 658, ("bond-connery", "bond")),
    FilmIdentity(("Thunderball",), 1965, "tt0059800", 660, ("bond-connery", "bond")),
    FilmIdentity(("You Only Live Twice",), 1967, "tt0062512", 667, ("bond-connery", "bond")),
    FilmIdentity(("Diamonds Are Forever",), 1971, "tt0066995", 681, ("bond-connery", "bond")),
    FilmIdentity(
        ("On Her Majesty's Secret Service",), 1969, "tt0064757", None, ("bond-lazenby", "bond")
    ),
    FilmIdentity(("Live and Let Die",), 1973, "tt0070328", None, ("bond-moore", "bond")),
    FilmIdentity(("The Man with the Golden Gun",), 1974, "tt0071807", None, ("bond-moore", "bond")),
    FilmIdentity(("The Spy Who Loved Me",), 1977, "tt0076752", None, ("bond-moore", "bond")),
    FilmIdentity(("Moonraker",), 1979, "tt0079574", None, ("bond-moore", "bond")),
    FilmIdentity(("For Your Eyes Only",), 1981, "tt0082398", None, ("bond-moore", "bond")),
    FilmIdentity(("Octopussy",), 1983, "tt0086034", None, ("bond-moore", "bond")),
    FilmIdentity(("A View to a Kill",), 1985, "tt0090264", None, ("bond-moore", "bond")),
    FilmIdentity(("The Living Daylights",), 1987, "tt0093428", None, ("bond-dalton", "bond")),
    FilmIdentity(("Licence to Kill",), 1989, "tt0097742", None, ("bond-dalton", "bond")),
    FilmIdentity(("Star Trek",), 2009, "tt0796366", None, ("star-trek-kelvin", "star-trek")),
    FilmIdentity(
        ("The Amazing Spider-Man",), 2012, "tt0948470", None, ("spider-man-garfield", "spider-man")
    ),
    FilmIdentity(
        ("Spider-Man: Into the Spider-Verse",),
        2018,
        "tt4633694",
        None,
        ("spider-man-verse", "spider-man"),
    ),
    FilmIdentity(
        ("The Sum of All Fears",), 2002, "tt0164184", 4614, ("jack-ryan-affleck", "jack-ryan")
    ),
    FilmIdentity(
        ("Jack Ryan: Shadow Recruit",), 2014, "tt1205537", 137094, ("jack-ryan-pine", "jack-ryan")
    ),
    FilmIdentity(
        ("Halloween Ends",), 2022, "tt10665342", 616820, ("halloween-timeline", "halloween")
    ),
)

RULES_BY_GROUP = {
    key: tuple(rule for rule in IDENTITY_RULES if key in rule.groups)
    for key in {key for rule in IDENTITY_RULES for key in rule.groups}
}


def _title(value):
    return (value or "").strip().lower()


# Documented alternate regional release years, never a blanket +/-1 tolerance.
# https://catalog.afi.com/Film/22934-DR-NO
# https://catalog.afi.com/Film/22487-FROM-RUSSIAWITHLOVE
REGIONAL_RELEASE_YEARS = {"tt0055928": (1963,), "tt0057076": (1964,)}


def _years(rule):
    return (rule.year, *REGIONAL_RELEASE_YEARS.get(rule.imdb_id, ()))


def matches(rule, movie):
    if movie.year not in _years(rule) or _title(movie.title) not in {
        _title(t) for t in rule.titles
    }:
        return False
    imdb, tmdb = movie.imdb_id, movie.tmdb_id
    if imdb and imdb != rule.imdb_id:
        return False
    if rule.tmdb_id is not None and tmdb is not None and tmdb != rule.tmdb_id:
        return False
    return imdb == rule.imdb_id or (rule.tmdb_id is not None and tmdb == rule.tmdb_id)


def identity_groups(movie):
    return frozenset(key for rule in IDENTITY_RULES if matches(rule, movie) for key in rule.groups)


def identity_group_predicate(key, movie_model):
    from sqlalchemy import and_, or_, func

    clauses = []
    for rule in RULES_BY_GROUP[key]:
        imdb, tmdb = movie_model.imdb_id, movie_model.tmdb_id
        known = imdb == rule.imdb_id
        compatible_imdb = or_(imdb.is_(None), imdb == "", imdb == rule.imdb_id)
        compatible_tmdb = True
        if rule.tmdb_id is not None:
            known = or_(known, tmdb == rule.tmdb_id)
            compatible_tmdb = or_(tmdb.is_(None), tmdb == rule.tmdb_id)
        clauses.append(
            and_(
                movie_model.year.in_(_years(rule)),
                func.lower(func.trim(movie_model.title)).in_(tuple(_title(t) for t in rule.titles)),
                known,
                compatible_imdb,
                compatible_tmdb,
            )
        )
    return or_(*clauses)


def uncertainty_reason(movie):
    # Only review exact known identity claims or exact title/year candidates,
    # not all movies that happen to share an actor or a word in their titles.
    candidates = [
        rule
        for rule in IDENTITY_RULES
        if (
            movie.imdb_id == rule.imdb_id
            or (rule.tmdb_id is not None and movie.tmdb_id == rule.tmdb_id)
            or (
                movie.year in _years(rule)
                and _title(movie.title) in {_title(t) for t in rule.titles}
            )
        )
    ]
    if candidates and not any(matches(rule, movie) for rule in candidates):
        return "Franchise identity needs checking"
    if movie.imdb_id == "tt0145487" and _title(movie.collection) == "spider-man (mcu) collection":
        return "2002 Spider-Man has an incorrect MCU collection"
    known_collections = {
        "james bond collection",
        "star trek: the original series collection",
        "star trek: the next generation collection",
        "star trek: alternate reality collection",
        "spider-man collection",
        "spider-man (mcu) collection",
        "the amazing spider-man collection",
        "spider-man: spider-verse collection",
        "x-men collection",
        "the jack ryan collection",
        "halloween collection",
        "harry potter collection",
        "fantastic beasts collection",
    }
    if _title(movie.collection) in known_collections:
        expected = expected_collection(movie)
        if not expected:
            return "Collection assigned, era not verified"
        if _title(expected) != _title(movie.collection):
            return "Stored collection conflicts with verified film identity"
    return None


def expected_collection(movie):
    """Collection recommended by an exact verified identity."""
    groups = identity_groups(movie)
    choices = {
        "bond": "James Bond Collection",
        "halloween": "Halloween Collection",
        "star-trek-original": "Star Trek: The Original Series Collection",
        "star-trek-tng": "Star Trek: The Next Generation Collection",
        "star-trek-kelvin": "Star Trek: Alternate Reality Collection",
        "spider-man-maguire": "Spider-Man Collection",
        "spider-man-garfield": "The Amazing Spider-Man Collection",
        "spider-man-holland": "Spider-Man (MCU) Collection",
        "spider-man-verse": "Spider-Man: Spider-Verse Collection",
        "x-men": "X-Men Collection",
        "jack-ryan": "The Jack Ryan Collection",
    }
    for key, label in choices.items():
        if key in groups:
            return label
    if "wizarding-world" in groups:
        return (
            "Fantastic Beasts Collection"
            if movie.imdb_id in {"tt3183660", "tt4123430", "tt4123432"}
            or movie.tmdb_id in {259316, 338952, 338953}
            else "Harry Potter Collection"
        )
    return None


def inferred_collection(movie):
    """Fill only missing provider collections for exact identities."""
    return None if (movie.collection or "").strip() else expected_collection(movie)
