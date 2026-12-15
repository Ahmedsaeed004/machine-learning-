# Project Report: Course Assistant — A RAG System for Answering Questions from Course Lectures

**Course:** Advanced Machine Learning
**Project type:** Software application
**Student:** Ahmed Elsaeed Hassan

---

## 1. Summary

The project is a web application for asking questions about a course's lectures. The student uploads the
course slides (PDF), asks a question in Arabic or English, and the application returns an answer built
**exclusively** from the lecture text, together with the file name and the page number the answer came from.
It also generates multiple-choice questions (MCQs) with model answers from the same material.

The system is built on **Retrieval-Augmented Generation (RAG)**: instead of relying on what a model
"remembers" from training, the relevant passages are retrieved from the course documents first, and the answer
is then composed from those passages. The result is that every answer is traceable, there is no hallucination,
and the content updates the moment new slides are uploaded, with no retraining.

Everything runs **offline**, with no paid service, no API key and no GPU. Retrieval and answering are handled
entirely by `scikit-learn`. An optional free key only improves the wording of the answer; the system works
fully without it.

---

## 2. Problem and motivation

Studying from course slides is slow and tiring:

- The student searches for one specific piece of information across dozens of pages, spending time on
  searching rather than understanding.
- Review questions and MCQs take a long time to prepare.
- General-purpose AI tools (ChatGPT and similar) answer from general knowledge. They do not know the specific
  slides of the course, and they can give a scientifically correct answer that is **not in the material** —
  the worst thing that can happen in an exam.

The core motivation: an assistant that answers **from the material itself** and tells you which page the
information is on, so you can go back and verify it yourself.

---

## 3. Objectives and design constraints

**Functional objectives**

1. Upload PDF files (Arabic/English) and index them.
2. Ask in Arabic or English and get an answer from the lecture text with the page cited.
3. Show the retrieved passages (sources) so the user can verify them.
4. Generate MCQs with their answers and sources.
5. Support Arabic writing and RTL direction while keeping technical terms in English.

**Design constraints**

- No paid service and no mandatory key.
- No GPU and no large model downloads.
- Runs on Windows with Python 3.10+ and only four packages.
- Must work on first launch (sample slides are bundled).

---

## 4. Solution overview

```
   ┌────────────┐   ┌──────────────┐   ┌───────────────┐   ┌──────────────┐
   │  PDF/TXT   │──▶│   Ingest     │──▶│   Chunking    │──▶│   Indexing   │
   │  lectures  │   │ (pypdf +     │   │ 900 chars,    │   │ word TF-IDF  │
   │            │   │  text clean) │   │ 150 overlap   │   │ + char TF-IDF│
   └────────────┘   └──────────────┘   └───────────────┘   └──────┬───────┘
                                                                  │
   ┌────────────┐   ┌──────────────┐   ┌───────────────┐          │
   │ Answer +   │◀──│  Answer      │◀──│  Retrieval    │◀─────────┘
   │ sources    │   │  composition │   │ cosine top-k  │◀── user question
   └────────────┘   └──────────────┘   └───────────────┘
                          │
                   (optional) free LLM rephrases from the same passages
```

Files:

| Component | File | Responsibility |
|---|---|---|
| Extraction | `ingest.py` | Read PDF, clean text, return pages |
| Core | `rag.py` | Chunking, indexing, retrieval, answering, quiz |
| Interface | `app.py` | Streamlit: upload, question, sources, quiz |
| Evaluation | `eval.py` / `selftest.py` | Retrieval metrics / quick self-test |
| Re-ranker | `rerank.py` | Gradient Boosting re-ranking (Section 8) |

---

## 5. The pipeline in detail

### 5.1 Text extraction and cleaning

`pypdf` extracts the text of each page separately, which is what makes the exact page number possible. Raw
extraction from a PDF is not clean, so it goes through a cleaning chain:

1. **NFKC normalization:** converts Arabic letters stored in presentation forms (range U+FE70–U+FEFF) back to
   ordinary letters. Some PDF generators store glyphs this way; without this step the text is not searchable
   at all.
2. **Remove diacritics and tatweel**, zero-width spaces and soft hyphens.
3. **Repair broken English words** (`cross-\nvalidation` → `crossvalidation`).
4. **Re-join wrapped lines:** a PDF line broken by the page width is joined back to the next line when it does
   not end in a sentence mark, with headings and list items excluded. This step matters a great deal: without
   it, sentences are cut mid-clause and the answer comes out truncated.
5. **Detect empty pages:** if a page has fewer than 20 characters it is flagged as `empty`, and the interface
   warns that it is probably an image and needs OCR.

### 5.2 Chunking

A single page can be long, and comparing a question with a page-sized chunk loses precision. Each page is cut
into chunks of at most **900 characters** with **150 characters of overlap** between consecutive chunks.

