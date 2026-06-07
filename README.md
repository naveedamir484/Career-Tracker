# 🎯 Career Tracker

**Local-first AI Job Application Assistant & Intelligence Dashboard**

Career Tracker is a full-stack, AI-powered system that monitors your Gmail inbox, classifies recruitment-related emails, extracts structured data, matches your skills against market intelligence gathered directly from LinkedIn, and visualizes your networking memory as an immersive 3D Neural Graph.

**No data ever leaves your machine.** Everything is processed locally with SQLite and ChromaDB.

---

## ✨ Features

- **🧠 Omniscient AI Agent** — A background LangGraph agent that remembers everything about your career history, past emails, and job applications.
- **📄 CV Profile Auto-Generation** — Simply dump your raw resume/CV, and the system will automatically parse and generate your unified professional profile.
- **📧 Job Segregation & Auto-Reply** — Automatically segregates your incoming Gmail inbox to identify recruiter outreach, job matches, and rejections, and actively drafts personalized auto-replies.
- **🚀 Agentic Job Applications** — The AI autonomously navigates and applies to jobs for you using browser automation, placing all submitted applications seamlessly into the Approvals Kanban for your review.
- **🌐 LinkedIn Feed Collector** — A custom Chrome Extension that silently collects hiring posts as you scroll through your LinkedIn feed and dumps them into your local intelligence database.
- **💬 Chatbot Assistant** — A conversational AI interface right in the dashboard to help you query your network, analyze emails, and assist with job hunting.
- **📊 Skill Gap Analysis** — Automatically compares your local CV skills against the skills requested by recruiters in your inbox and LinkedIn feed.
- **🌌 3D Memory Graph** — An interactive, WebGL-powered 3D universe that visualizes how your skills, opportunities, and recruiter connections link together.
- **✅ Approvals Kanban Board** — A drag-and-drop board to manage job applications from Pending to Interviewing.
- **🤖 Private & Local** — SQLite (relational data) + ChromaDB (semantic memory vector store). No data ever leaves your machine.

---

## 📸 Screenshots

| Main Dashboard | Settings & Configuration |
|:---:|:---:|
| ![Dashboard](images/dashboard.png) | ![Settings](images/setting.png) |

| Inbox Management | Email Preview Modal |
|:---:|:---:|
| ![Inbox](images/inbox.png) | ![Inbox Preview](images/inbox_prev.png) |

| Approvals Kanban | LinkedIn Intelligence |
|:---:|:---:|
| ![Approvals](images/approval.png) | ![Intel](images/intel.png) |

---

## 🏗️ Architecture

Career Tracker is divided into three main components:

1. **Python Backend (FastAPI)**: Serves the REST API, integrates with Gmail, powers the LangGraph workflow, and manages the local SQLite/Chroma databases.
2. **Next.js Frontend (React)**: A highly-polished, dark-mode dashboard (Inbox, Approvals, Intel, and Memory Graph).
3. **Chrome Extension**: A background scraper for LinkedIn that pipes hiring posts directly into your local database.

---

## 🚀 One-Click Quick Start (Windows)

We've made setup incredibly easy. If you are on Windows, you don't need to manually install dependencies or start separate servers.

### 1. Prerequisites
- **Python 3.11+** (Make sure it's in your system PATH)
- **Node.js 18+** (Make sure it's in your system PATH)
- **A Google Cloud project** with Gmail API enabled (Download `credentials.json`)
- **An OpenAI API key**

### 2. Magic Boot
Simply double-click the **`run.bat`** file in the project root!

The script will automatically:
1. Create a Python Virtual Environment (`.venv`)
2. Install all Backend Python libraries (FastAPI, LangGraph, ChromaDB)
3. Install all Frontend Node modules (`npm install`)
4. Generate a default `.env` file for you
5. Boot both the FastAPI Backend and Next.js Frontend simultaneously in your terminal.

*Note: After the first run, it will pause to ask you to fill in your `.env` file and place your `credentials.json` inside the `data/` folder.*

### 3. Manual Setup (Mac / Linux)

If you are not on Windows, you can manually start the application:

**Terminal 1 (Backend):**
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]" fastapi uvicorn chroma-hnswlib
cp .env.example .env
uvicorn api:app --reload --port 8000
```

**Terminal 2 (Frontend):**
```bash
cd frontend
npm install
npm run dev
```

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
