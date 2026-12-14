"""Validate evaluation input before invoking retrieval, models or Git."""
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class EvalCase(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')

    id: str
    question: str
    expected_sections: list[str]
    answer_rubric: str
    expected_keywords: list[str] = Field(default_factory=list)
    repository_fixture: Literal['stash', 'untracked', 'reset', 'revert', 'merge', 'conflict'] | None = None


CASE_LIST = TypeAdapter(list[EvalCase])


def load_cases(path: Path) -> list[dict]:
    cases = CASE_LIST.validate_json(path.read_text())
    # Keep the existing dictionary interface, including absent optional keys.
    return [case.model_dump(exclude_unset=True) for case in cases]
