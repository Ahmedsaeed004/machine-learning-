# مخطّط العرض التقديمي (١٦ سلايد)

> كل سلايد: العنوان + ٣–٥ نقط قصيرة + الصورة المرتبطة.
> جاهز للتحويل لأي صيغة (PPTX / Google Slides) — الصور موجودة في `screenshots/`.

---

**سلايد ١ — الغلاف**
تأمين تطبيق ويب: استغلال وإصلاح SQL Injection و XSS
الاسم / الرقم الجامعي / المادة / التاريخ

**سلايد ٢ — السؤال**
إيه الفرق بين كود شغّال وكود آمن؟ سطر واحد.
هدف المشروع: نشوف الثغرة، نستغلها، نصلّحها، ونثبت إنها بقت تفشل.

**سلايد ٣ — التطبيق المستهدف: MiniBlog**
Flask + SQLite — صفحة دخول + صفحة تعليقات.
مخطط: `users(id, username, password, role)` و `comments(id, author, body, created_at)`.
بيئة معزولة على 127.0.0.1 — ممنوع أي هدف حقيقي.

**سلايد ٤ — SQL Injection: ليه بتحصل؟**
كود مصاب: `"... WHERE username = '%s' AND password = '%s'" % (u, p)`
المدخل بيبقى جزء من نص الاستعلام → `'` بتقفل النص.

**سلايد ٥ — الاستغلال (١): تجاوز الدخول**
Payload: `' OR 1=1 --`
الاستعلام الناتج + شرح كل جزء.
صور: `02_sqli_bypass_payload.png` + `03_sqli_bypass_result.png`

**سلايد ٦ — الاستغلال (٢): سحب البيانات**
Payload: `' UNION SELECT 1, group_concat(username || ':' || password), 3 FROM users --`
صور: `04_sqli_union_payload.png` + `05_sqli_union_dump.png`
النتيجة: كل المستخدمين وكلمات المرور نص صريح.

**سلايد ٧ — التأثير**
Confidentiality: سحب أي جدول.
Integrity: تعديل/حذف.
Availability: تعطيل.
وبعدها: Credential Stuffing على مواقع تانية.

**سلايد ٨ — الإصلاح: Prepared Statements**
قبل/بعد في الكود.
`?` + tuple → الاستعلام بيتبعت كبنية، والقيمة كبيانات.
صور: `10_secure_sqli_attempt.png` + `11_secure_sqli_failed.png`

**سلايد ٩ — دفاع إضافي (Defense in Depth)**
PBKDF2-SHA256 + Salt · Rate limit ٥/دقيقة · رسالة خطأ عامة · Audit Log.
صورة: `12_secure_audit_log.png`

**سلايد ١٠ — XSS: ليه بتحصل؟**
كود مصاب: `{{ body|safe }}`
Stored XSS = الـ Payload بيتخزن وبيتنفّذ عند كل زائر.

**سلايد ١١ — الاستغلال**
`<script>alert('Cookies: ' + document.cookie)</script>`
دليل الـ Dialog: `Cookies: remember_me=admin|admin`
صور: `07_xss_payload_typed.png` + `08_xss_executed.png`

**سلايد ١٢ — التأثير**
Session Hijacking · Defacement · Phishing · Keylogging · Worm.
والأخطر: إنه دائم — بيفضل في الداتابيز.

**سلايد ١٣ — الإصلاح**
Output Encoding (شيل `|safe` → autoescape)
+ CSP `script-src 'self'` + `HttpOnly` + `SameSite`.
صورة: `13_secure_xss_escaped.png`

**سلايد ١٤ — قبل وبعد**
جدول المقارنة (٩ صفوف).

**سلايد ١٥ — الخلاصة**
الثغرة مش في النية، الثغرة في التفاصيل.
سؤال واحد قبل كل سطر: ده كود ولا بيانات؟

**سلايد ١٦ — المراجع**
OWASP Top 10 A03:2021 · OWASP Cheat Sheets · PortSwigger Academy · CWE-89 / CWE-79 · Flask & Werkzeug Docs
