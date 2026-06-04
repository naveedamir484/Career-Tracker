# 🎯 Career Tracker

**Local-first AI Job Application Assistant & Intelligence Dashboard**

Career Tracker is a full-stack, AI-powered system that monitors your Gmail inbox, classifies recruitment-related emails, extracts structured data, matches your skills against market intelligence gathered directly from LinkedIn, and visualizes your networking memory as an immersive 3D Neural Graph.

**No data ever leaves your machine.** Everything is processed locally with SQLite and ChromaDB.

---

## ✨ Features

- **📧 Automated Inbox Management** — Monitors Gmail, extracts structured data from recruiters, and queues AI-drafted replies.
- **✅ Approvals Kanban Board** — A drag-and-drop board to manage job applications from Pending to Interviewing.
- **🌐 LinkedIn Intelligence Extension** — A Chrome Extension that scrapes job postings from your LinkedIn feed to track active hiring trends.
- **📊 Skill Gap Analysis** — Automatically compares your local CV skills against the skills requested by recruiters in your inbox and LinkedIn feed.
- **🧠 3D Memory Graph** — An interactive, WebGL-powered 3D universe that visualizes how your skills, opportunities, and recruiter connections link together.
- **🤖 Private & Local** — SQLite (relational data) + ChromaDB (semantic memory vector store).

---

## 🏗️ Architecture

Career Tracker is divided into three main components:

1. **Python Backend (FastAPI)**: Serves the REST API, integrates with Gmail, powers the LangGraph workflow, and manages the local SQLite/Chroma databases.
2. **Next.js Frontend (React)**: A highly-polished, dark-mode dashboard (Inbox, Approvals, Intel, and Memory Graph).
3. **Chrome Extension**: A background scraper for LinkedIn that pipes hiring posts directly into your local database.

---

## 🚀 Quick Start (First-Time Setup)

### 1. Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- **A Google Cloud project** with Gmail API enabled (Download `credentials.json`).
- **An OpenAI API key** (or local LLM base URL).

### 2. Backend Setup

Open a terminal and navigate to the project root:

```bash
# 1. Create a virtual environment
python -m venv .venv

# 2. Activate it
# On Windows:
.venv\Scripts\activate
# On Mac/Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -e ".[dev]"
pip install fastapi uvicorn chroma-hnswlib

# 4. Configure Environment
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY. 
# Place your downloaded `credentials.json` into the `data/` folder.

# 5. Start the Backend API
uvicorn api:app --reload --port 8000
```
*(The backend will now run at `http://localhost:8000`)*

### 3. Frontend Setup

Open a **new** terminal window:

```bash
# 1. Navigate to the frontend directory
cd frontend

# 2. Install dependencies
npm install

# 3. Start the Next.js development server
npm run dev
```
*(The UI will now run at `http://localhost:3000`)*

### 4. Chrome Extension Setup

1. Open Google Chrome and go to `chrome://extensions/`
2. Enable **Developer mode** in the top right corner.
3. Click **Load unpacked**.
4. Select the `linkedin_intel_ext` folder located in the project root.
5. Browse LinkedIn! The extension will automatically find posts tagged with `#hiring` or similar keywords and push them to your local Intel database.

---

## 📂 Project Structure

```text
career-tracker/
├── api.py                     # Main FastAPI server
├── src/career_tracker/        # Core backend logic (DB, Graph, LLMs)
├── data/                      # Local SQLite and ChromaDB files (Ignored in Git)
├── frontend/                  # Next.js React Dashboard
│   ├── src/app/               # Pages (inbox, approvals, intel, memory)
│   └── src/components/        # UI Components & Particle engine
└── linkedin_intel_ext/        # Chrome Extension source code
```

---

## 🔒 Privacy & Safety

- **100% Local** — All data is stored inside the `data/` directory.
- **No Auto-Send** — The AI drafts emails, but **every email requires your explicit click to approve and send.**
- **OAuth2** — Secure Gmail access via Google's official OAuth flow.

---

## 📄 License

MIT
