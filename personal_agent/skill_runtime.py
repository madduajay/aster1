"""Load packaged, trusted Aster skills, never instructions from external content."""
from functools import lru_cache
from pathlib import Path


def native_skills():
    """Packaged skills through DeepAgents' progressive-disclosure backend.

    Only the packaged skill directory is mounted from disk. Scratch files and
    offloaded tool results stay in the conversation's StateBackend.
    """
    from deepagents import FilesystemPermission
    from deepagents.backends import CompositeBackend,FilesystemBackend,StateBackend
    root=Path(__file__).parent/'skills'
    return {
        'skills':['/skills/'],
        'backend':CompositeBackend(default=StateBackend(),
            routes={'/skills/':FilesystemBackend(root_dir=root,virtual_mode=True)}),
        'permissions':[FilesystemPermission(operations=['write'],paths=['/skills/**'],mode='deny')],
    }


@lru_cache(maxsize=8)
def load_skill(name):
    if name not in {'website-research','travel-discovery','itinerary-recovery','session-recall','bounded-recovery'}:
        raise ValueError('Unknown Aster skill')
    return (Path(__file__).parent/'skills'/name/'SKILL.md').read_text().split('---',2)[2].strip()
