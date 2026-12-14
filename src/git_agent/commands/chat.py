
from rich.console import Console
from rich.markdown import Markdown
from langfuse import get_client

from ..llm.client import ask_llm

console = Console()


def chat(verbose: bool = False):
    history = []

    console.print("[bold green]Git Assistant Chat[/bold green]")
    console.print(
        "[dim]Type /exit to quit, /clear to reset history.[/dim]\n"
    )

    try:
        while True:
            try:
                question = console.input(
                    "[bold cyan]You:[/bold cyan] "
                ).strip()
            except (KeyboardInterrupt, EOFError):
                console.print("\nGoodbye!")
                break

            if question.lower() in ("/exit", "exit", "quit"):
                console.print("Goodbye!")
                break

            if question.lower() == "/clear":
                history = []
                console.print("[green]History cleared. Previous messages are no longer available.[/green]\n")
                continue

            if not question:
                continue

            console.print("[green]Thinking...[/green]")

            try:
                answer, history = ask_llm(
                    question,
                    history=history,
                    return_history=True,
                    verbose=verbose,
                )

                console.print(
                    "\n[bold green]Agent:[/bold green]"
                )
                console.print(Markdown(answer))
                console.print()

            except Exception as error:
                console.print(
                    f"[bold red]Error:[/bold red] {error}"
                )

            finally:
                get_client().flush()

    finally:
        get_client().flush()
