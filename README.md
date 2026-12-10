# AI Quiz Generator

Turn lecture notes into a ready-to-use quiz. Upload (or paste) your notes and an AI model writes
multiple-choice and true/false questions with answers, explanations and a quote from your notes.
Review and edit them, practise with instant feedback, flip flashcards, export to Word or CSV,
and share a read-only quiz link with classmates.

- **Live application:** https://ai-quiz-generator-d24d.onrender.com
  (free hosting sleeps when idle, so the first load can take about a minute)
- **Project:** AI-Powered Question Generation System (Python, Flask, SQLite, Google Gemini)

## Features

| Area | What it does |
|------|--------------|
| Input | Upload PDF, DOCX or TXT (max 5 MB) or paste text; one-click sample notes |
| Generation | 1-20 questions; difficulty (easy/medium/hard/mixed); multiple choice, true/false or mixed; optional topic focus |
| Trust | Every question carries a source quote; quotes not found in the notes are discarded |
| Study | Practice mode with instant feedback, keyboard shortcuts, retry-missed and score history; flashcards with flip and shuffle |
| Manage | Create, read, update and delete documents and questions; regenerate or replace questions |
| Share | Read-only share link (practice and flashcards only), revocable at any time |
| Export | Word (with or without an answer key) and CSV |
| Privacy | Each browser has its own private workspace (no login needed) |
| Protection | Per-visitor and overall generation limits protect the free AI quota; uploads are validated and deleted after reading |
| Design | Responsive layout, light and dark mode |

## Technology

Python 3.10+, Flask, SQLite, Bootstrap 5, pypdf, python-docx, google-genai (Gemini API),
python-dotenv, pytest, Gunicorn. Hosted on Render.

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
| `SECRET_KEY` | Signs the browser session (set a long random value in production) | development value |
| `LIMIT_WORKSPACE_PER_HOUR` | Generations per visitor per hour | 10 |
| `LIMIT_IP_PER_HOUR` | Generations per IP address per hour | 30 |
| `LIMIT_GLOBAL_PER_DAY` | Generations for the whole site per day | 300 |

Never commit `.env`; it is listed in `.gitignore`.

## Tests

```
python -m pytest tests -v
```

52 automated tests cover models, validation, parsing, the database (including automatic upgrade
of older databases), rate limits, the generator (with a stand-in AI), exports, privacy between
workspaces, sharing, study pages and error handling. The tests never call the real AI service.

## Deployment (Render)

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn run:app --timeout 200 --workers 1 --threads 2`
- Environment variables: `GEMINI_API_KEY`, `GEMINI_MODEL`, `SECRET_KEY`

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

## Known limitations

- The free host sleeps when idle and its disk is temporary, so saved quizzes can be lost after a restart.
- Scanned PDFs and images without text cannot be read.
- Workspaces are tied to the browser (clearing cookies starts a new, empty workspace).
- Generated questions should be reviewed by a person before use in a real assessment.
````

## Run the tests

1. In Command Prompt, with `(venv)` showing, run: