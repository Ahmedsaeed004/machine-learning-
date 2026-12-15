"""
rag.py
The brain of the app: chunking, indexing, retrieval, answering, quiz generation.

Design goals
------------
* Works fully offline: hybrid TF-IDF (word n-grams + character n-grams) + extractive
  answering. No model download, no API key, no GPU.
* Optional: if GROQ_API_KEY or GEMINI_API_KEY is set, the same retrieved context is
  passed to a free LLM to write a nicer answer. Any failure falls back to extractive.
* Arabic-aware: normalisation of hamza/ya/ta-marbuta, diacritics and tatweel, plus
  char n-grams so Arabic morphology does not break matching. English terms stay as-is.
"""
from __future__ import annotations

import json
import math
import os
import random
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# --------------------------------------------------------------------------------------
# text utilities
# --------------------------------------------------------------------------------------

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_WS = re.compile(r"\s+")

STOPWORDS = set("""
a an the and or but if then than that this these those of in on at to for from by with without into over under
is are was were be been being do does did done has have had having it its as such can could should would may
might must will shall not no nor so very more most less least about above after again all also am any because
before between both each few further here how i just me my own same she he his her him they them their we our
you your yours who whom which what when where why while during out up down off again once only own too s t
هو هي هم هن انا أنا انت أنت انتم احنا إحنا نحن في فى من على علي عن الى إلى مع بين قبل بعد كل بعض او أو و
اللي الذي التي الذين هذا هذه هذان ذلك تلك هناك هنا كان كانت يكون تكون لم لن لا ما ماذا كيف لماذا متى اين أين
هل قد لقد ثم لكن بس كمان جدا جدًا يعني اي أي فيه فيها منه منها عليه عليها ده دي دا كده كذلك حيث عند عندما
اذا إذا لو حتى إلى الي لكنه ولا وما وهو وهي وقد وكان يمكن ممكن لازم عشان علشان دا دة كدا كمان برضه
""".split())


def has_arabic(text: str) -> bool:
    return bool(_ARABIC_RE.search(text or ""))


def normalize(text: str) -> str:
    """Lowercase, strip Arabic diacritics, unify letter variants, drop punctuation."""
    if not text:
        return ""
    t = text.lower()
    t = _DIACRITICS.sub("", t)
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"), ("ى", "ي"),
                     ("ئ", "ي"), ("ؤ", "و"), ("ة", "ه"), ("گ", "ك"), ("پ", "ب")):
        t = t.replace(src, dst)
    t = re.sub(r"[^\w\u0600-\u06FF]+", " ", t, flags=re.UNICODE)
    return _WS.sub(" ", t).strip()


def tokenize(text: str) -> List[str]:
    return [t for t in normalize(text).split() if t and t not in STOPWORDS]


_SENT_SPLIT = re.compile(r"(?<=[.!?؟;؛])\s+|\n+|(?<=:)\s*\n")


def split_sentences(text: str) -> List[str]:
    parts = [p.strip(" -•\t") for p in _SENT_SPLIT.split(text or "")]
    out = []
    for p in parts:
        if not p:
            continue
        # very long lines (slides) get split on commas too
        if len(p) > 400:
            out.extend([s.strip() for s in re.split(r"(?<=[،,])\s+", p) if s.strip()])
        else:
            out.append(p)
    return [s for s in out if len(s) > 2]


# --------------------------------------------------------------------------------------
# chunks
# --------------------------------------------------------------------------------------

@dataclass
class Chunk:
    cid: str
    doc: str
    page: int
    text: str
    empty: bool = False

    def as_dict(self) -> Dict:
        return {"cid": self.cid, "doc": self.doc, "page": self.page, "text": self.text}


def chunk_pages(pages: Sequence[Dict], max_chars: int = 900, overlap: int = 150) -> List[Chunk]:
    """Pack each page's text into overlapping chunks. One chunk per short page."""
    chunks: List[Chunk] = []
    for p in pages:
        text = (p.get("text") or "").strip()
        doc, page = p["doc"], int(p["page"])
        if len(text) < 40:
            chunks.append(Chunk(f"{doc}#{page}#0", doc, page, text, empty=True))
            continue
        start, idx = 0, 0
        while start < len(text):
            piece = text[start:start + max_chars]
            if start + max_chars < len(text):
                cut = max(piece.rfind("\n\n"), piece.rfind(". "), piece.rfind("؟ "))
                if cut > max_chars * 0.55:
                    piece = piece[:cut + 1]
            chunks.append(Chunk(f"{doc}#{page}#{idx}", doc, page, piece.strip()))
            idx += 1
            if start + len(piece) >= len(text):
                break
            start += max(1, len(piece) - overlap)
    return [c for c in chunks if c.text.strip()]


