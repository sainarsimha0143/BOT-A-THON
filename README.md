# R25 Academic Assistant

A Python/Streamlit chatbot for the JNTUH B.Tech R25 Academic Regulations
(Regular Students, AY 2025–26). The app loads `R25_Regulations.pdf` from this
folder automatically and retrieves short passages with their PDF page and
any clause label found in the passage. The PDF is a hardcoded backend source;
the interface has no upload/sidebar controls.

## Run locally

In PowerShell, from this project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

The PDF is processed in the app session and is not saved by the application.
Text-based PDFs are supported; scanned/image-only PDFs are not OCR'd.
Retrieval and answer formatting are deterministic and local (BM25 ranking plus
short source-grounded summaries); no remote LLM is called, so responses do not
wait on model generation.

The included `R25_Regulations.pdf` is an 88-page B.Tech CSE (AI & ML)
course-structure and syllabus document, not a complete academic-regulations
document. It includes course schemes and syllabi, but does not contain
attendance, SGPA/CGPA, promotion, backlog, or supplementary rules. The app
warns about this scope and will say when a requested rule is not in the file.

## Grounding and limitations

- Answers are grounded only in the loaded PDF. Table values may be formatted
  into concise statements; the app does not infer rules absent from the source.
- Answers include a concise, lightly simplified source sentence and its PDF
  page. A clause number is shown only when detected in the cited passage.
- If no relevant passage is found, the assistant explicitly says it cannot
  verify the rule from the document.
- This is informational guidance, not a replacement for official university
  circulars, exam branch decisions, or institutional confirmation of special
  cases.
