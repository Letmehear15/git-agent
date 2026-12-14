from pathlib import Path
from rich.console import Console

console = Console()


def reader(path_to_asc: str) -> list[dict[str, str]]:
    path = Path(path_to_asc)
    result = []

    if not path.exists():
        console.print(f"[red]Error:[/red] Path '{path_to_asc}' does not exist.")
        return

    if not path.is_dir():
        console.print("[red]Error: Not a directory[/red]")
        return []

    for file_path in path.rglob("*.asc"):
        try:
            content = file_path.read_text(encoding="utf-8")

            result.append(
                {
                    "file_path": file_path.relative_to(path).as_posix(),
                    "content": content,
                }
            )

        except UnicodeDecodeError:
            console.print(
                f"[yellow]Warning: File {file_path.name} is not valid UTF-8[/]"
            )
        except Exception as e:
            console.print(
                f"[red]Failed to read file {file_path.name}: {e}[/]"
            )

    return result
