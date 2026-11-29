# 📡 Job Radar (Direct Career Portal Monitor)

A lightweight, high-signal Python job monitoring pipeline and FastAPI dashboard that polls career portals of 31 target tech companies directly, bypassing aggregator clutter, scoring roles against your backend skill profile using deterministic heuristics, and alerting you when a relevant position opens.

---

## ⚡ Quick Start

### 0. Configure Environment & Profile
```powershell
Copy-Item config.example.json config.json
Copy-Item .env.example .env
```
Edit `config.json` with your target roles, keywords, and preferred locations, and add any notification tokens to `.env`.

### 1. One-time Windows Setup
Creates a daily 8 PM scan and a **Job Radar** shortcut on the Desktop and Start menu:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```
Pass `-Time 21:30` for another time, and run it again after moving the project folder.

- The scan runs while you are signed in. If the PC is off or asleep at that time, it runs when the PC is next available. It does not wake the PC.
- Output goes to `logs\scan.log`.
- Remove the schedule with `Unregister-ScheduledTask -TaskName "Job Radar Daily Scan"`.

**Dashboard:** open the **Job Radar** shortcut. It starts the server in the background and opens `http://127.0.0.1:8000`.
- **Overview:** counts and newest matches.
- **Jobs:** search, filter and update status.
- **Applications:** applied and interviewing.
- **Sources:** latest scan result per company.
- **Tools:** scan, check links, clean up, stop the dashboard.

After updating the code, stop the dashboard from **Tools** and open it again. For development:
```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --reload --port 8000
```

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

### 5. Re-screen Stored Jobs
Applies the current title and location rules to jobs still marked `new`. The first command only lists them.
```powershell
.\.venv\Scripts\python.exe main.py --rescreen
.\.venv\Scripts\python.exe main.py --rescreen --apply
```

### 6. Run Tests
```powershell
.\.venv\Scripts\python.exe -m unittest discover tests
```

---

## 🏢 Implemented Adapters (31 Companies Active)

| Category | Companies Monitored | Engine Type |
| :--- | :--- | :--- |
| **Big Tech & Enterprise** | Amazon, Microsoft, Qualcomm, Oracle, Adobe, PhonePe | Direct REST / Eightfold AI / SmartRecruiters |
| **Cloud & Data Infrastructure** | Rubrik, MongoDB, Cloudflare, Elastic, Okta, Databricks | Greenhouse ATS REST |
| **Fintech & Top Products** | Stripe, Coinbase, Airbnb, Figma, Reddit, Pinterest, Robinhood, GitLab, Brex, Spotify | Greenhouse & Lever ATS REST |
| **AI & Data** | OpenAI, Notion, Snowflake, Cursor, Sarvam, Atlan, ClickHouse, Harvey, Anyscale | Ashby ATS REST |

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
3. **Alert Delivery:** Each channel is alerted once per stored job. A failed send is retried on later scans while the job is still `new`. A job removed by cleanup and found again counts as new.
4. **Closing Postings:** On Greenhouse, Lever, Ashby and PhonePe, a `new` job missing from two successful scans in a row is marked `expired`. It returns to `new` if it reappears.
5. **Source Health:** Companies whose last scan failed or returned nothing are listed after each scan and on the Sources page.
6. **Experience:** Each year a posting asks for beyond `candidate.years_of_experience` (default 3) lowers its score by 10.
7. **Role Type:** Titles such as sales, support, security, machine learning or kernel lose 30 points unless they say Java or backend. A non-software title that matches only Java or Python loses 15.
8. **Remote:** Remote roles tied to another region, such as "Remote - US", are rejected.

---

## Security

The dashboard has no login. Keep it on `127.0.0.1` and never expose it to a network. Requests that change data need an `X-Job-Radar` header, and only the host names `localhost` and `127.0.0.1` are accepted.

`.env`, `config.json`, databases, logs and resumes are listed in `.gitignore`.
