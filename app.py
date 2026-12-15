"""
app.py
واجهة Streamlit لمساعد المادة (RAG).

شغّله بـ:  streamlit run app.py
"""
from __future__ import annotations

import html
import os
import re

import streamlit as st

from ingest import extract_pages_from_bytes, folder_pages
from rag import (
    RagIndex,
    answer_question,
    build_quiz,
    chunk_pages,
    has_arabic,
    llm_available,
)

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_DIR = os.path.join(HERE, "sample_docs")


def _load_dotenv() -> None:
    """Read optional KEY=VALUE lines from a .env file next to app.py."""
    path = os.path.join(HERE, ".env")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))
    except Exception:
        pass


_load_dotenv()

st.set_page_config(page_title="مساعد المادة — RAG", page_icon="📚", layout="wide")

st.markdown(
    """
    <style>
      html, body, [class*="css"] { font-family: "Segoe UI", Tahoma, "Noto Sans Arabic", sans-serif; }
      .answer-box {
        background: #f7f8fa; border: 1px solid #e4e6eb; border-radius: 14px;
        padding: 16px 20px; margin: 6px 0 12px 0; line-height: 1.95; font-size: 1.03rem;
      }
      .rtl { direction: rtl; unicode-bidi: plaintext; text-align: right; }
      .ltr { direction: ltr; unicode-bidi: plaintext; text-align: left; }
      .src { color: #5a6472; font-size: 0.85rem; }
      .q-box { border-right: 4px solid #2f6fed; padding-right: 10px; margin-bottom: 4px; }
      code, pre { direction: ltr; }
      div[data-testid="stExpander"] summary p { font-size: 0.92rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


# ----------------------------------------------------------------------------- helpers
def fmt(text: str) -> str:
    """Escape user/document text, keep **bold** and line breaks."""
    t = html.escape(text or "")
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    return t.replace("\n", "<br>")


def show(text: str, extra_class: str = "") -> None:
    cls = "rtl" if has_arabic(text) else "ltr"
    st.markdown(f'<div class="answer-box {cls} {extra_class}">{fmt(text)}</div>',
                unsafe_allow_html=True)


def build_from_pages(pages, label: str) -> None:
    chunks = chunk_pages(pages)
    index = RagIndex(chunks).build()
    st.session_state["index"] = index
    st.session_state["pages"] = pages
    st.session_state["label"] = label
    st.session_state["chat"] = []
    st.session_state["quiz"] = None


for key, default in (("index", None), ("pages", []), ("chat", []), ("quiz", None),
                     ("label", ""), ("autoload_tried", False)):
    st.session_state.setdefault(key, default)

# أول تشغيل: حمّل السلايدات التجريبية تلقائيًا عشان البرنامج يشتغل من غير أي حاجة
if st.session_state["index"] is None and not st.session_state["autoload_tried"]:
    st.session_state["autoload_tried"] = True
    sample_pages = folder_pages(SAMPLE_DIR)
    if sample_pages:
        build_from_pages(sample_pages, "السلايدات التجريبية (sample_docs)")


# ------------------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown("### 📚 مساعد المادة")
    st.caption("ارفع محاضراتك، اسأل، وطلّع أسئلة — كله من المستندات اللي انت رفعتها.")

    uploaded = st.file_uploader(
        "ارفع محاضراتك (PDF أو TXT)",
        type=["pdf", "txt", "md"],
        accept_multiple_files=True,
        help="PDF نصّي. لو السلايدات صور/سكان، لازم OCR الأول.",
    )
    col_a, col_b = st.columns(2)
    with col_a:
        do_build = st.button("ابني الفهرس", type="primary", use_container_width=True)
    with col_b:
        do_clear = st.button("امسح", use_container_width=True)

    if do_build:
        if not uploaded:
            st.warning("ارفع ملف الأول.")
        else:
            pages, skipped = [], []
            for f in uploaded:
                try:
                    pages.extend(extract_pages_from_bytes(f.name, f.getvalue()))
                except Exception as exc:
                    skipped.append(f"{f.name}: {exc}")
            empty = [p for p in pages if p.get("empty")]
            build_from_pages(pages, ", ".join(f.name for f in uploaded))
            st.success(f"تم بناء الفهرس من {len(pages)} صفحة.")
            if empty:
                st.info(f"{len(empty)} صفحة فاضية (غالبًا صور/سكان ومحتاجة OCR).")
            for s in skipped:
                st.error(s)

    if do_clear:
        for k in ("index", "pages", "chat", "quiz", "label"):
            st.session_state[k] = None if k in ("index", "quiz") else ([] if k == "chat" else "")
        st.session_state["autoload_tried"] = True
        st.rerun()

    st.divider()
    top_k = st.slider("عدد المقاطع المسترجَعة (top-k)", 2, 8, 4)
    use_llm = st.checkbox("استخدم LLM لو فيه مفتاح", value=True,
                          help="من غير مفتاح، الإجابة بتتكوّن من نصوص المحاضرة نفسها (extractive).")

    idx = st.session_state["index"]
    st.divider()
    if idx is not None and idx.built:
        st.metric("الصفحات", idx.n_pages)
        st.metric("المقاطع (chunks)", idx.n_chunks)
        st.caption(f"المصدر: {st.session_state['label']}")
    engine = llm_available()
    st.caption("وضع الإجابة: " + ("LLM + استرجاع" if engine and use_llm else "offline (استرجاع فقط)"))
    with st.expander("إزاي أفعّل LLM مجاني (اختياري)"):
        st.markdown(
            "البرنامج شغال ١٠٠٪ من غير مفتاح. لو عايز إجابة مصاغة أحسن:\n\n"
            "1. اعمل مفتاح مجاني من console.groq.com (أو aistudio.google.com).\n"
            "2. في ويندوز: `set GROQ_API_KEY=...` قبل تشغيل streamlit.\n"
            "3. أو حط المفتاح في ملف `.env` جنب `app.py`:\n"
            "```\nGROQ_API_KEY=...\n```\n"
            "لو المفتاح غلط أو الشبكة وقعت، البرنامج بيرجع لوضع الاسترجاع تلقائيًا."
        )


index: RagIndex | None = st.session_state["index"]

st.markdown("## مساعد المادة — اسأل من محاضراتك")
if index is None or not index.built:
    st.info("ارفع ملف PDF من الشريط الجانبي واضغط **ابني الفهرس**.")
    st.stop()

tab_ask, tab_quiz, tab_docs, tab_how = st.tabs(
    ["💬 اسأل", "📝 كويز", "📄 المستندات", "🧠 إزاي بيشتغل"]
)

# --------------------------------------------------------------------------------- ask
with tab_ask:
    with st.form("ask_form", clear_on_submit=True):
        c1, c2 = st.columns([5, 1])
        question = c1.text_input("سؤالك (عربي أو إنجليزي)", placeholder="مثال: إيه الفرق بين Bagging و Boosting؟")
        submitted = c2.form_submit_button("اسأل", use_container_width=True)
    if submitted and question.strip():
        with st.spinner("بدور في المحاضرات..."):
            result = answer_question(index, question, top_k=top_k, use_llm=use_llm)
        st.session_state["chat"].insert(0, {"q": question, "r": result})

    if not st.session_state["chat"]:
        st.caption("جرّب: «إيه الفرق بين bagging و boosting؟» أو «What is out-of-bag error?»")

    for turn in st.session_state["chat"][:12]:
        r = turn["r"]
        st.markdown(f'<div class="q-box"><b>س:</b> {fmt(turn["q"])}</div>', unsafe_allow_html=True)
        show(r["answer"])
        st.markdown(
            f'<span class="src">المحرك: {r["engine"]} · أقوى تشابه: {r["best_score"]}</span>',
            unsafe_allow_html=True,
        )
        if r["sources"]:
            with st.expander(f"المصادر ({len(r['sources'])} مقطع)"):
                for s in r["sources"]:
                    st.markdown(
                        f'<span class="src">📄 {html.escape(s["doc"])} — صفحة {s["page"]} '
                        f'· تشابه {s["score"]}</span>',
                        unsafe_allow_html=True,
                    )
                    snippet = s["text"][:1200] + ("…" if len(s["text"]) > 1200 else "")
                    show(snippet, "src")
        st.divider()

# -------------------------------------------------------------------------------- quiz
with tab_quiz:
    st.markdown("#### أسئلة MCQ من المحاضرات")
    c1, c2, c3 = st.columns([2, 2, 2])
    n_q = c1.slider("عدد الأسئلة", 3, 10, 5)
    seed = c2.number_input("نسخة الأسئلة (seed)", 0, 999, 0, step=1,
                           help="غيّر الرقم لعشان تطلع أسئلة تانية من نفس المادة.")
    if c3.button("ولّد الأسئلة", type="primary", use_container_width=True):
        st.session_state["quiz"] = build_quiz(index, n=n_q, seed=int(seed))

    quiz = st.session_state["quiz"]
    if quiz:
        answers = {}
        for i, q in enumerate(quiz):
            st.markdown(f"**{i + 1}. {q['question']}**")
            answers[i] = st.radio("اختر إجابة", q["options"], index=None,
                                  key=f"quiz_{seed}_{i}", label_visibility="collapsed")
            st.caption(f"المصدر: {q['source']}")
        if st.button("صحّح الإجابات", use_container_width=False):
            score, out = 0, []
            for i, q in enumerate(quiz):
                got = answers.get(i)
                ok = got == q["answer"]
                score += int(ok)
                out.append(f"{'✅' if ok else '❌'} {i + 1}) الإجابة الصح: **{q['answer']}**"
                           f" — {q['source']}" + ("" if ok else f" (اخترت: {got})"))
            st.success(f"النتيجة: {score} / {len(quiz)}")
            for line in out:
                st.markdown(line)

# -------------------------------------------------------------------------------- docs
with tab_docs:
    pages = st.session_state["pages"]
    st.markdown(f"#### المستندات المفهرسة ({len(pages)} صفحة)")
    by_doc = {}
    for p in pages:
        by_doc.setdefault(p["doc"], []).append(p)
    for doc, plist in by_doc.items():
        with st.expander(f"📄 {doc} — {len(plist)} صفحة"):
            for p in plist:
                txt = p.get("text") or ""
                st.markdown(f"**صفحة {p['page']}** · {len(txt)} حرف"
                            + (" · ⚠️ فاضية (محتاجة OCR)" if p.get("empty") else ""))
                if txt:
                    show(txt[:1500] + ("…" if len(txt) > 1500 else ""), "src")

# --------------------------------------------------------------------------------- how
with tab_how:
    st.markdown(
        """
#### الـ pipeline في ٥ خطوات

1. **التحميل (Ingest):** `ingest.py` بيقرا الـ PDF بـ `pypdf` صفحة صفحة، وينضّف النص
   (يشيل التشكيل والليجامشرز ويصلّح المسافات).
2. **التقطيع (Chunking):** كل صفحة بتتقسم لمقاطع (~٩٠٠ حرف) بتداخل ١٥٠ حرف،
   وكل مقطع شايل اسم الملف ورقم الصفحة — عشان كده الإجابة دايمًا بتقول المصدر.
3. **الفهرسة (Indexing):** تمثيلين للنص: TF-IDF على الكلمات وثنائياتها (1–2 gram)
   و TF-IDF على حروف (3–5 char n-grams). التاني ده اللي بينقذ العربي من مشكلة الجذور واللواحق.
4. **الاسترجاع (Retrieval):** السؤال بيتحوّل بنفس الاتنين، والتشابه الجيبي (cosine)
   بياخد المتوسط الموزون (٠٫٦٥ كلمات + ٠٫٣٥ حروف) ويرجّع أعلى k مقاطع.
5. **التوليد (Generation):** بدون مفتاح: اختيار الجُمل الأعلى في مجموع أوزان IDF
   لكلمات السؤال، وتجميعها في إجابة مع مصدر كل جملة.
   بمفتاح مجاني (Groq/Gemini): نفس المقاطع بتتبعت للـ LLM بتعليمات إنه ما يجاوبش من برّه النص،
   وأي فشل بيرجع تلقائيًا للوضع الأول.

#### أسئلة متوقعة في المناقشة (وإجاباتها)

**س: ليه TF-IDF مش embedding بس؟**
لأنه بيشتغل offline بدون أي تحميل موديل، وبيطلع نتيجة محترمة، وبيبقى baseline
تتكلم عنه. الـ char n-grams بتغطي مشكلة الصرف العربي. لو حبيت، فيه مسار dense
اختياري لو `sentence-transformers` متسطّبة.

**س: إيه أهم مقياس جودة؟**
اثنين: **Retrieval hit rate** (هل الصفحة الصح اتجابت أصلًا؟) و **faithfulness**
(هل الإجابة كلها من النص؟). الأول اتقاس في `eval.py` والنتيجة في `report.md`.

**س: إزاي بتمنع الهلوسة؟**
وضع الاسترجاع extractive: مفيش توليد، الجُمل منقولة حرفيًا من المحاضرة.
وفي وضع الـ LLM البرومبت بيمنع الإجابة من برّه السياق، والـ sources بتعرض للمستخدم يتأكد.

**س: حدود النظام؟**
سلايدات مصوّرة (سكان) من غير OCR مش هتتفهرس. والأسئلة اللي محتاجة استنتاج
من أكثر من صفحة، الوضع الاسترجاعي أضعف فيها من الـ LLM. والأسئلة اللي مفيهاش
كلمة مشتركة مع النص (مرادفات بعيدة) ممكن تفشل، والحل embeddings.
"""
    )
