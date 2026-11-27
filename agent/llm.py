"""The one place that knows the model provider. gpt-4o-mini everywhere.

OPENAI_API_KEY set  -> OpenAI directly (model gpt-4o-mini)
else OPENROUTER_API_KEY -> OpenRouter (model openai/gpt-4o-mini)
"""
import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

MODEL = "gpt-4o-mini"


def get_llm(temperature: float = 0) -> ChatOpenAI:
    if os.getenv("OPENAI_API_KEY"):
        return ChatOpenAI(model=MODEL, api_key=os.environ["OPENAI_API_KEY"], temperature=temperature, timeout=40)
    if os.getenv("OPENROUTER_API_KEY"):
        return ChatOpenAI(model=f"openai/{MODEL}", api_key=os.environ["OPENROUTER_API_KEY"],
                          base_url="https://openrouter.ai/api/v1", temperature=temperature, timeout=40)
    raise ValueError("OPENAI_API_KEY is not set. Locally: put it in .env. On Vercel: Settings > Environment Variables.")


def key_configured() -> bool:
    return bool(os.getenv("OPENAI_API_KEY") or os.getenv("OPENROUTER_API_KEY"))
