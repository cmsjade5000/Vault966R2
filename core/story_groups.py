"""Shareable franchise and era descriptions backed only by public film identities."""

from dataclasses import dataclass
from core.collection_identity_rules import identity_groups, identity_group_predicate


@dataclass(frozen=True)
class StoryGroup:
    key: str
    label: str
    kind: str


STORY_GROUPS = {
    "wizarding-world": StoryGroup("wizarding-world", "Wizarding World", "Universe"),
    "bond-brosnan": StoryGroup("bond-brosnan", "Bond: Pierce Brosnan", "Era"),
    "bond-craig": StoryGroup("bond-craig", "Bond: Daniel Craig", "Era"),
    "star-trek": StoryGroup("star-trek", "Star Trek Collection", "Franchise"),
    "spider-man": StoryGroup("spider-man", "Spider-Man Collection", "Franchise"),
    "spider-man-maguire": StoryGroup("spider-man-maguire", "Spider-Man: Tobey Maguire", "Era"),
    "spider-man-garfield": StoryGroup("spider-man-garfield", "Spider-Man: Andrew Garfield", "Era"),
    "spider-man-holland": StoryGroup("spider-man-holland", "Spider-Man: Tom Holland", "Era"),
    "spider-man-verse": StoryGroup("spider-man-verse", "Spider-Man: Spider-Verse", "Era"),
    "x-men-original": StoryGroup("x-men-original", "X-Men: Original Trilogy", "Era"),
    "x-men-first-class": StoryGroup("x-men-first-class", "X-Men: First Class Era", "Era"),
    "jack-ryan-baldwin": StoryGroup("jack-ryan-baldwin", "Jack Ryan: Alec Baldwin", "Era"),
    "jack-ryan-ford": StoryGroup("jack-ryan-ford", "Jack Ryan: Harrison Ford", "Era"),
    "bond": StoryGroup("bond", "James Bond Collection", "Franchise"),
    "bond-connery": StoryGroup("bond-connery", "Bond: Sean Connery", "Era"),
    "bond-lazenby": StoryGroup("bond-lazenby", "Bond: George Lazenby", "Era"),
    "bond-moore": StoryGroup("bond-moore", "Bond: Roger Moore", "Era"),
    "bond-dalton": StoryGroup("bond-dalton", "Bond: Timothy Dalton", "Era"),
    "star-trek-original": StoryGroup("star-trek-original", "Star Trek: Original Crew", "Era"),
    "star-trek-tng": StoryGroup("star-trek-tng", "Star Trek: Next Generation", "Era"),
    "star-trek-kelvin": StoryGroup("star-trek-kelvin", "Star Trek: Kelvin Timeline", "Era"),
    "halloween": StoryGroup("halloween", "Halloween Collection", "Franchise"),
    "halloween-timeline": StoryGroup("halloween-timeline", "Halloween: 2018 Timeline", "Era"),
    "x-men": StoryGroup("x-men", "X-Men Collection", "Franchise"),
    "jack-ryan": StoryGroup("jack-ryan", "The Jack Ryan Collection", "Franchise"),
    "jack-ryan-affleck": StoryGroup("jack-ryan-affleck", "Jack Ryan: Ben Affleck", "Era"),
    "jack-ryan-pine": StoryGroup("jack-ryan-pine", "Jack Ryan: Chris Pine", "Era"),
}


def story_groups_for_movie(movie):
    groups = identity_groups(movie)
    return tuple(
        sorted((g for g in STORY_GROUPS.values() if g.key in groups), key=lambda g: g.kind == "Era")
    )


def story_group_predicate(key, movie_model):
    return identity_group_predicate(key, movie_model)
