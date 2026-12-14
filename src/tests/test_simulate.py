from git_agent.tools.simulate_git.simulate_git import simulate_git

result = simulate_git([
    "git status",
    "git reset --hard HEAD~1",
    "git log -1",
])

print(result)
