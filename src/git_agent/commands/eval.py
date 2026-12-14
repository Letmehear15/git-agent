from ..eval.eval import run_eval


def eval(retrieval_only: bool = False, output: str | None = None):
    run_eval(retrieval_only=retrieval_only, output=output)
