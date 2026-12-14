"""Strict input contracts; command permissions remain in the Git tools."""
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ToolArguments(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')


class SearchBookArguments(ToolArguments):
    query: str


class ReadSectionArguments(ToolArguments):
    section_id: str


class RepoStateArguments(ToolArguments):
    pass


class RunGitArguments(ToolArguments):
    command: str


class SimulateGitArguments(ToolArguments):
    commands: list[str] = Field(min_length=1, max_length=5)


ARGUMENT_MODELS = {
    'search_book': SearchBookArguments,
    'read_section': ReadSectionArguments,
    'repo_state': RepoStateArguments,
    'run_git': RunGitArguments,
    'simulate_git': SimulateGitArguments,
}


def argument_error(name: str, arguments: dict) -> dict | None:
    """Validate without coercing or modifying the arguments passed to a tool."""
    model = ARGUMENT_MODELS.get(name)
    if model is None:
        return None
    try:
        model.model_validate(arguments)
    except ValidationError as error:
        issues = error.errors(include_input=False, include_url=False)
        # Preserve established error messages for invalid command payloads.
        if name == 'run_git' and any(issue['loc'] == ('command',) for issue in issues):
            return {'error': 'Command must be a string', 'executed': False}
        if name == 'simulate_git' and any(issue['loc'][:1] == ('commands',) for issue in issues):
            return {'error': 'Provide between 1 and 5 Git commands'}
        details = '; '.join(f"{'.'.join(map(str, issue['loc']))}: {issue['msg']}" for issue in issues)
        return {'error': f'Invalid arguments for {name}: {details}', 'executed': False}
    return None
