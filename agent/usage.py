"""Token usage for one question: a LangChain callback that adds up every model call and its graph node."""
from langchain_core.callbacks import BaseCallbackHandler

from agent import policy as P


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    return round((input_tokens * P.PRICE_INPUT_PER_M_USD + output_tokens * P.PRICE_OUTPUT_PER_M_USD) / 1e6, 6)


class UsageTracker(BaseCallbackHandler):
    def __init__(self):
        self.input = self.output = 0
        self.nodes: list[str] = []
        self._node_by_run: dict = {}

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kw):
        self._node_by_run[run_id] = (metadata or {}).get("langgraph_node", "model")

    def on_llm_end(self, response, *, run_id, **kw):
        self.nodes.append(self._node_by_run.pop(run_id, "model"))
        for gens in response.generations:
            for g in gens:
                u = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                self.input += u.get("input_tokens", 0)
                self.output += u.get("output_tokens", 0)

    def summary(self) -> dict:
        return {"input": self.input, "output": self.output, "total": self.input + self.output,
                "calls": len(self.nodes), "nodes": self.nodes, "cost_usd": cost_usd(self.input, self.output)}