# --------------------------------------------------------------------------------------
# index
# --------------------------------------------------------------------------------------

@dataclass
class Hit:
    chunk: Chunk
    score: float
    word_score: float = 0.0
    char_score: float = 0.0


class RagIndex:
    """Hybrid TF-IDF index over chunks."""

    def __init__(self, chunks: Sequence[Chunk], word_weight: float = 0.65):
        self.chunks: List[Chunk] = list(chunks)
        self.word_weight = word_weight
        self.word_vec: Optional[TfidfVectorizer] = None
        self.char_vec: Optional[TfidfVectorizer] = None
        self._word_mat = None
        self._char_mat = None
        self._norm_texts: List[str] = []
        self._built = False

    # -- build ------------------------------------------------------------------
    def build(self) -> "RagIndex":
        self._norm_texts = [normalize(c.text) for c in self.chunks]
        if not any(self._norm_texts):
            self._built = False
            return self
        self.word_vec = TfidfVectorizer(
            analyzer="word", ngram_range=(1, 2), sublinear_tf=True,
            min_df=1, token_pattern=r"(?u)\b\w+\b", lowercase=False,
        )
        self._word_mat = self.word_vec.fit_transform(self._norm_texts)
        self.char_vec = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=1,
            lowercase=False,
        )
        self._char_mat = self.char_vec.fit_transform(self._norm_texts)
        self._built = True
        return self

    @property
    def built(self) -> bool:
        return self._built

    @property
    def n_chunks(self) -> int:
        return len(self.chunks)

    @property
    def n_pages(self) -> int:
        return len({(c.doc, c.page) for c in self.chunks})

    @property
    def docs(self) -> List[str]:
        return sorted({c.doc for c in self.chunks})

    # -- search -----------------------------------------------------------------
    def search(self, query: str, k: int = 4) -> List[Hit]:
        if not self._built or not query.strip():
            return []
        q = normalize(query)
        if not q:
            return []
        wq = self.word_vec.transform([q])
        cq = self.char_vec.transform([q])
        ws = cosine_similarity(wq, self._word_mat)[0]
        cs = cosine_similarity(cq, self._char_mat)[0]
        combo = self.word_weight * ws + (1 - self.word_weight) * cs
        order = np.argsort(-combo)[:max(1, k)]
        hits = []
        for i in order:
            hits.append(Hit(self.chunks[int(i)], float(combo[i]),
                            float(ws[int(i)]), float(cs[int(i)])))
        # optional Gradient Boosting re-ranker (rerank.py). No model -> unchanged order.
        try:
            from rerank import maybe_rerank
            hits = maybe_rerank(self, query, hits)
        except Exception:
            pass
        return hits

    # -- vocabulary helpers -----------------------------------------------------
    def idf(self, term: str) -> float:
        if not self.word_vec:
            return 1.0
        vocab = self.word_vec.vocabulary_
        t = normalize(term)
        if t in vocab:
            return float(self.word_vec.idf_[vocab[t]])
        return float(max(self.word_vec.idf_)) if len(self.word_vec.idf_) else 1.0

    def keyword_pairs(self, k: int = 250) -> List[str]:
        """Term-like tokens in their ORIGINAL spelling, best first (for quiz options)."""
        if not self.word_vec:
            return []
        vocab = self.word_vec.vocabulary_
        idf = self.word_vec.idf_
        counts: Dict[str, Dict[str, int]] = {}
        token_re = re.compile(r"[A-Za-z][A-Za-z\-]{3,}|[\u0600-\u06FF]{4,}")
        for chunk in self.chunks:
            for tok in token_re.findall(chunk.text or ""):
                norm = normalize(tok)
                if not norm or norm in STOPWORDS or norm not in vocab:
                    continue
                if any(ch.isdigit() for ch in tok):
                    continue
                counts.setdefault(norm, {})
                counts[norm][tok] = counts[norm].get(tok, 0) + 1
        scored = []
        for norm, forms in counts.items():
            surface = max(forms.items(), key=lambda kv: kv[1])[0]
            scored.append((float(idf[vocab[norm]]), surface))
        scored.sort(key=lambda kv: -kv[0])
        seen, out = set(), []
        for _, surface in scored:
            key = surface.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(surface)
        return out[:k]

    def keywords(self, k: int = 120) -> List[str]:
        """Term-like tokens from the corpus, best (highest idf) first."""
        return self.keyword_pairs(k)

    # -- sentence scoring -------------------------------------------------------
    def score_sentences(self, query: str, sentences: Sequence[str]) -> List[float]:
        q_terms = set(tokenize(query))
        if not q_terms:
            return [0.0] * len(sentences)
        idf = {t: self.idf(t) for t in q_terms}
        scores = []
        for s in sentences:
            toks = set(tokenize(s))
            hit = sum(idf[t] for t in q_terms if t in toks)
            scores.append(hit / math.sqrt(max(1, len(toks))))
        return scores


