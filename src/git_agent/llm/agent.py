"""One conversation turn: model/tool loop and its transient evidence state."""
import json

from .answers import AnswerValidator
from .citations import source_records, with_citation_labels
from .constants import SYSTEM_PROMPT, TOOLS
from .conversation import NO_HISTORY_ANSWER, has_conversation


def history_response(answer, history, return_history):
    return (answer, list(history or [])) if return_history else answer


class AgentTurn:
    def __init__(self, question, history, *, chat, options, executor, reporter, trace_id):
        self.history = list(history or [])
        self.messages = [SYSTEM_PROMPT, *self.history, {'role': 'user', 'content': question}]
        self.chat = chat
        self.options = options
        self.executor = executor
        self.reporter = reporter
        self.trace_id = trace_id
        self.used_sections = set(source_records(self.messages))
        self.retrieved_this_turn = False
        self.validator = AnswerValidator(question, has_conversation(history), self.generate, reporter)

    def generate(self, messages, *, tools):
        # Private application metadata must never be sent to the model.
        clean = [{k: v for k, v in m.items() if not k.startswith('_')}
                 if isinstance(m, dict) else m for m in messages]
        response = self.chat(messages=clean, options=self.options, tools=tools)
        self.reporter.record(response)
        return response

    def append_tool_result(self, name, result):
        message = {'role': 'tool', 'tool_name': name,
                   'content': json.dumps(result, ensure_ascii=False)}
        sources = source_records([message])
        self.used_sections.update(sources)
        self.retrieved_this_turn = self.retrieved_this_turn or bool(sources)
        if name in {'search_book', 'read_section'}:
            message['content'] = json.dumps(with_citation_labels(result), ensure_ascii=False)
        self.messages.append(message)

    def finish(self, answer, return_history):
        result = answer + (f'\n\nLangfuse trace ID: {self.trace_id}' if self.trace_id else '')
        self.reporter.finish()
        history = [m for m in self.messages[1:]
                   if not (isinstance(m, dict) and m.get('_citation_repair'))]
        return history_response(result, history, return_history)

    def run(self, max_calls, return_history):
        for _ in range(max_calls):
            response = self.generate(self.messages, tools=TOOLS)
            self.messages.append(response.message)
            if response.message.tool_calls:
                for call in response.message.tool_calls:
                    self.append_tool_result(*self.executor.execute(call))
                continue
            answer = self.validator.resolve(
                response.message, self.messages, self.used_sections, self.retrieved_this_turn,
            )
            if answer is None:
                return history_response(NO_HISTORY_ANSWER, self.history, return_history)
            return self.finish(answer, return_history)
        return self.finish('Agent stopped: maximum number of steps reached.', return_history)
