# MiniBlog — مشروع Information Security (SQL Injection + XSS: استغلال وإصلاح)

مشروع مادة Information Security — ٢٠ درجة.
تطبيق ويب صغير فيه ثغرتان مقصودتان، ونسخة تانية مصلّحة، مع أدلة بصرية لكل خطوة.

## التشغيل

```bash
cd app
pip install flask                # لو مش متثبت
python3 vuln_app.py              # النسخة المصابة   -> http://127.0.0.1:5001
python3 secure_app.py            # النسخة المصلّحة  -> http://127.0.0.1:5002
```

## حسابات الاختبار

| Username | Password |
|---|---|
| admin | P@ssw0rd123 |
| ahmed | 123456 |

## إعادة توليد السكرين شوتس

```bash
npm install puppeteer-core       # مرة واحدة
# شغّل السيرفرين في نافذتين، وبعدين:
node tools/shots.mjs
```

السكربت بياخد ١٣ سكرين شوت في `screenshots/` وملفات الإثبات في `evidence/`،
وبيمسح تعليق الـ alert تلقائياً بعد ما يسجّل نص الـ Dialog.

## تحويل التقرير لـ PDF

```bash
node tools/build_report.mjs          # report.md -> build/report.html
google-chrome --headless --no-pdf-header-footer --print-to-pdf=build/report.pdf build/report.html
```

الـ PDF الجاهز موجود في `build/report.pdf` (٢٤ صفحة A4).

## ملاحظة عن قاعدة البيانات

`app/vuln.db` و `app/secure.db` فيهم بيانات العرض التوضيحي (منها تعليق الـ XSS)،
فلو شغّلت `vuln_app.py` هتلاقي السكربت بيتنفّذ فوراً. لإعادة التعيين: `rm app/*.db`.

## الملفات

```
app/vuln_app.py        النسخة المصابة (SQLi + Stored XSS + كوكي بدون HttpOnly)
app/secure_app.py      النسخة المصلّحة (prepared statements, PBKDF2, autoescape, CSP, rate limit, audit log)
app/templates/...      صفحات النسختين
screenshots/           ١٣ سكرين شوت
evidence/              إثباتات: نص الـ alert dialog، الاستعلام اللي اتبنى، الهيدرز، خصائص الكوكيز
report/report.md       التقرير الكامل بالعربي
report/slides-outline.md   مخطّط العرض التقديمي
```

## تنبيه

`vuln_app.py` **غير آمن عن قصد**. ممنوع تشغيله على شبكة أو سيرفر عام.
كل الاختبارات على `127.0.0.1` فقط، وبدون أي هدف حقيقي.
