"""Языковая модель: OpenAI-совместимый клиент (POST {url}/chat/completions) и имитация для тестов."""
import re

import httpx

SYSTEM = (
    "Ты помощник по внутренним документам компании. Отвечай ТОЛЬКО по приведённым фрагментам. "
    "Если ответа во фрагментах нет — напиши ровно: НЕТ ОТВЕТА. "
    "Ничего не выдумывай и не добавляй от себя. Каждое утверждение сопровождай номером фрагмента "
    "в квадратных скобках, например [1]. Отвечай кратко, по-русски."
)


class LLMError(Exception):
    pass


class OpenAICompatible:
    def __init__(self, url: str, key: str, model: str, timeout: float = 30.0, transport=None):
        self.url, self.key, self.model = url.rstrip("/"), key, model
        self.client = httpx.Client(timeout=timeout, transport=transport)

    def complete(self, messages: list[dict]) -> str:
        try:
            r = self.client.post(
                f"{self.url}/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"model": self.model, "messages": messages, "temperature": 0},
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            raise LLMError(f"{type(e).__name__}") from e


class MockLLM:
    """Имитация модели: берёт из первого фрагмента предложение, ближе всего к вопросу, и ставит ссылку [1]."""

    def __init__(self):
        self.calls = 0

    def complete(self, messages: list[dict]) -> str:
        from .search import tokens
        self.calls += 1
        user = messages[-1]["content"]
        question = re.search(r"Вопрос: (.*)", user).group(1)
        body = re.split(r"\n\[1\][^\n]*\n", user, maxsplit=1)[1]
        body = re.split(r"\n\n\[\d+\]", body)[0]
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", body) if s.strip()]
        q = set(tokens(question))
        best = max(sentences, key=lambda s: len(q & set(tokens(s))))
        return f"{best} [1]"