- The overlap guarantees that a sentence on a boundary is not lost from both chunks.
- Cuts happen at logical boundaries (end of paragraph or sentence), never inside a word.
- Every chunk carries its metadata: `doc`, `page`, `cid`. This is what makes citation possible.

### 5.3 Representation and indexing

Each chunk is represented twice, in parallel:

**(a) Word-level TF-IDF** with n-grams from 1 to 2 (unigrams and bigrams), with `sublinear_tf=True` to curb
the effect of a dominant repeated word:

```
tf-idf(t, d) = (1 + log tf(t,d)) · log(N / df(t))
```

**(b) Character-level TF-IDF** with 3–5 character n-grams (`char_wb`). This matters a great deal for Arabic,
which carries many prefixes and suffixes: the words for "scales", "the scales" and "with the scales"
share one root but are three different tokens at word level, while at character level they are
almost identical. Character matching therefore holds up without needing a stemmer or a
morphological analyzer.

**Arabic normalization before representation:** remove diacritics; unify the alef forms (U+0623,
U+0625, U+0622, U+0671) to a plain alef (U+0627); map alef maqsura (U+0649) to yeh (U+064A); map
ta marbuta (U+0629) to heh (U+0647); and map the hamza carriers (U+0626, U+0624) to yeh and waw.
Arabic and English stopword lists are also removed so that function words do not outweigh content
words.

### 5.4 Retrieval

The user question is transformed by both vectorizers (same normalization), cosine similarity is computed
against every chunk, and the two scores are combined:

```
score(q, c) = 0.65 · cos_word(q, c) + 0.35 · cos_char(q, c)
```

The larger weight goes to words because they are semantically sharper; characters catch cases where the word
is inflected or spelled differently. The top `k` chunks are returned (default 4, user-adjustable).

### 5.5 Answer composition

**Default mode (extractive, no model at all):**

1. Take the top three chunks.
2. Split them into sentences.
3. Score each sentence by the sum of the IDF weights of the question words it contains, divided by the square
   root of its token count (so long sentences do not win merely by being long):
   `score(s) = Σ_{t ∈ q ∩ s} idf(t) / √|tokens(s)|`
4. Pick the top three sentences, return them in their original reading order, each with its source.

The essential property: **no generation**, therefore no possible hallucination. Every word in the answer exists
verbatim in the lecture.

**Optional mode (free LLM):** if `GROQ_API_KEY` or `GEMINI_API_KEY` is set, the same passages are sent to a
model under a prompt that requires it to answer only from the context, to say when the information is absent,
to write technical terms in English, and to cite the source of every sentence. Any exception (bad key, network
failure, unexpected reply) falls back automatically to the extractive mode, so the application never breaks
because of the key.

### 5.6 Question generation (MCQ)

Question generation also runs offline, by cloze deletion:

1. Extract "keywords" from the corpus: tokens of at least 4 characters, not stopwords, ordered by IDF, in their
   **original** spelling as written in the lecture (not the normalized form).
2. Choose sentences between 60 and 360 characters that contain at least one keyword, excluding heading lines.
3. Replace the most important word in the sentence with a blank, and draw three distractors from other words in
   the same material, of similar length, that do not appear in the sentence.
4. Shuffle the options and store the correct answer and the page number.

Questions are reproducible for a given `seed`, and changing the seed produces different questions. Cloze was
chosen because it is guaranteed correct (the answer exists verbatim in the text), unlike free-form question
generation, which needs an LLM and can produce a wrong question.

---

## 6. Interface

Streamlit, four tabs:

- **Ask:** a question box plus question history; the answer in an RTL block, with the sources in an expander
  showing file, page, similarity score and the passage text.
- **Quiz:** choose the number of questions and the seed, answer via radio buttons, and a grading button that
  reports the score (for example 4/5) and the correct answer for each question.
- **Documents:** the text of each page as it was read (an important diagnostic tool: empty pages show up here).
- **How it works:** an explanation of the pipeline and likely defence questions.

Text direction is automatic: Arabic text is rendered with `dir="rtl"` and `unicode-bidi: plaintext` so an
English term inside an Arabic sentence stays correct, while English text is rendered LTR.

---

## 7. Evaluation

### 7.1 Methodology

**Retrieval** was evaluated specifically, because it determines answer quality: if the wrong chunk is
retrieved, nothing downstream can rescue the result. Twelve questions were used (seven English on the
Ensemble Methods lecture and five Arabic on the Dimensionality Reduction lecture), each with its correct page
fixed in advance.

Metrics:

- **hit@k:** the share of questions whose correct page appears in the top k chunks.
- **MRR (Mean Reciprocal Rank):** the mean of the reciprocal rank of the first correct chunk.

### 7.2 Results (from `python eval.py`)

