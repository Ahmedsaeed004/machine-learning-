"""
rerank.py
Gradient Boosting re-ranker for the retrieval stage.

The retriever (rag.RagIndex) orders chunks by hybrid TF-IDF cosine. That ordering
is fast and decent, but it is purely lexical: it cannot tell that a question asking
for "خطوات" should prefer the chunk that contains a step list, or that a question
about "الفرق بين" should prefer the comparison section.

This module trains a GradientBoostingClassifier on labelled queries over the
lecture decks and re-orders the candidate chunks with its probability. If the
model file is missing or anything fails, retrieval silently keeps the TF-IDF
order — the app never depends on it.

Usage
-----
    python rerank.py train     # build the dataset, fit, print metrics, save model
    python rerank.py eval      # metrics of the saved model vs the TF-IDF baseline

Files written: models/reranker.joblib, models/reranker_features.json
"""
from __future__ import annotations

import json
import os
import sys
from typing import Dict, List, Sequence, Tuple

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(HERE, "models")
MODEL_PATH = os.path.join(MODEL_DIR, "reranker.joblib")
FEATURES_PATH = os.path.join(MODEL_DIR, "reranker_features.json")

# --------------------------------------------------------------------------------------
# labelled queries: (question, document, page that holds the answer)
# --------------------------------------------------------------------------------------
LABELLED: List[Tuple[str, str, int]] = [
    # ---- ensemble deck, page 1: why ensembles work ----
    ("Why do ensembles of weak learners reduce error?", "lecture_01_ensemble_methods.pdf", 1),
    ("What is the bias-variance decomposition of expected squared error?", "lecture_01_ensemble_methods.pdf", 1),
    ("Why is a single decision tree called a high-variance estimator?", "lecture_01_ensemble_methods.pdf", 1),
    ("When does averaging many models actually help?", "lecture_01_ensemble_methods.pdf", 1),
    # ---- page 2: bagging / random forest / OOB ----
    ("What is the out-of-bag error and how is it computed?", "lecture_01_ensemble_methods.pdf", 2),
    ("How does a random forest decorrelate its trees?", "lecture_01_ensemble_methods.pdf", 2),
    ("Why does bagging not help a linear regression model?", "lecture_01_ensemble_methods.pdf", 2),
    ("What percentage of rows is left out of each bootstrap sample?", "lecture_01_ensemble_methods.pdf", 2),
    ("What is bagging and how does it work?", "lecture_01_ensemble_methods.pdf", 2),
    ("How is the out-of-bag estimate used for validation?", "lecture_01_ensemble_methods.pdf", 2),
    # ---- page 3: boosting ----
    ("How does AdaBoost assign weights to training examples?", "lecture_01_ensemble_methods.pdf", 3),
    ("What does the learning rate do in gradient boosting?", "lecture_01_ensemble_methods.pdf", 3),
    ("What is the difference between bagging and boosting?", "lecture_01_ensemble_methods.pdf", 3),
    ("What does each new tree in gradient boosting fit?", "lecture_01_ensemble_methods.pdf", 3),
    ("How does boosting fit its learners, sequentially or in parallel?", "lecture_01_ensemble_methods.pdf", 3),
    # ---- page 4: practical notes / limitations ----
    ("Which metric should I report when the classes are imbalanced?", "lecture_01_ensemble_methods.pdf", 4),
    ("Which gradient boosting libraries are recommended for tabular data?", "lecture_01_ensemble_methods.pdf", 4),
    ("What are the limitations of ensemble models?", "lecture_01_ensemble_methods.pdf", 4),
    ("Which cross-validation scheme should be used for evaluation?", "lecture_01_ensemble_methods.pdf", 4),
    # ---- PCA deck, page 1: why reduce dimensions ----
    ("ليه نقلل الأبعاد؟", "lecture_02_pca_arabic.pdf", 1),
    ("إيه هي لعنة الأبعاد؟", "lecture_02_pca_arabic.pdf", 1),
    ("إيه المشاكل اللي تقليل الأبعاد بيحلها؟", "lecture_02_pca_arabic.pdf", 1),
    ("ليه المسافات بين النقاط بتفقد معناها لما الأبعاد تكتر؟", "lecture_02_pca_arabic.pdf", 1),
    # ---- page 2: PCA mechanics ----
    ("إيه خطوات حساب PCA عمليًا؟", "lecture_02_pca_arabic.pdf", 2),
    ("ليه لازم نوحّد المقاييس قبل ما نطبق PCA؟", "lecture_02_pca_arabic.pdf", 2),
    ("إزاي بنحسب نسبة التباين المفسَّر للمكوّن الأول؟", "lecture_02_pca_arabic.pdf", 2),
    ("هل نحسب مصفوفة التغاير ولا SVD؟", "lecture_02_pca_arabic.pdf", 2),
    ("إيه فكرة PCA من الأساس؟", "lecture_02_pca_arabic.pdf", 2),
    ("إزاي بنختار عدد المكوّنات k؟", "lecture_02_pca_arabic.pdf", 2),
    # ---- page 3: LLE + comparison ----
    ("إيه فكرة LLE؟", "lecture_02_pca_arabic.pdf", 3),
    ("إزاي LLE بيحسب أوزان الجيران؟", "lecture_02_pca_arabic.pdf", 3),
    ("إيه الفرق بين LLE و PCA؟", "lecture_02_pca_arabic.pdf", 3),
    ("إيه حدود طريقة PCA؟", "lecture_02_pca_arabic.pdf", 3),
    ("إيه حدود طريقة LLE؟", "lecture_02_pca_arabic.pdf", 3),
    ("إمتى أختار PCA وإمتى أختار LLE؟", "lecture_02_pca_arabic.pdf", 3),
    ("إيه مثال السويسري رول؟", "lecture_02_pca_arabic.pdf", 3),
    ("What is the Swiss roll example about?", "lecture_02_pca_arabic.pdf", 3),
]

