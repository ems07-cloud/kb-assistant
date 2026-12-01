"""Главная логика: поиск -> порог -> модель -> проверка источников."""
import re
from dataclasses import dataclass, field

from .config import Settings
from .llm import SYSTEM, LLMError
from .search import Hit, Index
from .store import Store

NO_ANSWER = "В документах этого нет, передаю вопрос человеку."


@dataclass
class Answer:
    question: str
    text: str
    answered: bool
    reason: str = ""                                    # почему не ответили
    sources: list[Hit] = field(default_factory=list)    # только реально процитированные
    found: list[Hit] = field(default_factory=list)      # всё, что нашёл поиск


def build_prompt(question: str, hits: list[Hit]) -> list[dict]:
    parts = [f"[{i}] ({h.chunk.label})\n{h.chunk.text}" for i, h in enumerate(hits, 1)]
    user = f"Вопрос: {question}\n\nФрагменты:\n" + "\n\n".join(parts)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


class Assistant:
    def __init__(self, index: Index, llm, store: Store, settings: Settings):
        self.index, self.llm, self.store, self.s = index, llm, store, settings

    def _refuse(self, question: str, reason: str, hits: list[Hit]) -> Answer:
        self.store.add(question, reason, [{"label": h.chunk.label, "score": h.score} for h in hits])
        return Answer(question, NO_ANSWER, False, reason, found=hits)

    def ask(self, question: str) -> Answer:
        question = question.strip()
        if len(question) < 3:
            raise ValueError("Вопрос слишком короткий")
        hits = self.index.search(question, self.s.top_k)
        # 1. порог: поиск ничего подходящего не нашёл - модель не вызываем
        if (not hits or hits[0].score < self.s.min_score
                or hits[0].matched / hits[0].total < self.s.min_coverage):
            return self._refuse(question, "поиск не нашёл подходящих фрагментов", hits)
        # 2. вызов модели
        try:
            text = self.llm.complete(build_prompt(question, hits))
        except LLMError as e:
            return self._refuse(question, f"модель недоступна ({e})", hits)
        if "НЕТ ОТВЕТА" in text.upper():
            return self._refuse(question, "модель не нашла ответа во фрагментах", hits)
        # 3. проверка источников: номера должны быть среди переданных фрагментов
        cited = [int(n) for n in re.findall(r"\[(\d+)\]", text)]
        if not cited:
            return self._refuse(question, "ответ без указания источника отклонён", hits)
        if any(n < 1 or n > len(hits) for n in cited):
            return self._refuse(question, "ответ сослался на источник, которого не было среди фрагментов", hits)
        sources = [hits[n - 1] for n in dict.fromkeys(cited)]
        return Answer(question, text, True, sources=sources, found=hits)