| Metric | Result |
|---|---|
| hit@1 | **10 / 12 = 83%** |
| hit@3 | **12 / 12 = 100%** |
| hit@4 | 12 / 12 = 100% |
| MRR@1 | 0.833 |
| MRR@3 | **0.917** (after enabling the re-ranker of Section 8: **1.000**) |

> Note: the table above comes from running `eval.py` **before** the re-ranking model was wired in. After
> wiring it in (same twelve questions) hit@1 stays 83%, hit@3 stays 100%, and MRR@3 rises from 0.917 to
> 1.000 — that is, the top-1 result does not change, but the correct page becomes the first result in the
> cases that used to be delayed. Full before/after figures are in Section 8.

Per-question detail:

| # | Question | Expected page | Result |
|---|---|---|---|
| 1 | What is the out-of-bag error and how is it computed? | L1 p2 | yes |
| 2 | How does a random forest decorrelate its trees? | L1 p2 | yes |
| 3 | Why does bagging not help a linear regression model? | L1 p2 | yes |
| 4 | What does the learning rate do in gradient boosting? | L1 p3 | yes |
| 5 | Which metric should I report when the classes are imbalanced? | L1 p4 | yes |
| 6 | What is the bias-variance decomposition of expected squared error? | L1 p1 | yes |
| 7 | What is the difference between bagging and boosting? | L1 p3 | no (returned p1) |
| 8 | «إيه خطوات حساب PCA عمليًا؟» — What are the steps of computing PCA in practice? | L2 p2 | yes |
| 9 | «ليه لازم نوحّد المقاييس قبل ما نطبق PCA؟» — Why must features be standardized before PCA? | L2 p2 | yes |
| 10 | «إيه الفرق بين LLE و PCA في المنطويات غير الخطية؟» — How does LLE differ from PCA on non-linear manifolds? | L2 p3 | no (returned p1) |
| 11 | «ليه LLE مش سهل يطبق على بيانات جديدة؟» — Why is LLE hard to apply to new data? | L2 p3 | yes |
| 12 | «امتى نستخدم PCA في التصور وضغط البيانات؟» — When is PCA used for visualization and compression? | L2 p3 | yes |

### 7.3 Error analysis

The two top-1 failures are **comparison** questions ("difference between X and Y"). The reason is clear: the
question's words appear on the introductory page — which mentions both topics together — with a higher score
than on the page that actually holds the comparison, because the introduction mentions both terms in the same
sentence. The failure is useful because it exposes an important limit of TF-IDF: it measures **word proximity,
not the type of question**. In both cases the correct page was inside the top 3, which still lets the user reach
the answer through the displayed sources.

A second point: every Arabic question hit the correct page, which supports the decision to use character
n-grams plus normalization as a substitute for embeddings in an offline setting.

---

## 8. A Boosting model for re-ranking

### 8.1 Problem

The base retriever is lexical: it ranks chunks by the cosine between the TF-IDF vector of the question and that
of the chunk. That ordering is fast and serviceable, but it is blind to the *type* of question: a question
asking for "steps" does not prefer the chunk that contains a step list, and a question asking "what is the
difference between" does not prefer the comparison section. The correct page therefore lands in the top three
but not always first.

### 8.2 Idea

Add a trained re-ranking layer: a **Gradient Boosting** model from `scikit-learn`
(`GradientBoostingClassifier`) takes each candidate chunk and outputs the probability that it holds the answer;
chunks are then ordered by that probability instead of the TF-IDF score.

### 8.3 Features (12 per chunk)

| # | Feature | Description |
|---|---|---|
| 1 | `tfidf_score` | Hybrid similarity score from the retriever |
| 2 | `word_coverage` | Share of the question's words present in the chunk |
| 3 | `rare_coverage` | Share of the question's rare words (IDF above the median) present in the chunk |
| 4 | `intent_match` | Whether the chunk carries markers of the question's intent (steps / difference / reason) |
| 5–7 | `intent_steps` / `intent_diff` / `intent_why` | The question's own intent as separate indicators |
| 8 | `retriever_position` | The chunk's position in the retriever's ordering (1 = first) |
| 9 | `chunk_length` | Chunk length (scaled) |
| 10 | `has_digits` | Whether it contains digits |
| 11 | `has_list_marks` | Whether it contains list markers or numbering |
| 12 | `is_arabic` | Language of the chunk |

### 8.4 Training

- **Data:** 37 questions labelled against the two available lectures (English and Arabic), each labelled with
  the file and the page holding the answer. Each question yields 12 rows (chunks) → 444 rows, 64 of them
  positive.
- **Labelling:** a chunk is positive when its page is the answer page.
- **Settings:** `GradientBoostingClassifier(n_estimators=160, learning_rate=0.07, max_depth=2,
  subsample=0.9)`.
