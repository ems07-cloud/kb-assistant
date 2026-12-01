import json
from pathlib import Path

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient

from kb.app import create_app
from kb.assistant import NO_ANSWER, Assistant
from kb.config import Settings
from kb.llm import LLMError, MockLLM, OpenAICompatible
from kb.loader import chunk_paragraphs, load_folder
from kb.search import Index, stem, tokens
from kb.store import Store

DOCS = str(Path(__file__).parent.parent / "demo_docs")


class FixedLLM:
    """Модель-заглушка с заранее заданным ответом."""
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, 0

    def complete(self, messages):
        self.calls += 1
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture
def settings(tmp_path):
    return Settings(docs_dir=DOCS, db_path=str(tmp_path / "t.sqlite3"))


def make(settings, llm):
    return Assistant(Index(load_folder(settings.docs_dir)), llm, Store(settings.db_path), settings)


# ---------- слова и загрузка ----------
def test_stem_unifies_russian_forms():
    assert stem("доставка") == stem("доставку") == stem("доставки")
    assert stem("гарантия") == stem("гарантии")


def test_tokens_drop_stopwords_and_yo():
    assert tokens("Что это за ёлка?") == ["елк"]


def test_markdown_split_by_headings(tmp_path):
    (tmp_path / "a.md").write_text("# Один\nтекст один\n## Два\nтекст два", encoding="utf-8")
    chunks = load_folder(str(tmp_path))
    assert [(c.heading, c.text) for c in chunks] == [("Один", "текст один"), ("Два", "текст два")]


def test_txt_heading_is_short_line_without_dot(tmp_path):
    (tmp_path / "a.txt").write_text("Гарантия\nСрок 24 месяца.", encoding="utf-8")
    c = load_folder(str(tmp_path))[0]
    assert c.heading == "Гарантия" and c.text == "Срок 24 месяца."


def test_docx_headings(tmp_path):
    d = Document()
    d.add_heading("Режим", 2)
    d.add_paragraph("Работаем до семи.")
    d.save(str(tmp_path / "a.docx"))
    assert load_folder(str(tmp_path))[0].heading == "Режим"


def test_long_section_is_split_and_unknown_files_skipped(tmp_path):
    (tmp_path / "x.pdf").write_bytes(b"%PDF")
    paras = [("Normal", "слово " * 80)] * 4
    chunks = chunk_paragraphs("big.md", paras)
    assert len(chunks) > 1 and all(len(c.text) <= 1000 for c in chunks)
    assert load_folder(str(tmp_path)) == []


def test_missing_folder_raises():
    with pytest.raises(FileNotFoundError):
        load_folder("нет_такой_папки")


# ---------- поиск ----------
def test_search_ranks_right_fragment_first():
    ix = Index(load_folder(DOCS))
    best = ix.search("Сколько стоит доставка по Москве?")[0]
    assert best.chunk.doc == "dostavka.md" and best.score > 5


def test_search_finds_nothing_for_unrelated_question():
    assert Index(load_folder(DOCS)).search("Какая погода завтра?") == []


# ---------- ассистент ----------
def test_answer_with_real_source(settings):
    a = make(settings, MockLLM()).ask("Какая гарантия на обогреватель?")
    assert a.answered and "24 месяца" in a.text
    assert a.sources[0].chunk.doc == "garantiya.txt"


def test_below_threshold_model_not_called_and_logged(settings):
    llm = FixedLLM("не должно вызываться [1]")
    a = make(settings, llm).ask("Как сменить пароль в личном кабинете?")
    assert not a.answered and a.text == NO_ANSWER and llm.calls == 0
    assert Store(settings.db_path).list()[0]["question"] == "Как сменить пароль в личном кабинете?"


def test_weak_match_is_refused_without_model(settings):
    llm = FixedLLM("Принимаем [1]")
    a = make(settings, llm).ask("Можно ли оплатить криптовалютой?")
    assert not a.answered and llm.calls == 0
    assert Store(settings.db_path).list()[0]["nearest"][0]["score"] > 0   # в журнале видно, что нашлось


def test_invented_source_is_rejected(settings):
    a = make(settings, FixedLLM("Доставка стоит 100 рублей [7].")).ask("Сколько стоит доставка по Москве?")
    assert not a.answered and "не было среди фрагментов" in a.reason


def test_answer_without_source_is_rejected(settings):
    a = make(settings, FixedLLM("Доставка стоит 350 рублей.")).ask("Сколько стоит доставка по Москве?")
    assert not a.answered and "без указания источника" in a.reason


def test_model_says_no_answer_and_model_failure(settings):
    a = make(settings, FixedLLM("НЕТ ОТВЕТА")).ask("Сколько стоит доставка по Москве?")
    assert not a.answered
    b = make(settings, FixedLLM(error=LLMError("TimeoutException"))).ask("Сколько стоит доставка по Москве?")
    assert not b.answered and "модель недоступна" in b.reason


def test_short_question_rejected(settings):
    with pytest.raises(ValueError):
        make(settings, MockLLM()).ask("  ")


# ---------- клиент модели ----------
def test_openai_request_format_and_parsing():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["auth"], seen["body"] = str(request.url), request.headers["authorization"], json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": " Ответ [1] "}}]})

    c = OpenAICompatible("https://llm.example.ru/v1/", "secret", "m1", transport=httpx.MockTransport(handler))
    assert c.complete([{"role": "user", "content": "q"}]) == "Ответ [1]"
    assert seen["url"] == "https://llm.example.ru/v1/chat/completions"
    assert seen["auth"] == "Bearer secret" and seen["body"]["model"] == "m1"


def test_openai_http_error_becomes_llm_error():
    c = OpenAICompatible("https://llm.example.ru/v1", "k", "m", transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(LLMError):
        c.complete([{"role": "user", "content": "q"}])


# ---------- веб ----------
def test_web_flow(settings):
    client = TestClient(create_app(settings, MockLLM()))
    assert client.get("/").status_code == 200
    ok = client.post("/ask", data={"question": "Сколько стоит доставка по Москве?"}).text
    assert "350 рублей" in ok and "dostavka.md" in ok
    client.post("/ask", data={"question": "<b>Как сменить пароль?</b>"})
    log = client.get("/unanswered").text
    assert "&lt;b&gt;" in log and "<b>Как" not in log      # экранирование


def test_api_ask_and_validation(settings):
    client = TestClient(create_app(settings, MockLLM()))
    r = client.post("/api/ask", json={"question": "Есть ли рассрочка?"}).json()
    assert r["answered"] and r["sources"][0]["source"].startswith("oplata.md")
    assert client.post("/api/ask", json={"question": "а"}).status_code == 422
