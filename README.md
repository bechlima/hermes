# Hermes: AI Workflow Assistant

A desktop assistant that keeps institutional knowledge from walking out the door. It records how experts do their work, answers colleagues' questions with cited sources, and admits when it doesn't know, routing those cases to the right expert instead of guessing.

Built at **START Hack Zurich 2026** for the SIX Financial Information case (originally called *CorteX*; parts of the code still use the earlier name *SIXsens*). It's a team project; the original team repository is [kaspro-coder/six_start](https://github.com/kaspro-coder/six_start).

## Features
- **Grounded answers with citations:** retrieval-augmented generation over official rulebooks (PDF) and tacit expert notes (DOCX), with inline citations that open the cited page with the passage highlighted.
- **Honest confidence:** answers are scored on whether the evidence actually covers the question. Anything below a hard 60% threshold is escalated to an expert instead of being answered with made-up guidance.
- **Expert routing:** an expert directory matches low-confidence questions to the right subject-matter expert (SFDR, ESG, SWIFT, FATCA, settlement, …) and pre-fills a knowledge request.
- **Knowledge requests:** an inbox where experts answer escalated questions, and the answers flow back into the knowledge base.
- **Workflow capture:** records an expert's work session (rrweb events), turns it into a step-by-step guide, and saves it so the assistant can find and cite it. Each guide contains only what was recorded. See [how it works](#how-workflow-capture-works).
- **Desktop overlay:** a React UI in an Electron window that collapses to a small floating pill.

## How workflow capture works
1. **Record:** the expert works in the demo form while rrweb records the page.
2. **Extract:** the backend turns the raw events into an ordered list of actions, such as `Enter "Example Bank" in the "Counterparty" field.` Password values are never stored.
3. **Write:** with an Anthropic API key, Claude words the steps. A check compares them with the recording and falls back to the plain steps if anything was added, dropped or reordered. Without a key you get the plain steps, labelled as such.
4. **Reuse:** the guide is saved with the experts' answers, survives a restart, and is cited when a colleague asks about that case.

**Status:** the hackathon version mocked the guide-writing step. The working version was added in December 2026. It is covered by automated tests, but the Claude wording step has only been tested against a local stand-in, not the live API.

```bash
cd backend && python -m unittest -v test_workflow_capture
```

## Tech stack
| Layer | Tools |
|---|---|
| Frontend | React, Vite, Tailwind CSS, Radix UI, Electron |
| Backend | Python, FastAPI, Pydantic |
| Retrieval | LangChain, ChromaDB, sentence-transformers (`all-MiniLM-L6-v2`), PyPDF, PyMuPDF |
| Generation | Anthropic Claude API (`anthropic`, `langchain-anthropic`) |

## Project layout
```
backend/
  main.py              FastAPI app and API routes
  data_ingestion.py    PDF/DOCX → chunks → Chroma vector store
  retrieval_engine.py  dual-context retrieval (official + tacit sources)
  escalation.py        confidence scoring and escalation decisions
  workflow_capture.py  recorded session → actions → step-by-step guide
  knowledge_store.py   experts, knowledge requests, saved guides, routing
  context_engine.py    user context and query planning
  agent.py             LangChain action-routing agent
frontend/
  src/components/      chat, citations, document viewer, expert inbox, …
  electron/            desktop overlay shell
```

## Running locally
```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env
# optional: put your own PDFs/DOCX in backend/SIX_Git_Sources/, then build the index
python data_ingestion.py
uvicorn main:app --reload --port 8000

# Frontend (in another terminal, from the repo root)
npm --prefix frontend install
npm run electron:dev        # desktop overlay
# or: npm run frontend:dev  # browser only, http://localhost:5173
```

The app degrades gracefully. With no vector store it shows demo behaviour, and with no API key it returns the retrieved passages without a written answer.

## About this copy
This is a source snapshot. The case partner's documents, the runtime employee and knowledge data, and the vector store are deliberately left out. Use your own sample documents to try it.