# question-intent vocabularies (same idea as the browser demo)
INTENT_WORDS = {
    "steps": ("خطوات", "خطوة", "إزاي", "ازاي", "كيف", "step", "how do", "how does", "process"),
    "diff": ("الفرق", "فرق", "مقارنة", "difference", "versus", " vs ", "compare"),
    "why": ("ليه", "ليش", "لماذا", "why", "إمتى", "امتى", "when", "حدود", "limits"),
    "what": ("إيه", "ايه", "ما هو", "ما هي", "what is", "what are", "يعني"),
}
MARKERS = {
    "steps": ("خطوات", "الخطوة", "أولًا", "اولا", "بعدها", "ثم", "نبدأ", "step", "first", "then"),
    "diff": ("الفرق", "مقارنة", "المقارنة", "difference", "versus", "comparison"),
    "why": ("لأن", "عشان", "بسبب", "لذلك", "حدود", "because", "therefore", "limitation"),
}


def _set_enabled(value: bool) -> None:
    """Toggle reranking for the module instance rag.py imports (which differs when
    this file is executed as __main__)."""
    global ENABLED
    ENABLED = value
    other = sys.modules.get("rerank")
    if other is None:
        try:
            import rerank as other  # noqa: F401
        except Exception:
            other = None
    if other is not None and other is not sys.modules.get("__main__"):
        other.ENABLED = value


def intent_of(query: str) -> str:
    q = query.lower()
    for name, words in INTENT_WORDS.items():
        if any(w in q for w in words):
            return name
    return "what"


def features_for(index, query: str, hits, n_chunks: int) -> Tuple[np.ndarray, List[Dict]]:
    """Feature matrix (one row per hit) + the metadata used for evaluation."""
    from rag import normalize, tokenize, has_arabic

    q_tokens = [t for t in tokenize(query) if t]
    q_set = set(q_tokens)
    idf_values = [index.idf(t) for t in q_set]
    idf_median = float(np.median(idf_values)) if idf_values else 0.0
    intent = intent_of(query)
    rows, meta = [], []
    for rank, hit in enumerate(hits):
        chunk = hit.chunk
        text = chunk.text or ""
        tokens = set(tokenize(text))
        cover = len(q_set & tokens) / max(1, len(q_set))
        rare = sum(1 for t in q_set if index.idf(t) >= idf_median and t in tokens)
        norm_text = normalize(text)
        intent_match = 1.0 if any(m in norm_text for m in MARKERS.get(intent, ())) else 0.0
        row = [
            float(hit.score),                       # tf-idf cosine from the retriever
            cover,                                   # share of query words present
            rare / max(1, len(q_set)),               # rare-term coverage
            intent_match,                            # chunk carries the intent's markers
            1.0 if intent == "steps" else 0.0,
            1.0 if intent == "diff" else 0.0,
            1.0 if intent == "why" else 0.0,
            1.0 - rank / max(1, n_chunks - 1),       # retriever position (1 = first)
            min(1.0, len(text) / 900.0),             # length
            1.0 if any(c.isdigit() for c in text) else 0.0,
            1.0 if any(m in norm_text for m in ("١", "٢", "٣", "1.", "2.", "3.", "-", "•")) else 0.0,
            1.0 if has_arabic(text) else 0.0,
        ]
        rows.append(row)
        meta.append({"rank": rank, "doc": chunk.doc, "page": chunk.page, "score": float(hit.score)})
    return np.asarray(rows, dtype=float), meta


