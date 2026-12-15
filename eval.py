"""
eval.py
Simple, honest retrieval evaluation over sample_docs.

Metric: retrieval hit rate = share of questions whose correct page appears in the
top-k retrieved chunks. Plus MRR (mean reciprocal rank of the first correct page).

Run:  python eval.py            (uses sample_docs/)
      python eval.py my_folder  (uses your own folder - edit QUESTIONS to match)
"""
from __future__ import annotations

import os
import sys
from typing import List, Tuple

from ingest import folder_pages
from rag import RagIndex, chunk_pages

# (question, expected document, expected page)
QUESTIONS: List[Tuple[str, str, int]] = [
    ("What is the out-of-bag error and how is it computed?", "lecture_01_ensemble_methods.pdf", 2),
    ("How does a random forest decorrelate its trees?", "lecture_01_ensemble_methods.pdf", 2),
    ("Why does bagging not help a linear regression model?", "lecture_01_ensemble_methods.pdf", 2),
    ("What does the learning rate do in gradient boosting?", "lecture_01_ensemble_methods.pdf", 3),
    ("Which metric should I report when the classes are imbalanced?", "lecture_01_ensemble_methods.pdf", 4),
    ("What is the bias-variance decomposition of expected squared error?", "lecture_01_ensemble_methods.pdf", 1),
    ("What is the difference between bagging and boosting?", "lecture_01_ensemble_methods.pdf", 3),
    ("إيه خطوات حساب PCA عمليًا؟", "lecture_02_pca_arabic.pdf", 2),
    ("ليه لازم نوحّد المقاييس قبل ما نطبق PCA؟", "lecture_02_pca_arabic.pdf", 2),
    ("إيه الفرق بين LLE و PCA في المنطويات غير الخطية؟", "lecture_02_pca_arabic.pdf", 3),
    ("ليه LLE مش سهل يطبق على بيانات جديدة؟", "lecture_02_pca_arabic.pdf", 3),
    ("امتى نستخدم PCA في التصور وضغط البيانات؟", "lecture_02_pca_arabic.pdf", 3),
]


def main() -> None:
    folder = sys.argv[1] if len(sys.argv) > 1 else "sample_docs"
    pages = folder_pages(folder)
    index = RagIndex(chunk_pages(pages)).build()
    print(f"indexed {index.n_pages} pages / {index.n_chunks} chunks from {folder}\n")

    for k in (1, 3, 4):
        hits, rr = 0, 0.0
        for q, doc, page in QUESTIONS:
            found = index.search(q, k=k)
            rank = next((i + 1 for i, h in enumerate(found)
                         if h.chunk.doc == doc and h.chunk.page == page), None)
            hits += int(rank is not None)
            rr += (1.0 / rank) if rank else 0.0
        print(f"hit@{k} = {hits}/{len(QUESTIONS)} = {hits / len(QUESTIONS):.0%}   "
              f"MRR@{k} = {rr / len(QUESTIONS):.3f}")

    print("\nper-question detail (top-1 page):")
    for q, doc, page in QUESTIONS:
        top = index.search(q, k=1)
        got = f"{top[0].chunk.doc} p{top[0].chunk.page}" if top else "-"
        ok = "OK  " if top and top[0].chunk.doc == doc and top[0].chunk.page == page else "MISS"
        print(f"  [{ok}] expected {doc} p{page} | got {got} | {q}")


if __name__ == "__main__":
    main()
