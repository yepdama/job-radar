# 📡 Job Radar (Direct Career Portal Monitor)

A lightweight, high-signal Python job monitoring pipeline and FastAPI dashboard that polls career portals of 22+ target tech companies directly, bypassing aggregator clutter, scoring roles against your backend skill profile using deterministic heuristics, and alerting you when a relevant position opens.

---

## ⚡ Quick Start

### 0. Configure Environment & Profile
```powershell
Copy-Item config.example.json config.json
Copy-Item .env.example .env
```
Edit `config.json` with your target roles, keywords, and preferred locations, and add any notification tokens to `.env`.

### 1. Launch the Admin Portal (Web Command Center)
```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --reload --port 8000
```
Open your browser at **`http://localhost:8000`** to:
- View all new, applied, interviewing, and archived jobs.
- Directly open official apply links.
- Mark jobs as *Applied* with a single click.
- Trigger on-demand 22-company scans or link validity audits.

### 2. Run a CLI Check
```powershell
.\.venv\Scripts\python.exe main.py --query "Java" --location "India"
```

### 3. Run as a Continuous Polling Service (e.g. check twice daily = every 720 minutes)
```powershell
.\.venv\Scripts\python.exe main.py --query "Java" --loop 720
```

### 4. Audit Link Validity (Check if active jobs closed)
```powershell
.\.venv\Scripts\python.exe verifier.py
```

---

## 🏢 Implemented Adapters (22 Companies Active)

| Category | Companies Monitored | Engine Type |
| :--- | :--- | :--- |
| **Big Tech & Enterprise** | Amazon, Microsoft, Qualcomm, Oracle, Adobe, PhonePe | Direct REST / Eightfold AI / SmartRecruiters |
| **Cloud & Data Infrastructure** | Rubrik, MongoDB, Cloudflare, Elastic, Okta, Databricks | Greenhouse ATS REST |
| **Fintech & Top Products** | Stripe, Coinbase, Airbnb, Figma, Reddit, Pinterest, Robinhood, GitLab, Brex, Spotify | Greenhouse & Lever ATS REST |

---

## 🔔 Enabling 100% Free Notifications (Telegram / Discord / Gmail)

All secret tokens and credentials are stored in `.env` (never committed to git). Copy `.env.example` to `.env` and fill in the channels you want to enable:

```env
# Telegram Notifications
TELEGRAM_ENABLED=true
TELEGRAM_BOT_TOKEN=YOUR_TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID=YOUR_CHAT_ID

# Discord Notifications
DISCORD_ENABLED=false
DISCORD_WEBHOOK_URL=YOUR_DISCORD_WEBHOOK_URL

# Email (Gmail SMTP) Notifications
EMAIL_ENABLED=false
EMAIL_SENDER=your_email@gmail.com
EMAIL_APP_PASSWORD=YOUR_GOOGLE_APP_PASSWORD
EMAIL_RECIPIENT=your_email@gmail.com
```

---

## 🔒 Deduplication & Persistence Architecture

1. **Unique Compound Key:** `company::job_id` (e.g. `stripe::12345` vs `mongodb::12345`).
2. **Primary Key Constraint:** Enforced directly in SQLite (`jobs.db`).
3. **Alert Deduplication:** Notifications are dispatched ONLY on the initial insert. Subsequent runs will never send duplicate alerts.