FEATURE_NAMES = [
    "tfidf_score", "word_coverage", "rare_coverage", "intent_match",
    "intent_steps", "intent_diff", "intent_why", "retriever_position",
    "chunk_length", "has_digits", "has_list_marks", "is_arabic",
]


def build_dataset(index, labelled=LABELLED):
    from rag import chunk_pages  # noqa: F401  (kept for clarity of the pipeline)

    prev = ENABLED
    _set_enabled(False)      # the dataset must come from the raw retriever, not from itself
    n = index.n_chunks
    X, y, groups = [], [], []
    for qi, (q, doc, page) in enumerate(labelled):
        hits = index.search(q, k=n)
        feats, meta = features_for(index, q, hits, n)
        for row, m in zip(feats, meta):
            X.append(row)
            y.append(1 if (m["doc"] == doc and m["page"] == page) else 0)
            groups.append(qi)
    _set_enabled(prev)
    return np.asarray(X), np.asarray(y), np.asarray(groups)


def _metrics(index, labelled, model=None) -> Dict[str, float]:
    prev = ENABLED
    _set_enabled(False)      # always start from the raw retriever order
    hit1 = hit3 = 0
    rr = 0.0
    n = index.n_chunks
    for q, doc, page in labelled:
        hits = index.search(q, k=n)
        feats, meta = features_for(index, q, hits, n)
        if model is not None and len(meta):
            proba = model.predict_proba(feats)[:, 1]
            order = np.argsort(-proba)
            meta = [meta[i] for i in order]
        correct = [i for i, m in enumerate(meta) if m["doc"] == doc and m["page"] == page]
        if correct:
            r = correct[0] + 1
            rr += 1.0 / r
            if r == 1:
                hit1 += 1
            if r <= 3:
                hit3 += 1
    _set_enabled(prev)
    N = max(1, len(labelled))
    return {"hit@1": hit1 / N, "hit@3": hit3 / N, "MRR": rr / N, "n": len(labelled)}


def cross_validate(index=None, labelled=LABELLED, folds: int = 5, seed: int = 7) -> Dict[str, Dict[str, float]]:
    """Group k-fold by query: the model is scored only on queries it never saw."""
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.model_selection import GroupKFold

    if index is None:
        index = build_index()
    X, y, groups = build_dataset(index, labelled)
    n = index.n_chunks
    gkf = GroupKFold(n_splits=min(folds, len(labelled)))
    base_rows, rer_rows = [], []
    for tr, te in gkf.split(X, y, groups):
        model = GradientBoostingClassifier(n_estimators=160, learning_rate=0.07, max_depth=2,
                                           subsample=0.9, random_state=seed)
        model.fit(X[tr], y[tr])
        held = [labelled[g] for g in sorted(set(groups[te]))]
        base_rows.append(_metrics(index, held))
        rer_rows.append(_metrics(index, held, model=model))
    def agg(rows):
        return {k: float(np.mean([r[k] for r in rows])) for k in ("hit@1", "hit@3", "MRR")}
    return {"baseline": agg(base_rows), "reranked": agg(rer_rows)}


