// report.md -> HTML -> PDF (A4) using Chrome's print engine.
// usage: node tools/build_report.mjs
import fs from 'fs';
import path from 'path';
import { marked } from '/usr/lib/node_modules/marked/lib/marked.esm.js';

const ROOT = '/downloads/security-project';
const SRC = path.join(ROOT, 'report/report.md');
const OUT_HTML = path.join(ROOT, 'build/report.html');
const OUT_PDF = path.join(ROOT, 'build/report.pdf');
fs.mkdirSync(path.join(ROOT, 'build'), { recursive: true });

const md = fs.readFileSync(SRC, 'utf8');
const body = marked.parse(md, { mangle: false, headerIds: false });

const html = `<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<style>
  @page { size: A4; margin: 18mm 16mm 18mm 16mm; }
  body { font-family: "Noto Sans Arabic", "Segoe UI", sans-serif; direction: rtl; text-align: right;
         font-size: 11.5pt; line-height: 1.85; color: #16202e; }
  h1 { font-size: 22pt; color: #0f1a2b; border-bottom: 3px solid #1a6bd6; padding-bottom: 8px; margin-bottom: 6px; }
  h2 { font-size: 16pt; color: #12335f; margin-top: 26px; border-right: 5px solid #1a6bd6; padding-right: 10px; }
  h3 { font-size: 13pt; color: #1a3f70; margin-top: 18px; }
  p, li { font-size: 11.5pt; }
  table { width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 10pt; page-break-inside: avoid; }
  th, td { border: 1px solid #cfd8e4; padding: 6px 9px; text-align: right; }
  th { background: #eef3fa; }
  code { font-family: "DejaVu Sans Mono", monospace; font-size: 9.5pt; background: #f2f5f9; padding: 1px 4px; border-radius: 3px; direction: ltr; }
  pre { background: #0f1621; color: #e8f0fb; padding: 12px 14px; border-radius: 8px; direction: ltr; text-align: left;
        font-size: 9pt; overflow-wrap: anywhere; white-space: pre-wrap; page-break-inside: avoid; }
  pre code { background: none; color: inherit; padding: 0; }
  img { max-width: 100%; border: 1px solid #d5dde8; border-radius: 6px; display: block; margin: 10px auto 4px; page-break-inside: avoid; }
  em { color: #4a5a70; font-style: normal; font-size: 10pt; display: block; text-align: center; margin-bottom: 14px; }
  blockquote { border-right: 4px solid #c9d8ec; background: #f7fafd; margin: 10px 0; padding: 6px 12px; }
  hr { border: 0; border-top: 1px solid #e0e6ee; margin: 20px 0; }
  h2, h3 { page-break-after: avoid; }
</style></head><body>${body}</body></html>`;

fs.writeFileSync(OUT_HTML, html);
console.log('html ->', OUT_HTML);
