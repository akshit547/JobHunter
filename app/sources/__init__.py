"""Source registry: name -> Source instance factory."""
from .aggregators import Adzuna, Himalayas, Jobicy, Jooble, Remotive
from .ats import Ashby, Greenhouse, Lever, SmartRecruiters
from .base import Source, SourceSkipped


def all_sources() -> list[Source]:
    return [Greenhouse(), Lever(), Ashby(), SmartRecruiters(), Adzuna(), Jooble(), Remotive(), Jobicy(), Himalayas()]


def by_name(name: str) -> Source:
    for s in all_sources():
        if s.name == name:
            return s
    raise KeyError(name)
