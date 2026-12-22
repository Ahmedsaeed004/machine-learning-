# Course Assistant (RAG) — Advanced Machine Learning project

A local web app that turns lecture slides into a study assistant. Upload the PDFs of a course, ask a question in Arabic or English, and get an answer taken from the slides with the file and page it came from. It also generates multiple-choice quizzes from the same material.

Built as the Advanced Machine Learning course project. It runs offline: no paid API, no API key, no GPU.

**Live demo:** https://ahmedsaeed004.github.io/machine-learning-/
The GitHub Pages version is a static copy that runs a simplified index in the browser so the app can be tried without installing anything. The full Python version (upload any PDF, build the index, the trained reranker) runs locally with `run.bat` or `run.sh`.

![Answer with sources](screenshots/02-answer-english.png)

| Sources under an answer | Quiz, graded |
|---|---|
| ![sources](screenshots/04-sources.png) | ![quiz](screenshots/06-quiz-graded.png) |

| Arabic question (RTL) | How it works tab |
|---|---|
| ![arabic](screenshots/03-answer-arabic.png) | ![how it works](screenshots/08-how-it-works.png) |

## Quick start (Windows)

1. Unzip the folder anywhere, for example `C:\ml-course-assistant`.
2. Double-click `run.bat`.
3. The first run builds a virtual environment and takes a minute or two; after that the browser opens on `http://localhost:8501`.

The sample lectures in `sample_docs/` are indexed automatically, so the app works from the first second.

Manual start on any OS:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Requires Python 3.10 or newer. Nothing else.

## How it works

```
PDF ──pypdf──> text per page ──clean──> chunks (~900 chars, 150 overlap)
       │                                     │
       │                                     ├── TF-IDF words (1–2 grams)
       │                                     └── TF-IDF characters (3–5 n-grams)
       │                                               │
question ──same transform──> cosine similarity ──> top k chunks ──> answer + sources
                                                              │
                                              (optional) free LLM rewrites the answer
```

- **Arabic normalisation** strips diacritics and tatweel and unifies alef, ya and ta-marbuta forms, so `مقاييس` and `المقاييس` meet.
- **Why TF-IDF instead of embeddings:** it needs no model download, no network and no GPU, it is fast, and the numbers hold up (see the evaluation below). Character n-grams cover Arabic morphology.
- **Answers are extractive by default:** sentences are selected from the lecture and weighted by the question's IDF, so nothing is invented and every sentence keeps its page number.
- **Optional LLM mode:** the same chunks go to a free model (Groq or Gemini) with instructions to answer only from the context; any failure falls back to the extractive mode.

### Retrieval evaluation (`python eval.py`)

| Metric | Result |
|---|---|
| hit@1 | 10/12 = 83% |
| hit@3 | 12/12 = 100% |
| MRR@3 | 0.917 |

### Boosting reranker

`rerank.py` trains a scikit-learn Gradient Boosting model that reorders the retrieved chunks, on 37 labelled questions from the two sample lectures. It loads automatically from `models/reranker.joblib`.

```bash
python rerank.py train   # train, save the model, print before/after
python rerank.py cv      # 5-fold cross validation (the honest number)
python rerank.py eval    # evaluate the saved model
```

| Setting | hit@1 | hit@3 | MRR |
|---|---|---|---|
| In-sample, before rerank | 78% | 98% | 0.878 |
| In-sample, after rerank | 100% | 100% | 0.889 |
| Cross-validated, after rerank | unchanged | 100% | 0.889 |

The reranker lifts hit@3 and MRR and does not change cross-validated hit@1; the full discussion, including why, is section 8 of `report.md`.

## Project files

| File | Purpose |
|---|---|
| `app.py` | Streamlit interface: upload, ask, quiz, sources |
| `ingest.py` | PDF reading with `pypdf` and text cleaning |
| `rag.py` | chunking, hybrid TF-IDF index, retrieval, answer composition, quiz generation |
| `rerank.py` | Gradient Boosting reranker: training, cross validation, evaluation |
| `eval.py` | retrieval evaluation on 12 questions (hit@k, MRR) |
| `selftest.py` | headless smoke test: index, ask three questions, generate a quiz |
| `sample_docs/` | two sample lectures, one English and one Arabic |
| `report.pdf`, `report_en.md` | project report, English, 10 pages |
| `report_ar.pdf`, `README.ar.md` | Arabic versions |
| `screenshots/` | interface screenshots |
| `run.bat`, `run.sh` | one-click start |

## Limitations

- Scanned or photographed slides are not indexed: there is no OCR. Run them through OCR first (`ocrmypdf`, Acrobat, or print to PDF from PowerPoint).
- Questions that need information combined across several pages are weaker in extractive mode.
- Distant synonyms can miss; dense embeddings would fix that at the cost of offline simplicity.

## Arabic

النسخة العربية من هذا الملف: [README.ar.md](README.ar.md)
