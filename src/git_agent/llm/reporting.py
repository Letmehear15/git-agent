"""Verbose output and usage accounting for one agent turn."""
import json
from dataclasses import dataclass


def short_result(value, limit=500):
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text[:limit] + ('…' if len(text) > limit else '')


@dataclass
class TurnReporter:
    console: object
    verbose: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    total_cost: float | None = None

    def record(self, response):
        self.input_tokens += getattr(response, 'prompt_eval_count', 0) or 0
        self.output_tokens += getattr(response, 'eval_count', 0) or 0
        cost = getattr(response, 'total_cost', None)
        if isinstance(cost, (int, float)):
            self.total_cost = (self.total_cost or 0) + cost

    def log(self, message):
        if self.verbose:
            self.console.print(message, markup=False)

    def finish(self):
        cost = str(self.total_cost) if self.total_cost is not None else 'unavailable (local Ollama)'
        self.log(f'Tokens: input={self.input_tokens}, output={self.output_tokens}; cost: {cost}')
