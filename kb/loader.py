"""Загрузка документов (.md, .txt, .docx) и нарезка на фрагменты с заголовками."""
import re
from dataclasses import dataclass
from pathlib import Path

MAX_CHARS = 700  # длинный раздел режем по абзацам


@dataclass
class Chunk:
    doc: str      # имя файла
    heading: str  # заголовок раздела
    text: str

    @property
    def label(self) -> str:
        return f"{self.doc} — {self.heading}"


def _read_docx(path: Path) -> list[tuple[str, str]]:
    """Возвращает список (стиль, текст) по абзацам."""
    from docx import Document
    return [(p.style.name or "", p.text.strip()) for p in Document(str(path)).paragraphs if p.text.strip()]


def _lines_from_text(raw: str, plain: bool = False) -> list[tuple[str, str]]:
    """В .md заголовки с #; в .txt заголовком считаем короткую строку без знака препинания в конце."""
    out = []
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^#{1,6}\s+(.*)", s)
        if m:
            out.append(("Heading", m.group(1)))
        elif plain and len(s) < 60 and s[-1] not in ".!?:;,":
            out.append(("Heading", s))
        else:
            out.append(("Normal", s))
    return out


def _split_long(parts: list[str]) -> list[str]:
    pieces, cur = [], ""
    for part in parts:
        if cur and len(cur) + len(part) > MAX_CHARS:
            pieces.append(cur)
            cur = ""
        cur = f"{cur}\n{part}".strip()
    if cur:
        pieces.append(cur)
    return pieces


def chunk_paragraphs(doc: str, paras: list[tuple[str, str]]) -> list[Chunk]:
    heading, body, chunks = Path(doc).stem, [], []

    def flush():
        for piece in _split_long(body):
            chunks.append(Chunk(doc, heading, piece))
        body.clear()

    for style, text in paras:
        if style.startswith(("Heading", "Заголовок", "Title")):
            flush()
            heading = text
        else:
            body.append(text)
    flush()
    return chunks


def load_folder(folder: str) -> list[Chunk]:
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError(f"Папка с документами не найдена: {folder}")
    chunks: list[Chunk] = []
    for path in sorted(root.iterdir()):
        ext = path.suffix.lower()
        if ext in (".md", ".txt"):
            paras = _lines_from_text(path.read_text(encoding="utf-8"), plain=ext == ".txt")
        elif ext == ".docx":
            paras = _read_docx(path)
        else:
            continue  # прочие файлы молча пропускаем
        chunks += chunk_paragraphs(path.name, paras)
    return chunks
