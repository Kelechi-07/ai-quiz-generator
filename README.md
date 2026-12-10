# AI Quiz Generator

**Turn lecture notes into a ready-to-use quiz.** Upload or paste your notes and an AI model writes
multiple-choice and true/false questions with answers, explanations and a quote from your notes.
Review and edit them, practise with instant feedback, revise with flashcards, export to Word or CSV,
and share a read-only quiz link with classmates.

- **Live application:** https://ai-quiz-generator-d24d.onrender.com
  (free hosting sleeps when idle, so the first load can take about a minute)
- **Project:** AI-Powered Question Generation System
- **Department:** Computer Science with Economics, Leadcity University

## The team

| Name | Role |
|------|------|
| **Okoye Kelechi Chidera Justice** | **Team Lead and Lead Developer** |
| Adekoya Oluwanifise | Team member |
| Ayomide Ogunsuada | Team member |
| Uche Ahava Ifunanya | Team member |
| Musa Roukiyat Joan | Team member |
| Olapade Abeni Waliyat | Team member |
| Saidu Muhammad Awwal | Team member |
| Akpowere Prosper Oghenekaro | Team member |
| Adeniran Adedire James | Team member |
| Ifeanyi Williams Onyekachi | Team member |

### Team lead and lead developer

Okoye Kelechi Chidera Justice led the project end to end:

- **Architecture and planning:** chose the stack and split the system into focused modules.
- **Backend:** the Flask application, the SQLite database layer with automatic upgrades, and the object-oriented models.
- **AI integration:** prompt design, structured output, chunking of long notes, validation of AI replies, source-quote checking, retries and model fallback.
- **Features:** practice mode, flashcards, score history, private workspaces, read-only sharing, usage limits and Word/CSV export.
- **Interface:** the responsive design with light and dark modes.
- **Quality:** 52 automated tests plus end-to-end checks in a real browser.
- **Deployment and operations:** the Render host, environment variables, the production server and live debugging.
- **Documentation and coordination:** this README, the project report and the submission.

*Development note: an AI assistant (Claude) was used as a development aid. All code was assembled, run, tested and deployed by the lead developer.*

## What it can do (in depth)

### 1. Flexible input
- Upload **PDF, DOCX or TXT** files (up to 5 MB) or **paste text** (up to 60,000 characters).
- One click loads **sample notes** so anyone can try it instantly.
- Text inside Word tables is included; scanned images without text are rejected with a clear message.
- Uploaded files are read once and **deleted immediately**; only the extracted text is kept.

### 2. Controlled AI question generation
- Generate **1 to 20 questions** per request.
- Choose **difficulty** (easy, medium, hard, mixed) and **type** (multiple choice, true/false or mixed).
- Optionally **focus on a topic** from the notes.
- Long notes are split into up to four chunks spread across the document, so every part is covered.
- A structured prompt and a JSON schema force a predictable AI reply.

### 3. Quality control of AI output
- Messy replies are cleaned (code fences, extra text, different option formats).
- Questions with duplicate options, a missing answer or repeated text are discarded.
- Every question carries a **source quote from your notes**; a quote that is not found in the notes is removed, so the AI cannot invent evidence.
- If a reply is unusable, the system retries once.

### 4. Reliable under failure
- Each AI request has a time limit.
- If a model is overloaded, missing or too slow, the **next model in a fallback list** is tried.
- A rejected API key stops immediately with a clear message.
- The document is always saved, so users can simply try again.

### 5. Study tools
- **Practice mode:** one question at a time, instant right/wrong feedback with the explanation and source quote, keyboard shortcuts (A to D, Enter), a score summary and **retry missed questions**.
- **Score history:** recent attempts and best score are saved per document.
- **Flashcards:** flip, previous, next and shuffle.

### 6. Content management
- Full **create, read, update and delete** for documents and questions (including true/false).
- Reveal answers one by one or all at once; regenerate by adding to or replacing existing questions; rename documents.

### 7. Sharing
- Create a **read-only quiz link** for classmates (practice and flashcards only).
- They cannot edit or delete anything; the owner can **stop sharing** at any time and the link stops working immediately.
- Links use long random tokens that cannot be guessed.

### 8. Privacy without logins
- Each browser gets a **private workspace** (a random identifier in a signed cookie).
- Every database query is limited to that workspace, so nobody can see, edit, delete or export another visitor's documents.

### 9. Export
- **Word** quiz paper, **Word with answer key** on a separate page, and **CSV** for spreadsheets.
- CSV cells that look like formulas are neutralised so exported files are safe to open.

### 10. Protection of the free AI quota
- Limits per visitor (10 generations per hour), per network address (30 per hour) and for the whole site (300 per day).
- When a limit is reached, the user sees a clear message and keeps their saved documents.

### 11. Interface and accessibility
- Responsive layout for phones and laptops; **light and dark mode**.
- Keyboard-friendly controls with visible focus; animations respect the reduced-motion setting.

## How it works

