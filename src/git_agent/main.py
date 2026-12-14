import typer
from dotenv import load_dotenv

load_dotenv()


from .commands.ask import ask
from .commands.chat import chat
from .commands.ingest import ingest
from .commands.eval import eval


app = typer.Typer()

app.command()(ask)
app.command()(chat)
app.command()(ingest)
app.command()(eval)


if __name__ == "__main__":
    app()