# --------------------------------------------------------------------------------------
# answering
# --------------------------------------------------------------------------------------

def _pick_sentences(index: RagIndex, question: str, hits: Sequence[Hit],
                    max_sentences: int = 3) -> List[Tuple[str, Chunk]]:
    """Pick the sentences that answer the question, favouring the best passage.

    Two ideas keep the answer readable:
    * a sentence counts more when it sits in a better-matching passage, and
    * once a sentence is picked, the sentence right after it is added too
      (it is usually the continuation of the same idea, e.g. the first step
      after a "steps of the algorithm:" line).
    """
    pool: List[Tuple[str, Chunk, float]] = []      # (sentence, chunk, chunk score)
    for h in hits[:3]:
        for s in split_sentences(h.chunk.text):
            if len(s) >= 15:
                pool.append((s, h.chunk, h.score))
    if not pool:
        return []
    best_chunk = hits[0].score if hits else 0.0
    raw = index.score_sentences(question, [s for s, _, _ in pool])
    scores = [r * ((c / best_chunk) ** 2 if best_chunk > 0 else 0.0)
              for r, (_, _, c) in zip(raw, pool)]
    ranked = sorted(range(len(pool)), key=lambda i: -scores[i])
    top = scores[ranked[0]] if ranked else 0.0

    order: List[int] = []
    seen = set()
    for i in ranked:
        if scores[i] <= 0 or scores[i] < 0.45 * top:
            continue
        key = normalize(pool[i][0])[:60]
        if key in seen:
            continue
        seen.add(key)
        order.append(i)
        # add the following sentence of the same passage as context
        nxt = i + 1
        if nxt < len(pool) and pool[nxt][1] is pool[i][1]:
            key2 = normalize(pool[nxt][0])[:60]
            if key2 not in seen:
                seen.add(key2)
                order.append(nxt)
        if len(order) >= max_sentences:
            break
    if not order:
        order = list(range(min(2, len(pool))))  # nothing matched: opening of best passage
    return [(pool[i][0], pool[i][1]) for i in order[:max_sentences]]


def _extractive_answer(index: RagIndex, question: str, hits: Sequence[Hit]) -> str:
    chosen = _pick_sentences(index, question, hits)
    if not chosen:
        return "المستندات المرفوعة مفيهاش إجابة واضحة للسؤال ده. جرّب تصيغ السؤال بكلمات قريبة من اللي في المحاضرة."
    lines = []
    for sent, chunk in chosen:
        lines.append(f"- {sent}\n  **المصدر:** {chunk.doc} — صفحة {chunk.page}")
    return "\n\n".join(lines)


# ---------------------------- optional free LLM --------------------------------------

LLM_SYSTEM = (
    "You are a study assistant for a university course. Answer ONLY from the numbered "
    "context passages. If the passages do not contain the answer, say so plainly. "
    "Answer in the language of the question (Egyptian Arabic if the question is Arabic), "
    "keep technical terms in English. Cite the source of every claim as [doc, p.N]. "
    "Be short and precise; no preamble."
)


def _context_block(hits: Sequence[Hit], limit: int = 5) -> str:
    parts = []
    for n, h in enumerate(hits[:limit], start=1):
        parts.append(f"[{n}] ({h.chunk.doc}, p.{h.chunk.page})\n{h.chunk.text.strip()}")
    return "\n\n".join(parts)


def llm_available() -> Optional[str]:
    if os.environ.get("GROQ_API_KEY"):
        return "groq"
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    return None


