"""Tool dispatch and execution policy, independent of the agent loop."""
from dataclasses import dataclass, field
from collections.abc import Callable

from .reporting import short_result
from .tool_arguments import argument_error


@dataclass
class ToolExecutor:
    tools: dict
    invoke: Callable
    reporter: object
    allow_execution: bool = True
    isolated_tools: set = field(default_factory=set)
    evidence_log: list | None = None
    declined_commands: set = field(default_factory=set)

    def rejection(self, name, arguments):
        if not self.allow_execution and name not in {'search_book', 'read_section'} | self.isolated_tools:
            return {'error': 'Execution disabled during evaluation', 'executed': False}
        if not isinstance(arguments, dict):
            return {'error': 'Tool arguments must be an object', 'executed': False}
        if name == 'run_git':
            error = argument_error(name, arguments)
            if error is not None:
                return error
            if arguments['command'] in self.declined_commands:
                return {'error': 'User already declined this command', 'executed': False}
        if name not in self.tools:
            return {'error': f'Unknown tool: {name}'}
        return argument_error(name, arguments)

    def execute(self, call):
        name = call.function.name
        arguments = call.function.arguments or {}
        self.reporter.log(f'Tool: {name}; arguments: {short_result(arguments)}')
        result = self.rejection(name, arguments)
        if result is None:
            try:
                result = self.invoke(name, self.tools[name], arguments)
            except Exception as error:
                result = {'error': str(error), 'executed': False}
        if name == 'run_git' and isinstance(result, dict) and result.get('error') == 'User declined execution':
            self.declined_commands.add(arguments['command'])
        self.reporter.log(f'Result: {short_result(result)}')
        if self.evidence_log is not None:
            self.evidence_log.append({'name': name, 'arguments': arguments, 'result': result})
        return name, result