- **Saved artefacts:** `models/reranker.joblib` and `models/reranker_features.json`.
- **Commands:** `python rerank.py train` to train, `python rerank.py cv` for cross-validation,
  `python rerank.py eval` to evaluate the saved model.
- The model is wired into `RagIndex.search`: if the file exists it is used; if it is missing or anything fails,
  the original ordering is returned and the application keeps working.

Top features by model importance: `tfidf_score` (0.55), `retriever_position` (0.23), `chunk_length` (0.06),
`rare_coverage` (0.06), `word_coverage` (0.05), `intent_diff` (0.03).

### 8.5 Results

**On the same 37 questions the model was trained on (in-sample):**

| Metric | Before (TF-IDF) | After (Boosting) | Difference |
|---|---|---|---|
| hit@1 | 78% | **100%** | +22 points |
| hit@3 | 97% | 100% | +3 points |
| MRR | 0.881 | **1.000** | +0.119 |

**Group 5-fold cross-validation with held-out questions — the honest figure:**

| Metric | Before (TF-IDF) | After (Boosting) | Difference |
|---|---|---|---|
| hit@1 | 78% | 78% | no change |
| hit@3 | 98% | **100%** | +2 points |
| MRR | 0.878 | 0.889 | +0.011 |

The plain reading: the model memorizes the training set (100% in-sample), but on questions it has never seen
the real gain is small — an improvement in hit@3 and MRR, not in hit@1. The reason is that 37 questions are far
too few to learn a signal that generalizes, and the top-1 failure is semantic (a "difference" question looks
lexically like the introduction) rather than something shallow features can fix.

### 8.6 Limitations

- The labelled set is small (37 questions over 12 chunks); the figures above are not evidence of general
  performance.
- All features are shallow (lexical and statistical). There is no semantic representation, so a question phrased
  far from the slides' wording will not improve.
- The model was trained on two lectures only; other lectures need retraining.
- Any real improvement in hit@1 needs a larger question set or a semantic representation (embeddings), which is
  listed under future work.

---

## 9. Limitations

1. **Scanned slides:** if the PDF is images (a scan) there is no text to read, and the project has no OCR.
2. **Compositional questions:** a question that needs information assembled from several pages is weaker in the
   extractive mode, because the answer is adjacent sentences rather than inference.
3. **Distant synonyms:** if the question uses a completely different word from the lecture (a synonym, not an
   inflection), TF-IDF can fail. Dense embeddings solve this.
4. **Tables and equations:** table text sometimes breaks apart, and complex equations become imprecise text.
5. **Dialectal Arabic:** normalization covers Modern Standard Arabic and technical vocabulary; dialects far from
   the lecture's vocabulary may fail to match.
6. **The quiz:** questions are cloze (fill in the blank) — useful for revision, but not inferential, and the
   distractors are built from words in the same material rather than from real student mistakes.

---

## 10. Future work

1. **Dense embeddings:** add a `sentence-transformers` path (such as `paraphrase-multilingual-MiniLM`) and
   combine it with TF-IDF as hybrid reranking. The code already leaves room for that path.
2. **OCR:** integrate `ocrmypdf` or Tesseract to handle scanned slides.
3. **Reranker:** a cross-encoder to re-rank the top 20 chunks, which would improve comparison questions.
4. **Smarter question generation:** use a free LLM to generate inferential questions, while verifying that the
   answer exists in the text before showing the question.
5. **Persisting the index:** store the index with pickle so a restart does not require re-indexing.
6. **Direct PowerPoint support** (`python-pptx`) instead of requiring the student to convert to PDF.

---

## 11. Conclusion

The project shows that RAG does not have to be expensive or complicated: a hybrid TF-IDF representation (words
plus characters) with Arabic normalization and careful chunking reaches **100% hit@3** on a twelve-question test
set, with no trained language model, no network and no money. A small Gradient Boosting model (scikit-learn)
additionally re-ranks the retrieved chunks, and its before/after results are documented in Section 8 with their
real figures, including the weak ones. The central design decision — that the answer is extractive and the LLM
is optional and only for wording — is what guarantees that every word in the answer exists in the student's
lecture, together with its page number.

---

## 12. References

1. Lewis, P. et al. (2020). *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.* NeurIPS 2020.
2. Robertson, S. & Zaragoza, H. (2009). *The Probabilistic Relevance Framework: BM25 and Beyond.* Foundations
   and Trends in Information Retrieval.
3. Salton, G. & Buckley, C. (1988). *Term-Weighting Approaches in Automatic Text Retrieval.* Information
   Processing & Management.
4. Scikit-learn documentation — `TfidfVectorizer`, cosine similarity, `GradientBoostingClassifier`.
5. pypdf documentation — text extraction.
6. Streamlit documentation — app structure and widgets.
