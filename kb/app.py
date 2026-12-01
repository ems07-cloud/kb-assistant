"""Веб-интерфейс на FastAPI: вопрос-ответ с источниками и журнал вопросов без ответа."""
from html import escape

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .assistant import Answer, Assistant
from .config import Settings
from .llm import MockLLM, OpenAICompatible
from .loader import load_folder
from .search import Index
from .store import Store

CSS = """
body{font:17px/1.55 system-ui,Segoe UI,Arial,sans-serif;margin:0;background:#f3f5f9;color:#1c2333}
header{background:#1f3a5f;color:#fff;padding:16px 32px;display:flex;gap:28px;align-items:baseline}
header b{font-size:21px} header a{color:#cfe0ff;text-decoration:none} header a:hover{text-decoration:underline}
main{max-width:980px;margin:24px auto;padding:0 20px}
.card{background:#fff;border-radius:10px;padding:18px 22px;margin-bottom:16px;box-shadow:0 1px 4px #0001}
form{display:flex;gap:10px} input[type=text]{flex:1;font-size:17px;padding:10px 12px;border:1px solid #b9c3d6;border-radius:8px}
button{font-size:17px;padding:10px 20px;border:0;border-radius:8px;background:#2f6fdb;color:#fff;cursor:pointer}
.q{color:#52607a;margin:0 0 6px} .a{font-size:19px;margin:0} .no{color:#a33b1f}
.src{border-left:4px solid #2f6fdb;padding:6px 14px;margin:10px 0;background:#f0f5ff;border-radius:0 8px 8px 0}
.src small,.muted{color:#52607a} h2{font-size:18px;margin:0 0 10px}
table{border-collapse:collapse;width:100%} td,th{padding:7px 10px;border-bottom:1px solid #e1e6ef;text-align:left;vertical-align:top}
.score{font-variant-numeric:tabular-nums;font-weight:600}
"""


def page(body: str) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>Ассистент по документам</title><style>{CSS}</style></head><body>
<header><b>Ассистент по документам «ТеплоДом»</b><a href="/">Вопрос-ответ</a><a href="/unanswered">Вопросы без ответа</a></header>
<main>{body}</main></body></html>""")


def render_answer(a: Answer) -> str:
    cls = "a" if a.answered else "a no"
    out = [f'<div class="card"><p class="q">Вопрос: {escape(a.question)}</p><p class="{cls}">{escape(a.text)}</p>']
    if a.sources:
        out.append("<h2 style='margin-top:16px'>Источники</h2>")
        for i, h in enumerate(a.sources, 1):
            out.append(f'<div class="src"><b>{escape(h.chunk.label)}</b> '
                       f'<small>· балл поиска {h.score}</small><br>{escape(h.chunk.text)}</div>')
    elif a.reason:
        out.append(f'<p class="muted">Причина: {escape(a.reason)}. Вопрос записан в журнал.</p>')
    out.append("</div>")
    return "".join(out)


FORM = ('<div class="card"><form method="post" action="/ask">'
        '<input type="text" name="question" placeholder="Например: сколько стоит доставка?" required minlength="3" autofocus>'
        '<button>Спросить</button></form></div>')


class AskIn(BaseModel):
    question: str


def create_app(settings: Settings | None = None, llm=None) -> FastAPI:
    s = settings or Settings.from_env()
    if llm is None:
        llm = OpenAICompatible(s.llm_url, s.llm_key, s.llm_model) if s.llm_url else MockLLM()
    store = Store(s.db_path)
    bot = Assistant(Index(load_folder(s.docs_dir)), llm, store, s)
    app = FastAPI(title="KB Assistant")
    app.state.assistant = bot

    @app.get("/", response_class=HTMLResponse)
    def index():
        return page(FORM)

    @app.post("/ask", response_class=HTMLResponse)
    def ask(question: str = Form(...)):
        try:
            return page(FORM + render_answer(bot.ask(question)))
        except ValueError as e:
            return page(FORM + f'<div class="card no">{escape(str(e))}</div>')

    @app.post("/api/ask")
    def api_ask(body: AskIn):
        try:
            a = bot.ask(body.question)
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"answered": a.answered, "answer": a.text, "reason": a.reason,
                "sources": [{"source": h.chunk.label, "score": h.score} for h in a.sources]}

    @app.get("/unanswered", response_class=HTMLResponse)
    def unanswered():
        rows = store.list()
        if not rows:
            return page('<div class="card">Пока все вопросы нашли ответ.</div>')
        head = ("<div class='card'><h2>Вопросы без ответа: что дописать в документы</h2>"
                "<table><tr><th>Когда</th><th>Вопрос</th><th>Почему</th><th>Что нашёл поиск (балл)</th></tr>")
        trs = []
        for r in rows:
            near = "<br>".join(f"{escape(n['label'])} <span class='score'>{n['score']}</span>"
                               for n in r["nearest"]) or "<span class='muted'>ничего</span>"
            trs.append(f"<tr><td>{r['asked_at']}</td><td>{escape(r['question'])}</td>"
                       f"<td>{escape(r['reason'])}</td><td>{near}</td></tr>")
        return page(head + "".join(trs) + "</table></div>")

    return app
