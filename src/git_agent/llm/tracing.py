from langfuse import observe, get_client
from ollama import chat

from ..config import model


@observe(as_type="generation", name="ollama-chat")
def traced_chat(messages: list, tools: list, options: dict):
    response = chat(
        model=model,
        messages=messages,
        tools=tools,
        options=options,
    )

    get_client().update_current_generation(
        model=model,
        usage_details={
            "input": response.prompt_eval_count or 0,
            "output": response.eval_count or 0,
        },
    )

    return response


@observe(name="execute-tool")
def traced_tool_call(name: str, tool, arguments: dict):
    result = tool(**arguments)

    if name == "search_book" and isinstance(result, list):
        get_client().update_current_span(
            metadata={
                "retrieved_chunks": [
                    {
                        "chunk_id": item["chunk_id"],
                        "section_id": item["section_id"],
                        "score": item["score"],
                    }
                    for item in result
                ]
            }
        )

    return result