1. The user uploads or pastes notes and chooses the options.
2. Input is validated; an uploaded file is read once and deleted.
3. The text is stored in the user's private workspace.
4. The usage limit is checked and the notes are sent to the Gemini AI model.
5. The reply is validated; bad, duplicate or unsupported items are discarded.
6. Valid questions are saved and shown for review, practice, flashcards, export or sharing.

## Technology

Python 3.10+, Flask, SQLite, Bootstrap 5, pypdf, python-docx, google-genai (Gemini API),
python-dotenv, pytest and Gunicorn. Hosted on Render.

## Run it locally (Windows)

```
git clone https://github.com/Kelechi-07/ai-quiz-generator.git
cd ai-quiz-generator
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Create a file named `.env` in the project folder:

```
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.8-flash
```

Start the app and open http://127.0.0.1:5000:

```
python run.py
```

### Settings (environment variables)

| Variable | Purpose | Default |
|----------|---------|---------|
| `GEMINI_API_KEY` | Google AI Studio key (required) | none |
| `GEMINI_MODEL` | First model to try | `gemini-3.8-flash` |
| `GEMINI_FALLBACK_MODELS` | Comma-separated backup models | `gemini-3.5-flash-lite,gemini-3.7-flash` |
| `SECRET_KEY` | Signs the browser session (use a long random value in production) | development value |
| `LIMIT_WORKSPACE_PER_HOUR` | Generations per visitor per hour | 10 |
| `LIMIT_IP_PER_HOUR` | Generations per IP address per hour | 30 |
| `LIMIT_GLOBAL_PER_DAY` | Generations for the whole site per day | 300 |

Never commit `.env`; it is listed in `.gitignore`.

## Tests

```
python -m pytest tests -v
```

52 automated tests cover models, validation, parsing, the database (including automatic upgrade of
older databases), usage limits, the generator (with a stand-in AI), exports, privacy between
workspaces, sharing, study pages and error handling. The tests never call the real AI service,
so they are fast, free and repeatable.

## Security and privacy

| Risk | Mitigation |
|------|------------|
| Malicious or oversized uploads | Extension whitelist, 5 MB limit, sanitised names, random storage names, deletion after reading |
| SQL injection | Parameterised queries |
| Cross-site scripting | Automatic template escaping; safe DOM methods on study pages |
| Spreadsheet formula injection | Formula-like CSV cells are neutralised |
| Leaking the API key | Kept in `.env` (ignored by Git) and in host environment variables |
| Access to other users' data | Workspace-scoped queries; unauthorised access returns "not found" |
| Guessable share links | Random tokens; links can be revoked |
| Abuse of the free AI quota | Per-visitor, per-address and global limits |

## Challenges we faced and how we solved them

| Challenge | Solution |
|-----------|----------|
| The first AI model was not available to our account (404 error) | Made the model a setting, switched to an available one and added fallback models |
| The AI service sometimes timed out or stalled | Added time limits, a retry and automatic fallback with clear messages |
| AI replies came in inconsistent formats | Requested structured JSON and wrote a validator that repairs or discards bad items |
| The AI could invent supporting quotes | Keep a quote only if it appears in the notes |
| The host's 30-second default limit was shorter than an AI request | Raised the Gunicorn timeout to 200 seconds |
| A misnamed `__init__.py` stopped Python recognising the package | Corrected the file name |
| After going live, everyone could see everyone's documents | Introduced private workspaces and read-only sharing |
| Changing the database could break stored data | Added an automatic, safe upgrade of older databases |
| Protecting the secret API key | Private `.env`, Git exclusion and host environment variables |
| Free hosting sleeps and has temporary storage | Documented it; the first load takes about a minute |

## Lessons learnt

- Never trust AI output: validation and checking make AI features dependable.
- External services fail, so time limits, retries, fallbacks and friendly messages are part of the design.
- Small, separate modules make it easy to change the AI layer, database and interface independently.
- A stand-in AI makes automated testing fast, free and repeatable.
- A public system needs privacy designed in from the start.
- Keep secrets out of source control, and protect free quotas with usage limits.
- Build and verify in small steps.

## Project structure

```
app/
  __init__.py     application factory, sessions, error pages
  routes.py       pages and actions
  validators.py   input checks and cleaning of AI output
  parser.py       PDF, DOCX and TXT reading, text chunking
  generator.py    prompt, Gemini calls, retries, model fallback, source checking
  models.py       Document and Question classes
  database.py     SQLite storage and CRUD
  limits.py       generation rate limits
  exporter.py     Word and CSV export
  templates/      HTML pages
  static/         stylesheet
tests/test_app.py automated tests
run.py            entry point
```

## Deployment (Render)

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn run:app --timeout 200 --workers 1 --threads 2`
- Environment variables: `GEMINI_API_KEY`, `GEMINI_MODEL`, `SECRET_KEY`

## Known limitations and future work

- The free host sleeps when idle and its disk is temporary, so saved quizzes can be lost after a restart.
- Scanned PDFs and images without text cannot be read; photo input is planned.
- Workspaces are tied to the browser; user accounts with login are planned.
- Forms do not yet use anti-forgery tokens.
- Generated questions should be reviewed by a person before use in a real assessment.