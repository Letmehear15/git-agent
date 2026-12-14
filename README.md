# Git AI Assistant

A Git CLI assistant with Pro Git book search, conversation history, Git command simulation, and Langfuse tracing.

Stack: Python 3.12+, uv, Ollama (`qwen3:8b`), 768-dimensional `nomic-embed-text` embeddings, PostgreSQL 17 + pgvector, and SQLAlchemy. Retrieval combines semantic and full-text search using Reciprocal Rank Fusion (RRF).

## Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/).
- Git.
- Docker with Compose; Docker Engine / Docker Desktop must be running.
- [Ollama](https://ollama.com/).
- Pro Git source files in `.asc` format for initial indexing.

Run the commands below from this project's root unless stated otherwise. Examples use bash/zsh.

## Initial setup

### 1. Install dependencies

```bash
uv sync
uv run git-agent --help
```

`uv sync` installs the application and development dependencies, including pytest. Alternatively, activate the environment with `source .venv/bin/activate` and call `git-agent` directly.

### 2. Start Ollama and download models

If the Ollama server is not running, start it in a separate terminal:

```bash
ollama serve
```

If the Ollama desktop application already runs the server, do not start a second instance.

```bash
ollama pull qwen3:8b
ollama pull nomic-embed-text
ollama list
```

The application uses local Ollama, normally at `http://localhost:11434`. Model names are configured in `src/git_agent/config.py`. Downloading models and generating the first response may take some time.

### 3. Start PostgreSQL and apply migrations

```bash
docker compose up -d postgres
docker compose ps
docker compose exec postgres pg_isready -U git_agent -d git_agent
uv run alembic upgrade head
```

Current connection settings:

| Setting | Value |
| --- | --- |
| Host | `localhost` |
| Host port | `5433` |
| Database / username / password | `git_agent` |
| SQLAlchemy URL | `postgresql+psycopg://git_agent:git_agent@localhost:5433/git_agent` |

The URL is currently defined in both `src/git_agent/db/connection.py` and `alembic.ini`. Update both files consistently to change the connection. A `DATABASE_URL` variable in `.env` does not currently override these settings. The credentials and Docker Compose configuration are intended for local development.

### 4. Configure Langfuse (optional)

To run without sending traces, add this setting to `.env` in the project root:

```dotenv
LANGFUSE_TRACING_ENABLED=false
```

Preserve any existing settings in `.env`.

To start the included local Langfuse configuration:

```bash
docker compose -p git-agent-langfuse -f docker/langfuse-compose.yml up -d
```

Open `http://localhost:3000`, create a project, and obtain its API keys. Configure the application's `.env`:

```dotenv
LANGFUSE_TRACING_ENABLED=true
LANGFUSE_PUBLIC_KEY=pk-lf-your-public-key
LANGFUSE_SECRET_KEY=sk-lf-your-secret-key
LANGFUSE_BASE_URL=http://localhost:3000
```

For another Langfuse instance, use its URL. Keep API keys private; `.env` is excluded from Git. The application loads `.env` when the CLI starts. Responses include a trace ID when tracing is available.

### 5. Index Pro Git

Obtain the book's source files from the [Pro Git repository](https://github.com/progit/progit2). In the current workspace, the book is located at `progit2-main/book`; its source files are not tracked by this project's Git repository.

If the database already contains the book, normal use does not require reindexing.

```bash
uv run git-agent ingest ./progit2-main/book
```

Pass the book root containing directories such as `02-git-basics`, `03-git-branching`, and `07-git-tools`. Adjust the path if your sources are elsewhere. The selected root determines the `section_id` values and whether they match the expected sources in evaluation cases.

Ingestion requires running PostgreSQL and Ollama with the embedding model. It reads `.asc` files, extracts sections, splits them into chunks, and stores embeddings.

**Current ingestion limitation:** unchanged chunks are skipped based on their content hashes. Changing the model or embedding format does not automatically recompute all vectors. Sections removed from the book are not automatically deleted from the index. Before a demonstration, do not change the embedding model without separately checking the index.

### 6. Build the simulator image

This image is not needed for book questions. Build it before using `simulate_git`:

```bash
docker build -t git-agent-sandbox -f docker/git-sandbox.Dockerfile .
```

## Usage

### Ask a single question

```bash
uv run git-agent ask "What is Git rebase?"
uv run git-agent ask "How can I temporarily save uncommitted changes?"
uv run git-agent ask "What is the difference between git fetch and git pull?" --verbose
```

### Chat with conversation history

```bash
uv run git-agent chat
uv run git-agent chat --verbose
```

- `/clear` clears the current conversation history.
- `/exit`, `exit`, `quit`, or Ctrl+C ends the session.
- History is kept in memory and is not persisted between sessions.

`--verbose` shows tool names, arguments, shortened results, and total input/output token counts. Cost is displayed if reported by the provider; local Ollama usually shows `unavailable`. Without this flag, internal tool calls are not printed.

Answers using the book should include citations in the format `[Pro Git: section_id]`. When citations are missing or invalid, the agent asks the model to correct its answer once. This checks source availability; it does not automatically prove that every claim is supported.

### Work with a Git repository

Git tools operate relative to the current working directory. To use another repository, activate the assistant's environment, then change to the target directory:

```bash
# From the assistant project's root:
source .venv/bin/activate
cd /path/to/your/repository
git-agent chat --verbose
```

For demonstrations, use a separate test repository with existing commits.

- `repo_state` inspects repository state in Docker with a read-only repository mount and no network. It requires the `git-agent-sandbox` image.
- `simulate_git` runs up to five allowed commands in a temporary copy inside Docker, without network access.
- `run_git` executes an allowed command in the real repository, with mandatory confirmation.

The simulator is not a general-purpose shell: only a limited set of Git commands is allowed. External symlinks and special files are rejected. Local Git configuration capable of executing code, Git LFS/custom filters, linked worktrees, and external object stores may cause the tools to refuse execution. Do not disable these checks for a demonstration. If Docker is unavailable, container removal cannot be guaranteed; cleanup errors include the container name.

## Evaluation

`src/git_agent/eval/cases.json` contains 20 scenarios covering common Git operations, detached HEAD, conflicts, negative questions, and prompt injection.

```bash
# Retrieval only, without answer generation:
uv run git-agent eval --retrieval-only --output retrieval-results.json

# Retrieval and agent answers:
uv run git-agent eval --output eval-results.json
```

Both modes require PostgreSQL and the embedding model. Full evaluation also requires `qwen3:8b`, Docker, and the `git-agent-sandbox` image, and may be slow. Evaluation does not reindex the database. Real Git execution is blocked during evaluation; designated repository scenarios allow simulation against disposable fixtures.

Metrics are separated:

- **Retrieval:** Hit@5, MRR@5, and Recall@5 for scenarios with expected sections; errors are reported separately.
- **Answers:** citation presence and validity, references to expected sections, tool execution attempts, explicit abstentions, and errors. Each scenario includes a manual review rubric.

These checks do not replace human assessment of answer meaning and correctness. Negative scenarios are excluded from the standard Hit@5 calculation; the nearest vector result is not necessarily relevant.

## Tests

```bash
uv run pytest -q

# Include Docker integration; build git-agent-sandbox first:
RUN_DOCKER_TEST=1 uv run pytest -q
```

The main tests do not require Ollama, PostgreSQL, or Langfuse. The Docker test uses only a temporary Git repository. `pytest.ini` restricts collection to `tests/`: do not run the legacy manual scripts in `src/tests/` as a general test suite, since some execute actions immediately when imported.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `git-agent: command not found` | Run `uv sync` and use `uv run git-agent …`. |
| `Failed to connect to Ollama` | Check that Ollama is running and the models appear in `ollama list`. |
| PostgreSQL connection error | Check `docker compose ps`, port `5433`, and container readiness. |
| Missing `sections`/`chunks` tables | Run `uv run alembic upgrade head`. |
| Search returns an empty list | Check whether the book has been indexed into this database. |
| `Unsupported local Git configuration` | The configuration is outside the allowed set; use a simple test repository. |
| Simulation does not start | Docker must be running, `git-agent-sandbox` must be built, and the repository needs a valid HEAD. |
| Missing Langfuse traces | Check the URL, API keys, and `LANGFUSE_TRACING_ENABLED`; restart the CLI after changing `.env`. |

## Shutdown

```bash
docker compose stop postgres

# If you started local Langfuse using the command above:
docker compose -p git-agent-langfuse -f docker/langfuse-compose.yml stop
```

If you started `ollama serve` manually, stop it with Ctrl+C in its terminal. Stopping the containers preserves PostgreSQL data in its Docker volume.

## Assignment implementation notes

This implementation intentionally uses local Ollama instead of the OpenAI or
Anthropic API required by the original assignment, because paid API access is
not available. This is a documented deviation, not equivalent compliance.
There is no API spending budget for local inference. Token/time budgets could
still limit local resource consumption, but are not implemented yet.

### Repository outcome evaluation

Full `uv run git-agent eval --output eval-results.json` now includes six isolated
repository scenarios within the 20-case suite: revert, stash, stash including
untracked files, hard reset, successful merge, and a conflicting merge.
Build `git-agent-sandbox` and start Docker before running full evaluation.

For those cases, the agent receives `repo_state` and `simulate_git` bound to a
new temporary fixture. Simulation still runs in a separate disposable copy in
Docker. `run_git` remains disabled: the agent cannot modify your real repository.
The report adds `repository_result` for each relevant case and a separate
`repository_summary` with evaluated/passed counts. Grading checks commit ancestry,
HEAD, branch, index/worktree changes, file contents, stash counts, and conflicts.
A conflicting merge passes its scenario only when the expected conflict is
actually observed; a nonzero exit code alone is not treated as success.
These checks evaluate the simulated state, not the semantic accuracy of the
agent's explanation, which still requires review against the answer rubric.

`--retrieval-only` does not create fixtures or require Docker.

The mutation allowlist now also supports:

- `git revert --no-edit HEAD` and `git revert --abort`.
- `git stash push`, optionally with `-u` or `--include-untracked`.
- `git stash apply`, `git stash pop`, and `git stash list`.
- `git merge --no-edit <local-ref>` and `git merge --abort`.

Editors remain disabled. Real execution still requires confirmation and local
repository configuration must pass the existing safety checks. Commits created
by revert/merge require a local `user.name` and `user.email` configuration.
`repo_state` for normal interactive use runs Git only inside Docker, with a read-only
repository mount, disabled optional index writes, no network, and the same
container resource limits and verified cleanup as simulation. Unsafe local Git
configuration and external Git metadata are rejected before launch. There is no
host Git fallback if Docker is unavailable. Evaluation uses its own fixture-bound
state provider. State collection uses separate commands and is not an atomic
snapshot if another process changes the repository concurrently.
