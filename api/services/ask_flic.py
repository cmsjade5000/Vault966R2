"""Local Discover matching. A reason must come from the same row as its pick."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import re

from sqlalchemy.orm import Session, load_only, selectinload

from api.models.movie import Movie
from api.services.trusted_movies import trusted_movie_query
from core.audience_policy import LIGHT_MOOD, SPOOKY_MOOD, family_eligible, mood_eligible


@dataclass(frozen=True)
class Film:
    id: int
    title: str
    year: int | None
    runtime: int | None
    certificate: str | None
    gore: str | None
    owned: bool
    poster: str | None
    tags: frozenset[str]
    text: str
    astronaut_evidence: str | None
    alien_evidence: bool = False
    plot: str = ""
    keywords: tuple[str, ...] = ()
    genres: frozenset[str] = frozenset()
    moods: frozenset[str] = frozenset()

    @cached_property
    def themes(self) -> frozenset[str]:
        return theme_evidence(self.plot, self.keywords)


_ASTRONAUT = re.compile(r"\b(?:astronauts?|cosmonauts?|taikonauts?)\b", re.I)
_SPACE_CREW = re.compile(
    r"\b(?:crew(?: members?)?|pilots?|commanders?|engineers?) "
    r"(?:of|on|aboard|on board|assigned to|sent on) (?:a |an |the )?"
    r"(?:spacecraft|spaceship|space shuttle|space station|"
    r"(?:space|lunar|orbital|mars) mission|mission to (?:mars|the moon))\b",
    re.I,
)


def astronaut_subject(plot, keywords):
    # Keep phrases inside the synopsis. Unrelated tags cannot complete a sentence.
    for word in keywords:
        if isinstance(word, str) and _ASTRONAUT.fullmatch(word.strip()):
            return word.strip().lower().capitalize()
    for clause in re.split(r"[.!?;]", plot.replace("-", " ")):
        if re.search(
            r"\b(?:not|no|never|without|pretend|pretends|aspiring|dreams of)\b", clause, re.I
        ):
            continue
        occupation = _ASTRONAUT.search(clause)
        if occupation:
            return occupation.group().lower().capitalize()
        if _SPACE_CREW.search(clause):
            return "Space mission crew"
    return None


_ALIEN_KEYWORD = re.compile(
    r"(?:aliens?|extraterrestrials?|extraterrestrial (?:life|beings?|species)|"
    r"alien (?:invasions?|encounters?|creatures?|life(?: forms?)?|species|civilizations?))",
    re.I,
)
_ALIEN_PLOT = re.compile(
    r"\b(?:extraterrestrial (?:life(?: forms?)?|beings?|species|civilizations?|visitors?)|"
    r"alien (?:invasions?|encounters?|creatures?|life(?: forms?)?|species|civilizations?|visitors?|predators?)|"
    r"(?:hostile|friendly|benevolent|malevolent|invading) aliens?|"
    r"aliens? (?:from (?:outer space|another planet)|invad(?:e|es|ed|ing) (?:Earth|the planet))|"
    r"(?:encounters?|fights?|battle|battles|befriends?) (?:a |an |the )?(?:aliens?|extraterrestrials?)(?=[,.!?;]|$| (?:who|that|and|on|in|from)\b))\b",
    re.I,
)


def alien_subject(plot, keywords):
    for word in keywords:
        if isinstance(word, str) and _ALIEN_KEYWORD.fullmatch(word.strip().replace("-", " ")):
            return True
    for match in _ALIEN_PLOT.finditer(plot):
        before = re.split(r"[.!?;]", plot[max(0, match.start() - 64) : match.start()])[-1]
        if re.search(r"\b(?:no|not|without|never|denies?|pretends?)\b", before, re.I):
            continue
        return True
    return False


# Exact curated keywords or explicit synopsis phrases. A title alone is not evidence.
THEMES = {
    "haunted_house": (
        "Haunted house",
        r"haunted (?:houses?|mansions?|homes?|estates?|hotels?)|(?:house|mansion|home|estate|hotel) (?:is |was )?haunted",
    ),
    "ghost": (
        "Ghosts",
        r"ghosts?|ghost stories|ghost story|vengeful spirits?|restless spirits?|supernatural haunting",
    ),
    "supernatural": (
        "Supernatural theme",
        r"supernatural|supernatural (?:forces?|events?|horror|powers?|entities|phenomena)|paranormal(?: (?:activity|investigation|events?|phenomena))?|demonic possession",
    ),
    "zombie": ("Zombies", r"zombies?|zombie (?:apocalypse|outbreak|horror)"),
    "vampire": ("Vampires", r"vampires?|vampirism|vampire (?:clans?|hunters?)"),
    "slasher": (
        "Slasher",
        r"slashers?|slasher (?:films?|horror)|masked killer (?:stalks|targets|hunts)",
    ),
    "serial_killer": ("Serial killer", r"serial killers?|serial murders?"),
    "time_travel": (
        "Time travel",
        r"time travel(?:ling|ing)?|time machines?|time loops?|travel(?:s|ed|led|ing|ling)? (?:back |forward )?(?:in|through) time|travels? back to (?:the past|[12][0-9]{3})",
    ),
    "dystopian": (
        "Dystopian setting",
        r"dystopi(?:a|an)(?: (?:future|society|world|setting))?|totalitarian (?:future|society|regime)",
    ),
    "robot": ("Robots", r"robots?|androids?|cyborgs?|robotics"),
    "monster": (
        "Monsters",
        r"giant monsters?|sea monsters?|movie monsters?|monster movies?|kaiju|creature features?|(?:a|the) (?:terrifying|deadly|giant|prehistoric) (?:creature|monster)",
    ),
    "spoof": ("Spoof or parody", r"spoofs?|parod(?:y|ies)|film parody|movie spoof|genre spoof"),
}
_THEME_PATTERNS = {k: re.compile(r"\b(?:" + v + r")\b", re.I) for k, (_, v) in THEMES.items()}
_THEME_NEGATION = re.compile(
    r"\b(?:no|not|without|never|pretends?|alleged|rumored|supposedly)\b", re.I
)
_THEME_FIGURATIVE = {
    "ghost": re.compile(
        r"\bghosts? (?:of (?:his|her|their|the) past|towns?|writers?|protocol|ships?)\b|\bghost (?:story )?metaphor\b",
        re.I,
    ),
    "robot": re.compile(r"\bandroid (?:phones?|apps?|devices?|operating system)\b", re.I),
    "vampire": re.compile(r"\bvampire bats?\b", re.I),
    "zombie": re.compile(r"\bzombie (?:companies?|firms?|debt)\b", re.I),
}


def theme_evidence(plot, keywords):
    plot = plot.replace("-", " ")
    keys = [word.strip().replace("-", " ") for word in keywords if isinstance(word, str)]
    found = set()
    for key, pattern in _THEME_PATTERNS.items():
        if any(pattern.fullmatch(word) for word in keys):
            found.add(key)
            continue
        # Labels like "slasher" and "spoof" can describe the film itself in
        # keywords; in a plot they may merely describe a film the characters watch.
        text = _THEME_FIGURATIVE[key].sub(" ", plot) if key in _THEME_FIGURATIVE else plot
        if key in {"slasher", "spoof", "monster"}:
            # Use explicit plot evidence only for these three.
            plot_pattern = {
                "slasher": r"^masked killer ",
                "spoof": r"(?!)",
                "monster": r"^(?:a |the |giant |sea |kaiju)",
            }[key]
        else:
            plot_pattern = r"^"
        for match in pattern.finditer(text):
            if not re.match(plot_pattern, match.group(), re.I):
                continue
            before = re.split(r"[.!?;:]", text[max(0, match.start() - 60) : match.start()])[-1]
            if not _THEME_NEGATION.search(before):
                found.add(key)
                break
    if "haunted_house" in found:
        found.add("supernatural")
    return frozenset(found)


def catalog(db: Session, ids=None):
    query = trusted_movie_query(db)
    if ids is not None:
        query = query.filter(Movie.id.in_(ids))
    rows = (
        query.options(
            load_only(
                Movie.id,
                Movie.title,
                Movie.year,
                Movie.runtime,
                Movie.certificate,
                Movie.gore_level,
                Movie.owned_4k,
                Movie.poster_url,
                Movie.plot,
                Movie.keywords,
            ),
            selectinload(Movie.genres),
            selectinload(Movie.moods),
        )
        .order_by(Movie.id)
        .limit(5000)
    )
    for m in rows:
        keywords = m.keywords if isinstance(m.keywords, list) else []
        genres = frozenset(x.name.lower() for x in m.genres)
        moods = frozenset(x.name.lower() for x in m.moods)
        # A multiword fact must occur within a single source field or keyword.
        words = "\n".join(x for x in keywords[:150] if isinstance(x, str))
        yield Film(
            m.id,
            m.title,
            m.year,
            m.runtime,
            m.certificate,
            m.gore_level,
            m.owned_4k is True,
            m.poster_url,
            genres | moods,
            ((m.plot or "")[:10000] + "\n" + words[:5000]).lower().replace("-", " "),
            astronaut_subject((m.plot or "")[:10000], keywords[:150]),
            alien_subject((m.plot or "")[:10000], keywords[:150]),
            (m.plot or "")[:10000],
            tuple(x for x in keywords[:150] if isinstance(x, str)),
            genres=genres,
            moods=moods,
        )


def message(kind, line):
    return dict(
        kind=kind, items=[], reply=[line], intent="clarify" if kind == "unsupported" else "plain"
    )


# Distinct concept groups intersect. Alternatives within a group are evidence synonyms.
TAGS = {
    "funny": ("comedy", "funny"),
    "fast": ("high-energy",),
    "eerie": ("scary", "atmospheric", "horror"),
    "light": ("light",),
    "thoughtful": ("thoughtful",),
    "creepy": ("scary", "horror"),
    "twisty": ("mind-bending",),
    "romantic": ("romance", "romantic"),
    "scifi": ("science fiction", "sci-fi"),
    "family": ("family",),
}
for word in (
    "action adventure animation crime documentary drama fantasy history horror music mystery "
    "thriller war western epic intense cozy gritty bleak atmospheric"
).split():
    TAGS[word] = (word,)

TEXT = {
    "whodunit": r"whodunn?its?|murder myster(?:y|ies)",
    "mansion": r"(?:country )?manor(?: house)?|(?:country )?mansion|country (?:house|estate)",
    "contact": r"first contact|alien language",
    "psychological": r"psychological|paranoia|hallucinations?|mental illness|psychosis",
    "remote": r"remote|isolation|isolated|seclusion|wilderness",
    "winter": r"winter|snowstorm|snowbound|blizzard|snowy",
    "blizzard": r"blizzards?",
    "snowstorm": r"snow ?storms?",
    "whiteout": r"white ?outs?",
    "space": r"space|astronauts?|spacecraft|interstellar",
    "creature": r"creatures?|monsters?",
    "heist": r"heists?|robbery",
    "con": r"con (?:man|men|artist|artists|game)|confidence (?:man|trick|game)|swindler|scam",
    "slow": r"slow burn|slow paced",
}
PATTERNS = {k: re.compile(r"\b(?:" + v + r")\b") for k, v in TEXT.items()}
ALIASES = {
    "comedy": "funny",
    "comedies": "funny",
    "scary": "creepy",
    "hilarious": "funny",
    "comedic": "funny",
    "humorous": "funny",
    "mysteries": "mystery",
    "thrillers": "thriller",
    "heists": "heist",
    "blizzards": "blizzard",
    "snowstorms": "snowstorm",
    "whiteouts": "whiteout",
    "astronauts": "astronaut",
    "animated": "animation",
    "aliens": "alien",
    "extraterrestrial": "alien",
    "extraterrestrials": "alien",
    "romance": "romantic",
    "lighthearted": "light",
    **{k + "s": k for k in ("vampire", "ghost", "robot", "monster")},
    "zombies": "zombie",
    "paranormal": "supernatural",
    "dystopia": "dystopian",
    "parody": "spoof",
    "slashers": "slasher",
}
# Only absorb locative wording immediately attached to a known setting.
# Bare "at", "country", "estate" and other qualifiers must still be parsed.
_SETTING = re.compile(
    r"\b(?:(?:(?:that |which )?(?:takes? place|(?:is |are )?set) )?"
    r"(?:in|at|on|inside) (?:a |the )?)?(?:" + TEXT["mansion"] + r")\b"
)
_PHRASES = {
    "first contact": "contact",
    "slow burn": "slow",
    "slow paced": "slow",
    "sci fi": "scifi",
    "science fiction": "scifi",
    "fast paced": "fast",
    "high energy": "fast",
    "light hearted": "light",
    "who dun it": "whodunit",
    "who dunnit": "whodunit",
    "snow storm": "snowstorm",
    "white out": "whiteout",
    **{
        phrase: key
        for phrase, key in (
            ("haunted house", "haunted_house"),
            ("haunted houses", "haunted_house"),
            ("serial killer", "serial_killer"),
            ("serial killers", "serial_killer"),
            ("time travel", "time_travel"),
            ("time loop", "time_travel"),
            ("time loops", "time_travel"),
            ("monster movie", "monster"),
            ("monster movies", "monster"),
            ("creature feature", "monster"),
        )
    },
}
_PHRASE = re.compile(r"\b(?:" + "|".join(_PHRASES) + r")\b")
_NEGATED = re.compile(
    r"\b(?:not|no|never|without|isn't|isn’t|isnt)"
    r"(?: (?:a|an|the|in|at|on|inside|set|really|actually)){0,5} $"
)
FILL = set(
    "a an the something movie movies feature film films and with about in from set setting please tonight but only thats that is for me find show pick on".split()
)
NUMBER = {"one": 1, "two": 2, "three": 3, "an": 1, "a": 1}
TIME = re.compile(
    r"\b(under|less than|shorter than|at most|up to|no more than|max|over|at least) (one|two|three|an|a|\d{1,4}) (minutes?|mins?|hours?|hrs?)\b"
)
YEAR = re.compile(r"\b(before|after|from|since|in) (\d{4})\b")
_DECADE = re.compile(r"\b(?:(?:from|in) (?:the )?|the )?((?:19|20)?[0-9]0)s\b")
_SPOKEN_DECADES = {
    "fifties": 1950,
    "sixties": 1960,
    "seventies": 1970,
    "eighties": 1980,
    "nineties": 1990,
    "aughts": 2000,
}
_SPOKEN_DECADE = re.compile(r"\bthe (" + "|".join(_SPOKEN_DECADES) + r")\b")
GORE = re.compile(
    r"\b(?:verified )?(no gore|gore free|low gore|not too gory|minimal gore|high gore|moderate gore)\b"
)
CERT = re.compile(r"\b(?:rated |rating )?(pg ?13|pg|r|g|nc ?17|nr)\b")


def parse(q):
    filters = []

    def take(pattern, key):
        nonlocal q
        for match in re.finditer(pattern, q):
            filters.append((key, *match.groups()))
        q = re.sub(pattern, " ", q)

    q = re.sub(
        r"\b(\d{1,4}) (minutes?|mins?|hours?|hrs?) (?:or less|or shorter|max)\b",
        r"at most \1 \2",
        q,
    )
    q = re.sub(r"(?<=\d)(?=(?:mins?|minutes?|hrs?|hours?)\b)", " ", q)
    take(TIME, "time")
    q = _SPOKEN_DECADE.sub(lambda m: f"{_SPOKEN_DECADES[m[1]]}s", q)
    take(_DECADE, "decade")
    take(YEAR, "year")
    take(CERT, "cert")
    # An explicit verification condition overrides an otherwise soft preference.
    if "no unknowns" in q or "verified not too gory" in q:
        q = q.replace("not too gory", "low gore")
    take(GORE, "gore")
    if any(k == "gore" for k, *_ in filters):
        q = q.replace("no unknowns", " ")
    take(r"\b(?:we own in |owned in |in )?4k\b", "uhd")
    q = re.sub(r"\b(?:show me|find me|give me|in the mood for|i want|im looking for)\b", " ", q)
    # Only this explicit pair denotes a single choice. Other disjunctions stay unsupported.
    q = re.sub(r"\b(?:con or (?:a )?heist|heist or (?:a )?con)\b", "con_or_heist", q)
    q = _SETTING.sub("mansion", q)
    q = PATTERNS["whodunit"].sub("whodunit", q)
    q = _PHRASE.sub(lambda match: _PHRASES[match.group()], q)
    q = re.sub(r"\bfamily friendly\b", "family", q)
    concepts = []
    for token in q.split():
        if token in FILL:
            continue
        key = ALIASES.get(token, token)
        if (
            key not in {"astronaut", "alien", "con_or_heist", "spooky"}
            and key not in TAGS
            and key not in TEXT
            and key not in THEMES
        ):
            return None
        if key not in concepts:
            concepts.append(key)
    return filters, concepts


def constraint(f, rule):
    key, *args = rule
    if key == "time":
        op, num, unit = args
        bound = int(NUMBER.get(num, num)) * (60 if unit.startswith("h") else 1)
        n = f.runtime
        if not n or n <= 0:
            return None
        ok = (
            n < bound
            if op in {"under", "less than", "shorter than"}
            else n > bound if op == "over" else n >= bound if op == "at least" else n <= bound
        )
        return f"{n} min" if ok else None
    if key == "decade":
        digits = args[0]
        start = int(digits) + (
            1900 if len(digits) == 2 and int(digits) >= 30 else 2000 if len(digits) == 2 else 0
        )
        return str(f.year) if f.year and start <= f.year < start + 10 else None
    if key == "year":
        op, num = args
        n = f.year
        if not n or n < 1:
            return None
        bound = int(num)
        ok = (
            n < bound
            if op == "before"
            else n > bound if op == "after" else n >= bound if op == "since" else n == bound
        )
        return str(n) if ok else None
    if key == "cert":
        cert = args[0].upper().replace(" ", "")
        cert = {"PG13": "PG-13", "NC17": "NC-17"}.get(cert, cert)
        return "Rated " + cert if f.certificate and f.certificate.strip().upper() == cert else None
    if key == "uhd":
        return "Owned in 4K" if f.owned else None
    phrase = args[0]
    if phrase == "not too gory" and f.gore in (None, "unknown", ""):
        return "Gore unknown"
    allowed = {
        "no gore": {"none"},
        "gore free": {"none"},
        "high gore": {"high"},
        "moderate gore": {"moderate"},
    }.get(phrase, {"none", "low"})
    return (
        ("No gore" if f.gore == "none" else f.gore.title() + " gore") if f.gore in allowed else None
    )


def evidence(f, key):
    if key in THEMES:
        return THEMES[key][0] if key in f.themes else None
    if key == "con_or_heist":
        return evidence(f, "heist") or evidence(f, "con")
    if key == "con":
        return "Con game" if PATTERNS[key].search(f.text) else None
    if key == "twisty" and re.search(
        r"\b(?:plot twists?|twisty|twists and turns|double cross)\b", f.text
    ):
        return "Twisty"
    if key == "alien":
        return "Extraterrestrial theme" if f.alien_evidence else None
    if key == "astronaut":
        return f.astronaut_evidence
    if key == "family":
        return "Family genre and G/PG rating" if family_eligible(f.certificate, f.genres) else None
    if key == "light":
        return "Light mood" if mood_eligible(LIGHT_MOOD, f.moods) else None
    if key == "spooky":
        return "Scary mood" if mood_eligible(SPOOKY_MOOD, f.moods) else None
    if key in TAGS:
        return next((tag.capitalize() for tag in TAGS[key] if tag in f.tags), None)
    if key == "contact" and "first contact" in f.text:
        return "First contact"
    for match in PATTERNS[key].finditer(f.text):
        if key in {"whodunit", "mansion"} and _NEGATED.search(
            f.text, max(0, match.start() - 64), match.start()
        ):
            continue
        return match.group().capitalize()
    if key == "slow" and {"atmospheric", "horror"} <= f.tags and "high-energy" not in f.tags:
        return "Atmospheric, pace unverified"
    return None


def historical_alternative(db, anchor):
    """Find a shared expedition theme with positive historical evidence."""
    films = list(catalog(db))
    refs = [f for f in films if re.sub(r"[:.,!?()-]", " ", f.title.lower()).strip() == anchor]
    if len(refs) != 1 or "adventure" not in refs[0].tags:
        return message(
            "unsupported", "I can’t verify a comparable adventure without creature horror."
        )
    ref = refs[0]
    topics = (
        "climbing",
        "hiking",
        "expedition",
        "shipwreck",
        "mountaineering",
        "diving",
        "sailing",
    )
    items = []
    for f in films:
        if (
            f.id == ref.id
            or not {"history", "adventure"}.issubset(f.tags)
            or f.tags.intersection({"horror", "fantasy", "science fiction", "animation"})
            or "based on true story" not in f.text
            or re.search(r"\b(creatures?|monsters?|aliens?|mutants?|supernatural|horror)\b", f.text)
        ):
            continue
        shared = [
            topic
            for topic in topics
            if re.search(r"\b" + topic + r"\b", ref.text)
            and re.search(r"\b" + topic + r"\b", f.text)
        ]
        if shared:
            items.append(
                card(f, shared[0].capitalize() + " · Historical adventure · Based on a true story")
            )
    if not items:
        return message("empty", "I couldn’t verify a historical alternative with a shared theme.")
    return dict(
        kind="results",
        items=items[:3],
        intent="plain",
        reply=["I kept the adventure and switched to true stories outside the horror genre."],
    )


def card(f, reason):
    return dict(
        id=f.id,
        title=f.title,
        year=f.year,
        reason=reason,
        poster=f"/ui/posters/{f.id}/w342" if f.poster else None,
    )


def _normalize(text):
    return " ".join(
        re.sub(r"[.,!?;:()\"‐‑–—-]", " ", text.lower().replace("’", "").replace("'", "")).split()
    )


# A preference has a small, closed vocabulary. No wildcard ever consumes any
# part of a request. Parse each side independently so a broken condition cannot
# become a different valid one by joining fragments across the preference.
_ENDING = re.compile(
    r"\b(?:preferably |ideally )?"
    r"(?:(?:with |without |with no |no |avoid |avoiding )(?:a |an )?"
    r"|(?:preferably |ideally )(?:a |an )?)"
    r"(?:grim|sad|downer|bleak|dark|tragic|depressing|downbeat|unhappy|happy|cheerful|hopeful|upbeat|uplifting|positive|feel good|bittersweet)"
    r" endings?\b"
)


def _ending_plan(q):
    if len(re.findall(r"\bendings?\b", q)) != 1 or "only" in q.split():
        return None
    clause = _ENDING.search(q)
    if not clause:
        return None
    before = q[: clause.start()].strip()
    after = q[clause.end() :].strip()
    if not before or before.endswith((" or", " not", " without")):
        return None
    main = parse(before)
    if not main or not any(main):
        return None
    filters, concepts = main
    if after and after not in ("please", "tonight"):
        # Never interpret e.g. "without a sad ending and horror" as a request
        # for horror. Only fully parsed limits may follow the preference.
        if re.match(
            r"(?:and |or )?(?:a |an )?(?:4k|pg|r|g|nr|nc|high gore|moderate gore)\b", after
        ):
            return None
        tail = parse(after)
        if not tail or not tail[0] or tail[1]:
            return None
        filters.extend(tail[0])
    return filters, concepts


def search(db: Session, text: str, *, without_ending: bool = False):
    q = _normalize(text)
    if not any(c.isalnum() for c in q):
        return message("blank", "What are you in the mood for?")
    if re.search(r"\d[.,]\d|[<>≤≥]", text):
        return message("unsupported", "Try a whole number of minutes or hours.")
    if without_ending or re.search(r"\bendings?\b", q):
        plan = _ending_plan(q)
        if not plan:
            return message(
                "unsupported", "I can’t verify endings or safely separate that preference."
            )
        if not without_ending:
            return {
                **message(
                    "unsupported", "I can’t verify endings. I can keep the rest of your request."
                ),
                "offer": "without-ending",
            }
        result = _matches(q, catalog(db), *plan)
        result["broadened"] = "without-ending"
        result["reply"] = ["I searched without the ending preference.", result["reply"][0]]
        result["intent"] = "plain"
        return result
    comparison = re.fullmatch(
        r"(?:something |a movie )?like (.{1,100}?) (?:but )?(?:no|without) creature horror(?: tonight)?",
        q,
    )
    if comparison:
        return historical_alternative(db, comparison[1])
    films = None
    simple_comparison = re.fullmatch(
        r"(?:movies? |films? |something )?(?:like|similar to) (.{1,160})", q
    )
    if simple_comparison:
        films = list(catalog(db))
        refs = [f for f in films if _normalize(f.title) == simple_comparison[1]]
        if len(refs) == 1:
            return similar_movies(refs[0], films)
    plan = parse(q)
    if plan is None:
        if re.search(r"\b(?:no|without|avoid) (?:any )?jump scares?\b", q):
            return message(
                "unsupported",
                "Vault doesn’t track jump scares, so I can’t promise a film has none.",
            )
        if re.search(r"\b(like|without|except|avoid|not|no|similar)\b", q):
            return message(
                "unsupported",
                "I can’t verify that comparison or exclusion. Try a genre and a time limit.",
            )
    if films is None:
        films = list(catalog(db))
    exact = [f for f in films if f.title.casefold() == text.strip().casefold()]
    if not exact and (plan is None or not any(plan)):
        return message(
            "unsupported", "I can’t verify that full request. Try a genre, rating or runtime."
        )
    filters, concepts = ([], []) if exact else plan
    return _matches(q, exact or films, filters, concepts)


def similar_movies(anchor, films):
    # Broad genre alone isn’t enough to justify a comparison.
    topics = (*THEMES, "alien", "contact", "heist", "astronaut", "whodunit")
    genres = set(TAGS) - {
        "funny",
        "fast",
        "eerie",
        "light",
        "thoughtful",
        "creepy",
        "twisty",
        "romantic",
        "scifi",
        "cozy",
        "gritty",
        "bleak",
        "atmospheric",
        "epic",
        "intense",
    }
    genres.update({"science fiction", "romance"})
    reference_topics = {key for key in topics if evidence(anchor, key)}
    candidates = []
    for film in films:
        if film.id == anchor.id or _normalize(film.title) == _normalize(anchor.title):
            continue
        shared_genres = sorted(anchor.tags & film.tags & genres - {"drama"})
        if not shared_genres:
            continue
        facts = [
            fact for key in topics if key in reference_topics and (fact := evidence(film, key))
        ]
        if facts:
            score = len(facts) * 2 + len(shared_genres)
            candidates.append(
                (
                    -score,
                    film.title.casefold(),
                    film.id,
                    card(film, "Shared: " + " · ".join([*facts, shared_genres[0].title()])),
                )
            )
    if not candidates:
        return message(
            "empty", "I found the title, but couldn’t verify a shared theme for a good comparison."
        )
    return dict(
        kind="results",
        items=[row[-1] for row in sorted(candidates)[:3]],
        reply=["These share a genre and a recorded theme with your reference film."],
        intent="match",
    )


def _matches(q, films, filters, concepts):
    candidates = []
    for film in films:
        facts = [constraint(film, r) for r in filters] + [evidence(film, c) for c in concepts]
        if None in facts:
            continue
        if not facts:
            facts = ["Exact title"]
        if film.runtime and film.runtime > 0 and not any(r[0] == "time" for r in filters):
            facts.append(f"{film.runtime} min")
        penalty = sum(1 for fact in facts if "unverified" in fact or "unknown" in fact)
        candidates.append((penalty, film, " · ".join(dict.fromkeys(facts))))
    candidates.sort(key=lambda row: (row[0], row[1].title.casefold(), row[1].id))
    if not candidates:
        if "astronaut" in concepts:
            return message("empty", "I couldn’t verify an astronaut movie within those limits.")
        if any(r[0] == "gore" for r in filters):
            return message(
                "empty",
                "I couldn’t confirm a film with that gore limit. Missing ratings don’t count.",
            )
        if re.search(r"\bunder (one|1) (minute|min)\b", q):
            return message("empty", "No feature in the Vault runs under one minute.")
        return message("empty", "I found no verified match for all those limits. Try relaxing one.")
    top = candidates[:3]
    items = [card(f, reason) for _, f, reason in top]
    if any(p for p, _, _ in top):
        reply = ["These are close. I’ve marked what I couldn’t verify."]
        intent = "plain"
    elif not filters and {"funny", "whodunit", "mansion"}.issubset(concepts):
        reply = ["Murder, with excellent real estate.", "The butler has requested a lawyer."]
        intent = "playful"
    else:
        intent = "plain" if filters else "match"
        reply = [
            {1: "I found one match.", 2: "I found two matches.", 3: "Here are three matches."}[
                len(top)
            ]
        ]
    if intent == "match" and concepts:
        if len(items) == 1:
            reply = [f"My pick is {items[0]['title']}."]
        else:
            reply = [f"I’d start with {items[0]['title']}."]

    return dict(kind="results", items=items, reply=reply, intent=intent)
