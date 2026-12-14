"""Public agent API and dependency wiring."""
from rich.console import Console
from langfuse import observe, get_client

from ..tools.read_section import read_section
from ..tools.search_book import search_book
from ..tools.repo_state import repo_state
from ..tools.run_git.run_git import run_git
from ..tools.simulate_git.simulate_git import simulate_git
from ..config import MAX_LLM_CALLS
from .tracing import traced_chat, traced_tool_call
from .citations import source_records
from .conversation import NO_HISTORY_ANSWER, unavailable_recall
from .agent import AgentTurn, history_response
from .execution import ToolExecutor
from .reporting import TurnReporter

console = Console()

tools_map = {
    "repo_state": repo_state,
    "search_book": search_book,
    "read_section": read_section,
    "simulate_git": simulate_git,
    "run_git": run_git,
}

options = {"temperature": 0, "num_ctx": 16384}


def get_used_sections(messages):
    return set(source_records(messages))


@observe(name="git-agent")
def ask_llm(
    question: str,
    history: list | None = None,
    return_history: bool = False,
    *, verbose: bool = False, allow_execution: bool = True,
    evidence_log: list | None = None,
    tool_overrides: dict | None = None,
):
    reporter = TurnReporter(console, verbose)
    if unavailable_recall(question, history):
        reporter.log("Conversation history unavailable; no model or tool calls made.")
        return history_response(NO_HISTORY_ANSWER, history, return_history)

    overrides = tool_overrides or {}
    executor = ToolExecutor(
        tools={**tools_map, **overrides}, invoke=traced_tool_call, reporter=reporter,
        allow_execution=allow_execution,
        isolated_tools=set(overrides) & {"repo_state", "simulate_git"},
        evidence_log=evidence_log,
    )
    turn = AgentTurn(
        question, history, chat=traced_chat, options=options,
        executor=executor, reporter=reporter,
        trace_id=get_client().get_current_trace_id(),
    )
    return turn.run(MAX_LLM_CALLS, return_history)
