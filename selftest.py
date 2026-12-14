"""
selftest.py
Non-interactive end-to-end check of the RAG engine (no UI needed).

Run:  python selftest.py
"""
from __future__ import annotations

from ingest import folder_pages
from rag import RagIndex, answer_question, build_quiz, chunk_pages

QUESTIONS = [
    "What is out-of-bag error?",
    "إيه الفرق بين bagging و boosting؟",
    "ليه لازم نوحّد المقاييس قبل PCA؟",
]


def main() -> int:
    pages = folder_pages("sample_docs")
    assert pages, "no pages found in sample_docs/"
    index = RagIndex(chunk_pages(pages)).build()
    assert index.built, "index failed to build"
    print(f"OK  index: {index.n_pages} pages, {index.n_chunks} chunks, "
          f"{len(index.docs)} docs, {len(index.word_vec.vocabulary_)} terms\n")

    for q in QUESTIONS:
        res = answer_question(index, q, top_k=4)
        assert res["answer"].strip(), "empty answer"
        assert res["sources"], "no sources"
        print(f"Q: {q}")
        print(f"A: {res['answer'][:400]}")
        print(f"   engine={res['engine']} best={res['best_score']} "
              f"src={res['sources'][0]['doc']} p{res['sources'][0]['page']}\n")

    quiz = build_quiz(index, n=5, seed=0)
    assert len(quiz) == 5, f"expected 5 questions, got {len(quiz)}"
    print("QUIZ:")
    for i, q in enumerate(quiz, 1):
        print(f"{i}. {q['question'][:110]}")
        print(f"   options: {q['options']}  answer={q['answer']}  ({q['source']})")
    print("\nSELFTEST PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
