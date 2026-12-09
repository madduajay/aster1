"""Load packaged, trusted Aster skills, never instructions from external content."""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=8)
def load_skill(name):
    if name not in {'website-research','travel-discovery','itinerary-recovery','session-recall','bounded-recovery'}:
        raise ValueError('Unknown Aster skill')
    return (Path(__file__).parent/'skills'/name/'SKILL.md').read_text().split('---',2)[2].strip()
