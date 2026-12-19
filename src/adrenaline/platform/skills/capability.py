"""The professional creative library in `skills/`, loaded progressively.

Only each skill's name and description go into every reasoning context. A
task loads a skill's `SKILL.md`, and then individual reference files, on
demand. The library's content hash is recorded with each run, so results can
be traced to the exact expertise used.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from adrenaline.kernel.factory import Kernel

_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)
_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class SkillLibraryError(ValueError):
    """The library on disk is malformed."""


class UnknownSkillError(LookupError):
    pass


class UnknownReferenceError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class Skill:
    name: str
    description: str
    directory: Path
    references: tuple[str, ...]  # paths relative to the skill directory


class SkillLibrary:
    def __init__(self, skills: dict[str, Skill], version: str) -> None:
        self._skills = skills
        self.version = version

    @classmethod
    def load(cls, root: Path) -> SkillLibrary:
        root = root.resolve()
        skills: dict[str, Skill] = {}
        for skill_file in sorted(root.glob("*/SKILL.md")):
            skill = _read_skill(skill_file)
            skills[skill.name] = skill
        if not skills:
            raise SkillLibraryError(f"no skills found under {root}")
        return cls(skills, _content_hash(root))

    def catalog(self) -> list[tuple[str, str]]:
        """(name, description) of every skill, for the always-present context."""
        return [(s.name, s.description) for s in self._skills.values()]

    def skill(self, name: str) -> Skill:
        try:
            return self._skills[name]
        except KeyError:
            raise UnknownSkillError(name) from None

    def instructions(self, name: str) -> str:
        """The body of `SKILL.md`, without frontmatter."""
        text = (self.skill(name).directory / "SKILL.md").read_text(encoding="utf-8")
        match = _FRONTMATTER.match(text)
        if match is None:
            raise SkillLibraryError(f"{name}: SKILL.md changed on disk and lost its frontmatter")
        return match.group(2).strip()

    def reference(self, name: str, path: str) -> str:
        """One listed reference file. Paths outside the listing are refused."""
        skill = self.skill(name)
        if path not in skill.references:
            raise UnknownReferenceError(f"{name} has no reference {path!r}")
        return (skill.directory / path).read_text(encoding="utf-8")


def _read_skill(skill_file: Path) -> Skill:
    directory = skill_file.parent
    match = _FRONTMATTER.match(skill_file.read_text(encoding="utf-8"))
    if match is None:
        raise SkillLibraryError(f"{skill_file}: missing frontmatter")
    meta = yaml.safe_load(match.group(1))
    if not isinstance(meta, dict):
        raise SkillLibraryError(f"{skill_file}: frontmatter is not a mapping")
    name, description = meta.get("name"), meta.get("description")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(name, str) or not _NAME.fullmatch(name) or name != directory.name:
        raise SkillLibraryError(f"{skill_file}: name must match its directory")
    if not isinstance(description, str) or not description.strip():
        raise SkillLibraryError(f"{skill_file}: description is required")
    references = tuple(
        sorted(
            p.relative_to(directory).as_posix()
            for p in (directory / "references").rglob("*")
            if p.is_file() and not p.is_symlink()
        )
    )
    return Skill(
        name=name, description=description.strip(), directory=directory, references=references
    )


def _content_hash(root: Path) -> str:
    digest = hashlib.sha256()
    files = sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink())
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def build(kernel: Kernel) -> SkillLibrary:
    return SkillLibrary.load(kernel.settings.skills_root)
