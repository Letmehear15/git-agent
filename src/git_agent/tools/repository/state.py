"""State collection depends on an injected command runner, not a transport."""
from collections.abc import Callable


STATE_COMMANDS = (
    ('branch', '--show-current'),
    ('rev-parse', 'HEAD'),
    ('status', '--porcelain'),
    ('log', '-5', '--format=%h|%s'),
)


def collect_state(run: Callable[[list[str]], dict]) -> dict:
    results = []
    for command in STATE_COMMANDS:
        result = run(list(command))
        if result['exit_code'] != 0:
            return {'error': result['stderr'].strip() or 'Unable to read repository state'}
        results.append(result['stdout'].strip())
    branch, head, status, commits = results
    return {
        'current_branch': branch or None,
        'head': head,
        'has_changes': bool(status),
        'status': status.splitlines(),
        'last_commits': [parse_commit(line) for line in commits.splitlines()],
    }


def parse_commit(line: str) -> dict:
    commit_hash, _, message = line.partition('|')
    return {'hash': commit_hash, 'message': message}
