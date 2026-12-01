"""Поиск по словам: BM25, написанный вручную, + простая нормализация русских слов."""
import math
import re
from collections import Counter
from dataclasses import dataclass

from .loader import Chunk

STOP = set("""и в во не на с со по к у о об от до из за для при про как что это а но или же ли бы то так
какой какая какие какое каком какую какого сколько где когда можно нужно есть мне нам вам вас
ваш ваша ваши наш наша я мы вы он она они быть был была были будет""".split())

# окончания, от длинных к коротким; основа после обрезки не короче 3 букв
ENDINGS = sorted(set("""ами ями ого его ому ему ыми ими ией ают яют ует уют ить ать ять еть
ов ев ам ям ах ях ей ой ом ем ий ый ая яя ое ее ие ые ых их ую юю ою ею ет ют ут ит ат ят
а я у ю ы и е о ь й""".split()), key=len, reverse=True)


def stem(word: str) -> str:
    for end in ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[: -len(end)]
    return word


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-zа-я0-9]+", text.lower().replace("ё", "е"))
    return [stem(w) for w in words if w not in STOP and len(w) > 1]


@dataclass
class Hit:
    chunk: Chunk
    score: float
    matched: int   # сколько разных слов вопроса нашлось во фрагменте
    total: int     # сколько слов в вопросе


class Index:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        # заголовок считаем дважды: он весит больше обычного текста
        self.docs = [Counter(tokens(c.heading) * 2 + tokens(c.text)) for c in chunks]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if chunks else 1.0
        self.df: Counter = Counter()
        for d in self.docs:
            self.df.update(d.keys())

    def _idf(self, term: str) -> float:
        n, df = len(self.chunks), self.df.get(term, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 4) -> list[Hit]:
        q = list(dict.fromkeys(tokens(query)))
        hits = []
        for i, d in enumerate(self.docs):
            score, matched = 0.0, 0
            for t in q:
                f = d.get(t, 0)
                if not f:
                    continue
                matched += 1
                norm = f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
                score += self._idf(t) * norm
            if score > 0:
                hits.append(Hit(self.chunks[i], round(score, 2), matched, len(q)))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]
