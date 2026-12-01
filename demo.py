"""Демонстрация без аккаунтов: модель заменена имитацией, документы вымышленные.

    python demo.py              - вопросы в консоли, затем веб-страница на http://127.0.0.1:8077/
    python demo.py --no-server  - только консоль
"""
import os
import sys
from pathlib import Path

from kb.app import create_app
from kb.config import Settings
from kb.llm import MockLLM

HERE = Path(__file__).parent
QUESTIONS = [
    "Сколько стоит доставка по Москве?",
    "Можно ли вернуть товар через 10 дней?",
    "Какая гарантия на обогреватель?",
    "Как сменить пароль в личном кабинете?",     # такого в документах нет
    "Можно ли оплатить криптовалютой?",          # слабое совпадение - ниже порога
    "Есть ли скидка студентам на обогреватели?",
    "Сколько стоит ремонт обогревателя после падения?",
]


def main():
    db = HERE / "demo.sqlite3"
    if db.exists():
        db.unlink()
    settings = Settings(docs_dir=str(HERE / "demo_docs"), db_path=str(db))
    app = create_app(settings, MockLLM())
    bot = app.state.assistant
    print(f"Загружено фрагментов: {len(bot.index.chunks)}\n")
    for q in QUESTIONS:
        a = bot.ask(q)
        print(f"Вопрос: {q}\nОтвет:  {a.text}")
        for h in a.sources:
            print(f"   источник: {h.chunk.label} (балл {h.score})")
        if not a.answered:
            print(f"   причина: {a.reason}")
        print()
    if "--no-server" in sys.argv:
        return
    import uvicorn
    print("Откройте http://127.0.0.1:8077/ (Ctrl+C - остановить)")
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8077)), log_level="warning")


if __name__ == "__main__":
    main()
