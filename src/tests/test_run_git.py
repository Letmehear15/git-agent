from git_agent.tools.run_git.run_git import run_git


print("TEST 1: Without authorization")
print(run_git("git status"))


print("\nTEST 2: Read-only command")
print(run_git("git status", allow_execution=True))


print("\nTEST 3: Destructive command")
print(
    run_git(
        "git reset --hard HEAD~1",
        allow_execution=True,
    )
)
