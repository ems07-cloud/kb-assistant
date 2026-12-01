"""Настройки из переменных окружения. Ключ и адрес модели в код не зашиты."""
import os
from dataclasses import dataclass


@dataclass
class Settings:
    docs_dir: str = "demo_docs"
    db_path: str = "kb.sqlite3"
    llm_url: str = ""          # например https://api.example.ru/v1 ; пусто = имитация модели
    llm_key: str = ""
    llm_model: str = "model-name"
    top_k: int = 4             # сколько фрагментов отдаём модели
    min_score: float = 2.5     # ниже этого балла поиск считается «ничего не нашёл»
    min_coverage: float = 0.5  # какая доля слов вопроса должна встретиться в лучшем фрагменте

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        d = cls()
        return cls(
            docs_dir=e("KB_DOCS_DIR", d.docs_dir),
            db_path=e("KB_DB", d.db_path),
            llm_url=e("KB_LLM_URL", d.llm_url),
            llm_key=e("KB_LLM_KEY", d.llm_key),
            llm_model=e("KB_LLM_MODEL", d.llm_model),
            top_k=int(e("KB_TOP_K", d.top_k)),
            min_score=float(e("KB_MIN_SCORE", d.min_score)),
            min_coverage=float(e("KB_MIN_COVERAGE", d.min_coverage)),
        )
