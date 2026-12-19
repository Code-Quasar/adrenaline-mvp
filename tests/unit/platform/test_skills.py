import shutil
from pathlib import Path

import pytest

from adrenaline.platform.skills.capability import (
    SkillLibrary,
    SkillLibraryError,
    UnknownReferenceError,
    UnknownSkillError,
)

EXPECTED = {
    "art-direction",
    "copywriting",
    "creative-brief",
    "creative-strategy",
    "editing-and-storytelling",
    "product-understanding",
    "reference-analysis",
    "tunisian-darija",
    "tunisian-market",
}


@pytest.fixture
def library(repo_root: Path) -> SkillLibrary:
    return SkillLibrary.load(repo_root / "skills")


def test_catalog_lists_every_skill_with_a_description(library: SkillLibrary) -> None:
    catalog = dict(library.catalog())
    assert set(catalog) == EXPECTED
    assert all(len(description) > 40 for description in catalog.values())


def test_instructions_exclude_frontmatter(library: SkillLibrary) -> None:
    body = library.instructions("copywriting")
    assert body.startswith("# Copywriting")
    assert "description:" not in body.splitlines()[0]


def test_references_are_listed_and_readable(library: SkillLibrary) -> None:
    references = library.skill("copywriting").references
    assert references
    assert library.reference("copywriting", references[0])


@pytest.mark.parametrize("path", ["../tunisian-darija/SKILL.md", "SKILL.md", "/etc/passwd"])
def test_only_listed_references_can_be_read(library: SkillLibrary, path: str) -> None:
    with pytest.raises(UnknownReferenceError):
        library.reference("copywriting", path)


def test_unknown_skill(library: SkillLibrary) -> None:
    with pytest.raises(UnknownSkillError):
        library.instructions("astrology")


def test_version_tracks_content(repo_root: Path, tmp_path: Path) -> None:
    copy = tmp_path / "skills"
    shutil.copytree(repo_root / "skills", copy)
    before = SkillLibrary.load(copy).version
    assert SkillLibrary.load(copy).version == before
    with (copy / "copywriting" / "SKILL.md").open("a", encoding="utf-8") as handle:
        handle.write("\nOne more line.\n")
    assert SkillLibrary.load(copy).version != before


def test_name_must_match_directory(tmp_path: Path) -> None:
    skill = tmp_path / "skills" / "real-name"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: other-name\ndescription: x\n---\nBody\n")
    with pytest.raises(SkillLibraryError, match="name"):
        SkillLibrary.load(tmp_path / "skills")
