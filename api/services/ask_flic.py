"""Local Discover matching. A reason must come from the same row as its pick."""

from __future__ import annotations

from dataclasses import dataclass
import re

from sqlalchemy.orm import Session, load_only, selectinload

from api.models.movie import Movie
from api.services.trusted_movies import trusted_movie_query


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
        tags = {x.name.lower() for x in (*m.genres, *m.moods)}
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
            frozenset(tags),
            ((m.plot or "")[:10000] + "\n" + words[:5000]).lower().replace("-", " "),
            astronaut_subject((m.plot or "")[:10000], keywords[:150]),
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
    "light": ("light", "cozy"),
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
    "spooky": "eerie",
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
    "romance": "romantic",
    "lighthearted": "light",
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
    take(TIME, "time")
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
    concepts = []
    for token in q.split():
        if token in FILL:
            continue
        key = ALIASES.get(token, token)
        if key not in {"astronaut", "con_or_heist"} and key not in TAGS and key not in TEXT:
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
            else n > bound
            if op == "over"
            else n >= bound
            if op == "at least"
            else n <= bound
        )
        return f"{n} min" if ok else None
    if key == "year":
        op, num = args
        n = f.year
        if not n or n < 1:
            return None
        bound = int(num)
        ok = (
            n < bound
            if op == "before"
            else n > bound
            if op == "after"
            else n >= bound
            if op == "since"
            else n == bound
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
    if key == "con_or_heist":
        return evidence(f, "heist") or evidence(f, "con")
    if key == "con":
        return "Con game" if PATTERNS[key].search(f.text) else None
    if key == "twisty" and re.search(
        r"\b(?:plot twists?|twisty|twists and turns|double cross)\b", f.text
    ):
        return "Twisty"
    if key == "astronaut":
        return f.astronaut_evidence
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
    plan = parse(q)
    if plan is None:
        if re.search(r"\b(like|without|except|avoid|not|no|similar)\b", q):
            return message(
                "unsupported",
                "I can’t verify that comparison or exclusion. Try a genre and a time limit.",
            )
    films = list(catalog(db))
    exact = [f for f in films if f.title.casefold() == text.strip().casefold()]
    if not exact and (plan is None or not any(plan)):
        return message(
            "unsupported", "I can’t verify that full request. Try a genre, rating or runtime."
        )
    filters, concepts = ([], []) if exact else plan
    return _matches(q, exact or films, filters, concepts)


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
