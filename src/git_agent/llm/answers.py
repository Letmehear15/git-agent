"""Validate final answers and allow exactly one evidence-based citation repair."""
from .citations import citation_errors, repair_messages
from .conversation import claims_prior_conversation


class AnswerValidator:
    def __init__(self, question, had_conversation, generate, reporter):
        self.question = question
        self.had_conversation = had_conversation
        self.generate = generate
        self.reporter = reporter

    def invented_memory(self, answer):
        return not self.had_conversation and claims_prior_conversation(answer)

    def resolve(self, message, messages, used_sections, required):
        """None means unavailable memory; never retain that fabricated answer."""
        answer = message.content or ''
        if self.invented_memory(answer):
            messages.pop()
            return None
        errors = citation_errors(answer, used_sections, required)
        if not errors:
            return answer

        messages.pop()  # An unverified draft must not enter chat history.
        self.reporter.log('Citation validation failed: ' + '; '.join(errors))
        repaired = self.generate(
            repair_messages(self.question, answer, messages, errors), tools=[],
        )
        answer = repaired.message.content or ''
        if self.invented_memory(answer):
            return None
        errors = citation_errors(answer, used_sections, required)
        if repaired.message.tool_calls or not answer.strip():
            errors.append('repair_did_not_return_an_answer')
        if errors:
            self.reporter.log('Citation repair failed: ' + '; '.join(errors))
            answer = 'Unable to provide a verified Pro Git answer: citations are missing or invalid.'
        messages.append({'role': 'assistant', 'content': answer})
        return answer
