import re

# Preserve the existing import path for simulation callers.
from ..sandbox.docker import run_in_docker

def validate_command(args: list[str]) -> bool:
    if not args or args[0] != "git":
        return False

    allowed = [
        ["status"],
        ["status", "--short"],
        ["branch"],
        ["log", "-1"],
        ["diff"],
        ["reset", "--hard", "HEAD"],
        ["reset", "--hard", "HEAD~1"],
        ["reset", "--soft", "HEAD~1"],
        ["reset", "--mixed", "HEAD~1"],
        ["clean", "-n"],
        ["clean", "-nd"],
        ["clean", "-fd"],
        ["revert", "--no-edit", "HEAD"],
        ["revert", "--abort"],
        ["stash", "push"],
        ["stash", "push", "-u"],
        ["stash", "push", "--include-untracked"],
        ["stash", "apply"],
        ["stash", "pop"],
        ["stash", "list"],
        ["merge", "--abort"],
    ]

    if args[1:] in allowed:
        return True
    # Only a local branch name, never options, paths, refspecs or shell syntax.
    return (len(args) == 4 and args[1:3] == ["merge", "--no-edit"]
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_/-]*", args[3]) is not None
            and '//' not in args[3] and not args[3].endswith('/'))
