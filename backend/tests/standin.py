"""A stand-in for a language model: it replays a script, so tests cost nothing and always give the same result."""

from langchain_core.messages import AIMessage

USAGE = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}


def says(text: str = "", *, calls: list[tuple[str, dict]] | None = None, stop: str = "end_turn", usage=USAGE):
    tools = [{"name": name, "args": args, "id": f"call_{i}"} for i, (name, args) in enumerate(calls or [])]
    return AIMessage(text, tool_calls=tools, response_metadata={"stop_reason": stop}, usage_metadata=usage)


class Script:
    """Takes the place of a LangChain chat model. A reply may be a message, an error, or a function of the history."""

    def __init__(self, *replies, read=None):
        self.replies, self.read = list(replies), read
        self.seen: list[list] = []

    def bind_tools(self, tools):
        self.tools = tools
        return self

    def invoke(self, messages, **options):
        self.seen.append(list(messages))
        reply = self.replies.pop(0)
        reply = reply(messages) if callable(reply) else reply
        if isinstance(reply, Exception):
            raise reply
        return reply

    def with_structured_output(self, shape, **options):
        script = self

        class Reader:
            def invoke(self, messages):
                answer = script.read(messages[-1][1])
                if isinstance(answer, Exception):
                    raise answer
                if isinstance(answer, AIMessage):
                    return {"raw": answer, "parsed": None}
                return {"raw": says("{}"), "parsed": shape.model_validate(answer)}

        return Reader()