def _post_json(url: str, payload: Dict, headers: Dict, timeout: int = 40) -> Dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def llm_answer(question: str, hits: Sequence[Hit]) -> Optional[str]:
    """Ask a free LLM (Groq / Gemini) to phrase the answer. None on any problem."""
    provider = llm_available()
    if not provider or not hits:
        return None
    user_msg = f"Context passages:\n\n{_context_block(hits)}\n\nQuestion: {question}"
    try:
        if provider == "groq":
            model = os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile")
            data = _post_json(
                "https://api.groq.com/openai/v1/chat/completions",
                {"model": model, "temperature": 0.1, "max_tokens": 700,
                 "messages": [{"role": "system", "content": LLM_SYSTEM},
                              {"role": "user", "content": user_msg}]},
                {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
            )
            return (data["choices"][0]["message"]["content"] or "").strip() or None
        model = os.environ.get("LLM_MODEL", "gemini-2.0-flash")
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        data = _post_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
            {"systemInstruction": {"parts": [{"text": LLM_SYSTEM}]},
             "contents": [{"parts": [{"text": user_msg}]}],
             "generationConfig": {"temperature": 0.1, "maxOutputTokens": 800}},
            {},
        )
        cands = data.get("candidates") or []
        if not cands:
            return None
        parts = cands[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        return text or None
    except Exception:
        return None


def answer_question(index: RagIndex, question: str, top_k: int = 4,
                    use_llm: bool = True) -> Dict:
    """Retrieve, then answer. Returns dict with answer text, sources and engine used."""
    hits = index.search(question, k=top_k)
    sources = [
        {"doc": h.chunk.doc, "page": h.chunk.page, "score": round(h.score, 3),
         "text": h.chunk.text}
        for h in hits
    ]
    best = hits[0].score if hits else 0.0
    engine = "extractive"
    answer = None
    if use_llm and hits:
        answer = llm_answer(question, hits)
        if answer:
            engine = "llm"
    if not answer:
        answer = _extractive_answer(index, question, hits)
    if best < 0.06:
        answer = ("مفيش جزء في المستندات قريب أوي من السؤال ده (أقوى تشابه "
                  f"{best:.2f}). دي أقرب الصفحات، بس راجعها بنفسك.\n\n" + answer)
    return {"answer": answer, "sources": sources, "engine": engine,
            "best_score": round(best, 3)}


# --------------------------------------------------------------------------------------
# quiz generation (offline, cloze-style MCQ)
# --------------------------------------------------------------------------------------

AR_Q = "أكمل الفراغ: "
EN_Q = "Fill in the blank: "


def build_quiz(index: RagIndex, n: int = 5, seed: int = 0,
               use_llm: bool = False) -> List[Dict]:
    """Generate n cloze MCQs from the corpus. Deterministic for a given seed."""
    rng = random.Random(seed)
    keywords = index.keywords(200)
    kw_set = set(keywords)
    if not keywords:
        return []

    # candidate sentences: long enough, contains a corpus keyword
    candidates: List[Tuple[str, Chunk, str]] = []
    for chunk in index.chunks:
        if chunk.empty:
            continue
        for sent in split_sentences(chunk.text):
            if not (60 <= len(sent) <= 420):
                continue
            terms = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}|[\u0600-\u06FF]{5,}", sent)]
            good = [w for w in terms if normalize(w) in kw_set]
            if not good:
                continue
            # prefer the most "technical" word: highest idf
            best = max(good, key=lambda w: index.idf(w))
            if best.lower() in STOPWORDS:
                continue
            candidates.append((sent, chunk, best))
    if not candidates:
        return []

    rng.shuffle(candidates)
    quiz, used_terms, used_sents = [], set(), set()
    for sent, chunk, term in candidates:
        if len(quiz) >= n:
            break
        if term.lower() in used_terms or sent[:40] in used_sents:
            continue
        pattern = re.compile(r"(?<![\w\u0600-\u06FF])" + re.escape(term) + r"(?![\w\u0600-\u06FF])",
                             re.IGNORECASE)
        if not pattern.search(sent):
            continue
        stem = pattern.sub("______", sent, count=1)
        if len(stem) > 300:
            cut = stem.rfind(" ", 0, 300)
            stem = stem[:cut if cut > 150 else 300] + " …"
        # distractors: other keywords of comparable length, not in the sentence
        pool = [w for w in keywords
                if w.lower() != term.lower() and not pattern.search(sent)
                and abs(len(w) - len(term)) <= 6 and w.lower() not in used_terms]
        if len(pool) < 3:
            pool = [w for w in keywords if w.lower() != term.lower()]
        distractors = rng.sample(pool, k=min(3, len(pool)))
        if len(distractors) < 3:
            continue
        options = [term] + distractors
        rng.shuffle(options)
        arabic = has_arabic(sent)
        quiz.append({
            "question": (AR_Q if arabic else EN_Q) + stem,
            "options": options,
            "answer": term,
            "answer_index": options.index(term),
            "source": f"{chunk.doc} — صفحة {chunk.page}" if arabic else f"{chunk.doc} — p.{chunk.page}",
        })
        used_terms.add(term.lower())
        used_sents.add(sent[:40])
    return quiz


def quiz_to_markdown(quiz: Sequence[Dict]) -> str:
    lines = []
    for i, q in enumerate(quiz, start=1):
        lines.append(f"**{i}. {q['question']}**")
        for j, opt in enumerate(q["options"]):
            mark = " ✅" if j == q["answer_index"] else ""
            lines.append(f"- {chr(65 + j)}. {opt}{mark}")
        lines.append(f"\n*الإجابة: {q['answer']} — المصدر: {q['source']}*\n")
    return "\n".join(lines)
