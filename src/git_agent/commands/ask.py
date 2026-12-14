from rich.console import Console
from rich.markdown import Markdown
from ..llm.client import ask_llm

from langfuse import get_client

console = Console()

def ask (
        ask: str,
        verbose: bool = False,
    ):
    console.print("[green]Thinking...[/green]")
    answer = ask_llm(ask, verbose=verbose)
    get_client().flush()
    console.print(Markdown(f"[blue]Answer:[/blue] {answer}"))