def train(index=None, labelled=LABELLED, seed: int = 7):
    from sklearn.ensemble import GradientBoostingClassifier

    if index is None:
        index = build_index()
    X, y, groups = build_dataset(index, labelled)
    model = GradientBoostingClassifier(
        n_estimators=160, learning_rate=0.07, max_depth=2,
        subsample=0.9, random_state=seed,
    )
    model.fit(X, y)
    os.makedirs(MODEL_DIR, exist_ok=True)
    import joblib
    joblib.dump(model, MODEL_PATH)
    with open(FEATURES_PATH, "w", encoding="utf-8") as fh:
        json.dump({"features": FEATURE_NAMES, "n_train_rows": int(len(y)),
                   "n_positive": int(y.sum()), "queries": len(labelled)}, fh, ensure_ascii=False, indent=2)
    return model


def load_model():
    if not os.path.exists(MODEL_PATH):
        return None
    try:
        import joblib
        return joblib.load(MODEL_PATH)
    except Exception:
        return None


ENABLED = True  # set False to measure the raw TF-IDF order
_ACTIVE = {"model": None, "checked": False}


def maybe_rerank(index, query: str, hits):
    """Called by RagIndex.search. Returns hits unchanged when no model is installed."""
    if not hits or not ENABLED:
        return hits
    if not _ACTIVE["checked"]:
        _ACTIVE["model"] = load_model()
        _ACTIVE["checked"] = True
    model = _ACTIVE["model"]
    if model is None:
        return hits
    try:
        feats, meta = features_for(index, query, hits, max(1, index.n_chunks))
        if not len(meta):
            return hits
        proba = model.predict_proba(feats)[:, 1]
        order = np.argsort(-proba)
        return [hits[i] for i in order]
    except Exception:
        return hits


def build_index():
    from ingest import folder_pages
    from rag import RagIndex, chunk_pages

    pages = folder_pages(os.path.join(HERE, "sample_docs"))
    return RagIndex(chunk_pages(pages)).build()


def main(argv: Sequence[str]) -> int:
    cmd = (argv[1] if len(argv) > 1 else "train").lower()
    index = build_index()
    if cmd == "train":
        before = _metrics(index, LABELLED)
        model = train(index)
        after = _metrics(index, LABELLED, model=model)
        print(f"chunks={index.n_chunks}  queries={len(LABELLED)}")
        print(f"baseline : hit@1={before['hit@1']:.0%}  hit@3={before['hit@3']:.0%}  MRR={before['MRR']:.3f}")
        print(f"reranked : hit@1={after['hit@1']:.0%}  hit@3={after['hit@3']:.0%}  MRR={after['MRR']:.3f}")
        print(f"delta    : hit@1={after['hit@1'] - before['hit@1']:+.0%}  "
              f"hit@3={after['hit@3'] - before['hit@3']:+.0%}  MRR={after['MRR'] - before['MRR']:+.3f}")
        print(f"saved    : {MODEL_PATH}")
        imp = sorted(zip(FEATURE_NAMES, model.feature_importances_), key=lambda t: -t[1])
        print("top features: " + ", ".join(f"{n}={v:.3f}" for n, v in imp[:6]))
        return 0
    if cmd == "cv":
        res = cross_validate(index)
        b, a = res["baseline"], res["reranked"]
        print(f"group {min(5, len(LABELLED))}-fold CV (queries held out)")
        print(f"baseline : hit@1={b['hit@1']:.0%}  hit@3={b['hit@3']:.0%}  MRR={b['MRR']:.3f}")
        print(f"reranked : hit@1={a['hit@1']:.0%}  hit@3={a['hit@3']:.0%}  MRR={a['MRR']:.3f}")
        print(f"delta    : hit@1={a['hit@1'] - b['hit@1']:+.0%}  hit@3={a['hit@3'] - b['hit@3']:+.0%}  MRR={a['MRR'] - b['MRR']:+.3f}")
        return 0
    if cmd == "eval":
        model = load_model()
        if model is None:
            print("no model saved; run: python rerank.py train")
            return 1
        before = _metrics(index, LABELLED)
        after = _metrics(index, LABELLED, model=model)
        print(f"baseline : hit@1={before['hit@1']:.0%}  hit@3={before['hit@3']:.0%}  MRR={before['MRR']:.3f}")
        print(f"reranked : hit@1={after['hit@1']:.0%}  hit@3={after['hit@3']:.0%}  MRR={after['MRR']:.3f}")
        return 0
    print("usage: python rerank.py [train|eval]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
