import math
import os
import threading
from typing import Optional
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import db
from verifier import verify_active_jobs
from main import load_config, run_monitoring_cycle

app = FastAPI(title="Job Radar Portal", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

scan_in_progress = False


class StatusUpdateRequest(BaseModel):
    status: str


@app.on_event("startup")
def startup():
    db.init_db()


@app.get("/api/stats")
def get_stats():
    config = load_config()
    min_score = config.get("min_relevance_score", 45.0)
    return db.get_database_stats(min_score=min_score)


@app.get("/api/jobs")
def get_jobs(
    status: Optional[str] = Query("new"),
    company: Optional[str] = Query("all"),
    min_score: float = Query(45.0),
    sort_by: str = Query("score"),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=5, le=100)
):
    offset = (page - 1) * limit
    jobs, total_count = db.get_jobs_filtered(
        status=status,
        company=company,
        min_score=min_score,
        sort_by=sort_by,
        search=search,
        limit=limit,
        offset=offset
    )
    total_pages = max(1, math.ceil(total_count / limit))
    return {
        "jobs": jobs,
        "total": total_count,
        "page": page,
        "pages": total_pages,
        "limit": limit
    }


@app.post("/api/jobs/{dedupe_key:path}/status")
def update_status(dedupe_key: str, body: StatusUpdateRequest):
    success = db.update_job_status(dedupe_key, body.status)
    if not success:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"status": "ok", "dedupe_key": dedupe_key, "new_status": body.status}


def _run_scan_thread():
    global scan_in_progress
    try:
        config = load_config()
        run_monitoring_cycle(config, query="Java", location="India")
    finally:
        scan_in_progress = False


@app.post("/api/scan")
def trigger_scan():
    global scan_in_progress
    if scan_in_progress:
        return {"status": "busy", "message": "A scan is already in progress"}
    scan_in_progress = True
    threading.Thread(target=_run_scan_thread, daemon=True).start()
    return {"status": "started", "message": "Background monitoring scan launched across 22 company portals"}


@app.post("/api/verify")
def trigger_verify():
    stats = verify_active_jobs(limit=100)
    return {"status": "ok", "stats": stats}


@app.post("/api/cleanup")
def trigger_cleanup(days: int = 90):
    deleted = db.cleanup_old_jobs(days=days)
    return {"status": "ok", "deleted_count": deleted}


@app.get("/", response_class=HTMLResponse)
def get_dashboard():
    return """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Job Radar | Matched Openings</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
    body { font-family: 'Plus Jakarta Sans', sans-serif; background-color: #0B0F17; color: #E2E8F0; }
    .glass { background: rgba(18, 24, 38, 0.7); backdrop-filter: blur(12px); border: 1px solid rgba(255, 255, 255, 0.08); }
    .badge-score-high { background: rgba(16, 185, 129, 0.15); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.3); }
    .badge-score-mid { background: rgba(59, 130, 246, 0.15); color: #60A5FA; border: 1px solid rgba(59, 130, 246, 0.3); }
    .badge-score-low { background: rgba(148, 163, 184, 0.15); color: #94A3B8; border: 1px solid rgba(148, 163, 184, 0.2); }
  </style>
</head>
<body class="min-h-screen p-4 md:p-8">

  <!-- Header Section -->
  <header class="max-w-7xl mx-auto flex flex-col md:flex-row items-start md:items-center justify-between pb-6 border-b border-slate-800 gap-4">
    <div>
      <div class="flex items-center gap-3">
        <div class="w-10 h-10 rounded-xl bg-gradient-to-tr from-cyan-500 to-blue-600 flex items-center justify-center text-white font-bold shadow-lg shadow-cyan-500/20">
          <i class="fa-solid fa-crosshairs"></i>
        </div>
        <div>
          <h1 class="text-2xl font-bold tracking-tight text-white flex items-center gap-2">
            Matched Career Openings
            <span class="text-xs bg-cyan-500/10 text-cyan-400 border border-cyan-500/30 px-2.5 py-0.5 rounded-full font-medium">Sorted by Score</span>
          </h1>
          <p class="text-xs text-slate-400 mt-0.5">Direct ATS Monitor &amp; Role Matcher | 22+ Target Companies</p>
        </div>
      </div>
    </div>

    <!-- Global Actions -->
    <div class="flex flex-wrap items-center gap-2.5">
      <button onclick="triggerScan()" id="btn-scan" class="px-3.5 py-2 bg-gradient-to-r from-blue-600 to-cyan-600 hover:from-blue-500 hover:to-cyan-500 text-white rounded-lg text-xs font-semibold shadow-md shadow-blue-500/20 flex items-center gap-2 transition">
        <i class="fa-solid fa-arrows-rotate"></i> Run Scan
      </button>
      <button onclick="triggerVerify()" class="px-3.5 py-2 glass hover:bg-slate-800/80 text-slate-200 rounded-lg text-xs font-medium flex items-center gap-2 transition">
        <i class="fa-solid fa-stethoscope text-emerald-400"></i> Audit Links
      </button>
      <button onclick="triggerCleanup()" class="px-3.5 py-2 glass hover:bg-slate-800/80 text-slate-400 hover:text-red-400 rounded-lg text-xs font-medium transition" title="Purge unapplied jobs older than 90 days">
        <i class="fa-solid fa-broom"></i> Clean >90d
      </button>
    </div>
  </header>

  <!-- Metric Overview Cards -->
  <section class="max-w-7xl mx-auto grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3.5 my-6">
    <div class="glass p-4 rounded-xl border-cyan-500/30 bg-cyan-950/20">
      <p class="text-xs text-cyan-400 font-medium">Matched Openings</p>
      <p class="text-2xl font-bold text-cyan-300 mt-1" id="stat-matched">-</p>
    </div>
    <div class="glass p-4 rounded-xl">
      <p class="text-xs text-slate-300 font-medium">New / To Apply</p>
      <p class="text-2xl font-bold text-white mt-1" id="stat-new">-</p>
    </div>
    <div class="glass p-4 rounded-xl border-emerald-500/30 bg-emerald-950/20">
      <p class="text-xs text-emerald-400 font-medium">Applied Jobs</p>
      <p class="text-2xl font-bold text-emerald-300 mt-1" id="stat-applied">0</p>
    </div>
    <div class="glass p-4 rounded-xl border-amber-500/30 bg-amber-950/20">
      <p class="text-xs text-amber-400 font-medium">Interviewing</p>
      <p class="text-2xl font-bold text-amber-300 mt-1" id="stat-interviewing">0</p>
    </div>
    <div class="glass p-4 rounded-xl border-purple-500/30 bg-purple-950/20">
      <p class="text-xs text-purple-400 font-medium">Strong Fit (70+)</p>
      <p class="text-2xl font-bold text-purple-300 mt-1" id="stat-high">-</p>
    </div>
  </section>

  <!-- Main Container -->
  <main class="max-w-7xl mx-auto">
    <div class="glass rounded-2xl p-5 shadow-xl">
      
      <!-- Top Filters & Status Tabs -->
      <div class="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-800">
        <div class="flex items-center gap-1.5 p-1 bg-slate-900/80 rounded-xl border border-slate-800/80 text-xs font-semibold">
          <button onclick="setTab('new')" id="tab-new" class="tab-btn px-4 py-2 rounded-lg bg-cyan-600 text-white shadow-sm transition">
            <i class="fa-solid fa-sparkles mr-1"></i> New Openings
          </button>
          <button onclick="setTab('applied')" id="tab-applied" class="tab-btn px-4 py-2 rounded-lg text-slate-400 hover:text-white transition">
            <i class="fa-solid fa-paper-plane mr-1 text-emerald-400"></i> Applied
          </button>
          <button onclick="setTab('interviewing')" id="tab-interviewing" class="tab-btn px-4 py-2 rounded-lg text-slate-400 hover:text-white transition">
            <i class="fa-solid fa-comments mr-1 text-amber-400"></i> Interviewing
          </button>
          <button onclick="setTab('archived')" id="tab-archived" class="tab-btn px-4 py-2 rounded-lg text-slate-400 hover:text-white transition">
            <i class="fa-solid fa-box-archive mr-1"></i> Archived
          </button>
          <button onclick="setTab('all')" id="tab-all" class="tab-btn px-4 py-2 rounded-lg text-slate-400 hover:text-white transition">
            All Matched
          </button>
        </div>

        <!-- Search Input -->
        <div class="relative w-full sm:w-72">
          <i class="fa-solid fa-magnifying-glass absolute left-3 top-3 text-slate-500 text-xs"></i>
          <input type="text" id="filter-search" oninput="debounceFetch()" placeholder="Search title, Kafka, Spring..." class="w-full pl-8 pr-3 py-2 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white placeholder-slate-500 focus:outline-none focus:border-cyan-500 transition">
        </div>
      </div>

      <!-- Secondary Controls: Company, Sort, Score Slider -->
      <div class="flex flex-wrap items-center justify-between gap-4 pt-4 text-xs">
        <div class="flex flex-wrap items-center gap-3">
          
          <!-- Sort Options -->
          <div class="flex items-center gap-2">
            <span class="text-slate-400"><i class="fa-solid fa-arrow-down-short-wide text-cyan-400 mr-1"></i>Sort:</span>
            <select id="filter-sort" onchange="currentPage=1; fetchJobs()" class="bg-slate-900 border border-slate-800 text-slate-200 font-medium rounded-lg px-2.5 py-1.5 focus:outline-none focus:border-cyan-500">
              <option value="score">Highest Match Score (Default)</option>
              <option value="newest">Newly Discovered First</option>
            </select>
          </div>

          <!-- Company Dropdown -->
          <div class="flex items-center gap-2">
            <span class="text-slate-400">Company:</span>
            <select id="filter-company" onchange="currentPage=1; fetchJobs()" class="bg-slate-900 border border-slate-800 text-slate-300 rounded-lg px-2.5 py-1.5 focus:outline-none focus:border-cyan-500">
              <option value="all">All Companies</option>
              <option value="Rubrik">Rubrik</option>
              <option value="MongoDB">MongoDB</option>
              <option value="Okta">Okta</option>
              <option value="Databricks">Databricks</option>
              <option value="Coinbase">Coinbase</option>
              <option value="PhonePe">PhonePe</option>
              <option value="Stripe">Stripe</option>
              <option value="Amazon">Amazon</option>
              <option value="GitLab">GitLab</option>
              <option value="Airbnb">Airbnb</option>
              <option value="Pinterest">Pinterest</option>
              <option value="Oracle">Oracle</option>
              <option value="Adobe">Adobe</option>
              <option value="Qualcomm">Qualcomm</option>
              <option value="Elastic">Elastic</option>
            </select>
          </div>

          <!-- Min Score Slider -->
          <div class="flex items-center gap-2">
            <span class="text-slate-400">Min Score:</span>
            <input type="range" id="filter-score" min="45" max="95" step="5" value="45" onchange="updateScoreLabel(this.value); currentPage=1; fetchJobs()" class="w-24 accent-cyan-500">
            <span id="score-val" class="font-bold text-cyan-400">45</span>
          </div>

        </div>

        <div class="text-slate-400 text-xs">
          Matched Records: <span id="count-display" class="font-bold text-white">0</span>
        </div>
      </div>

      <!-- Job Cards List -->
      <div id="jobs-container" class="mt-6 space-y-3">
        <!-- Rendered dynamically -->
      </div>

      <!-- Pagination Bar -->
      <div id="pagination-bar" class="mt-8 pt-4 border-t border-slate-800/80 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-400">
        <div id="pagination-info">
          Showing page 1 of 1
        </div>
        <div class="flex items-center gap-2">
          <button onclick="prevPage()" id="btn-prev" class="px-3.5 py-2 glass hover:bg-slate-800 text-slate-300 rounded-lg disabled:opacity-30 disabled:cursor-not-allowed transition flex items-center gap-1.5">
            <i class="fa-solid fa-chevron-left text-[10px]"></i> Previous
          </button>
          <div id="page-pills" class="flex items-center gap-1">
            <!-- Dynamic page numbers -->
          </div>
          <button onclick="nextPage()" id="btn-next" class="px-3.5 py-2 glass hover:bg-slate-800 text-slate-300 rounded-lg disabled:opacity-30 disabled:cursor-not-allowed transition flex items-center gap-1.5">
            Next <i class="fa-solid fa-chevron-right text-[10px]"></i>
          </button>
        </div>
      </div>
      
    </div>
  </main>

  <script>
    let currentTab = 'new';
    let currentPage = 1;
    let totalPages = 1;
    let limit = 20;
    let debounceTimer = null;

    function escapeHtml(value) {
      return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    function safeUrl(rawUrl) {
      try {
        const parsed = new URL(String(rawUrl || ''));
        if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
          return escapeHtml(parsed.href);
        }
      } catch (e) {}
      return '#';
    }

    function setTab(tab) {
      currentTab = tab;
      currentPage = 1;
      document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.classList.remove('bg-cyan-600', 'text-white');
        btn.classList.add('text-slate-400');
      });
      const activeBtn = document.getElementById('tab-' + tab);
      if (activeBtn) {
        activeBtn.classList.remove('text-slate-400');
        activeBtn.classList.add('bg-cyan-600', 'text-white');
      }
      fetchJobs();
    }

    function updateScoreLabel(val) {
      document.getElementById('score-val').innerText = val;
    }

    function debounceFetch() {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        currentPage = 1;
        fetchJobs();
      }, 300);
    }

    async function loadStats() {
      try {
        const res = await fetch('/api/stats');
        const data = await res.json();
        document.getElementById('stat-matched').innerText = data.matched_jobs || 0;
        document.getElementById('stat-new').innerText = data.new || 0;
        document.getElementById('stat-applied').innerText = data.applied || 0;
        document.getElementById('stat-interviewing').innerText = data.interviewing || 0;
        document.getElementById('stat-high').innerText = data.high_matches || 0;
      } catch (e) {
        console.error(e);
      }
    }

    async function fetchJobs() {
      const company = document.getElementById('filter-company').value;
      const minScore = document.getElementById('filter-score').value;
      const sortBy = document.getElementById('filter-sort').value;
      const search = document.getElementById('filter-search').value.trim();

      let url = `/api/jobs?status=${currentTab}&company=${company}&min_score=${minScore}&sort_by=${sortBy}&page=${currentPage}&limit=${limit}`;
      if (search) url += `&search=${encodeURIComponent(search)}`;

      const container = document.getElementById('jobs-container');
      container.innerHTML = '<div class="text-center py-12 text-slate-500"><i class="fa-solid fa-spinner fa-spin text-xl"></i><p class="text-xs mt-2">Loading matched jobs...</p></div>';

      try {
        const res = await fetch(url);
        const data = await res.json();
        totalPages = data.pages || 1;
        const totalCount = data.total || 0;

        document.getElementById('count-display').innerText = totalCount;
        renderPagination(totalCount);

        if (!data.jobs || data.jobs.length === 0) {
          container.innerHTML = `
            <div class="text-center py-16 border border-dashed border-slate-800 rounded-xl">
              <i class="fa-regular fa-folder-open text-3xl text-slate-600"></i>
              <p class="text-sm font-medium text-slate-400 mt-3">No matched jobs found under this filter</p>
              <p class="text-xs text-slate-600 mt-1">Try switching to 'All Matched' or selecting another company</p>
            </div>
          `;
          return;
        }

        container.innerHTML = data.jobs.map(job => {
          let scoreBadgeClass = 'badge-score-low';
          if (job.score >= 70) scoreBadgeClass = 'badge-score-high';
          else if (job.score >= 50) scoreBadgeClass = 'badge-score-mid';

          const skills = (job.matched_skills || '').split(',').map(s => s.trim()).filter(Boolean);
          const skillsHtml = skills.map(s => `<span class="px-2 py-0.5 rounded bg-slate-800/90 text-cyan-300 text-[10px] font-mono border border-slate-700">${escapeHtml(s)}</span>`).join(' ');

          const isApplied = job.status === 'applied';
          const isInterviewing = job.status === 'interviewing';
          const safeJobUrl = safeUrl(job.url);
          const safeKey = escapeHtml(job.dedupe_key);

          return `
            <div class="p-4 rounded-xl glass hover:border-slate-700/80 transition flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
              <div class="flex-1 min-w-0">
                <div class="flex flex-wrap items-center gap-2 mb-1.5">
                  <span class="px-2.5 py-0.5 rounded-md text-xs font-semibold bg-blue-900/30 text-blue-400 border border-blue-500/20">${escapeHtml(job.company)}</span>
                  <span class="px-2 py-0.5 rounded-md text-[11px] font-medium ${scoreBadgeClass}">
                    <i class="fa-solid fa-bolt mr-1"></i>${Math.round(job.score)}/100
                  </span>
                  <span class="text-slate-400 text-xs flex items-center gap-1">
                    <i class="fa-solid fa-location-dot text-slate-500"></i> ${escapeHtml(job.location || 'India')}
                  </span>
                  ${job.team ? `<span class="text-slate-500 text-xs">• ${escapeHtml(job.team)}</span>` : ''}
                </div>

                <a href="${safeJobUrl}" target="_blank" rel="noopener noreferrer" class="text-base font-semibold text-white hover:text-cyan-400 transition flex items-center gap-1.5 group">
                  ${escapeHtml(job.title)}
                  <i class="fa-solid fa-arrow-up-right-from-square text-xs text-slate-500 group-hover:text-cyan-400 transition"></i>
                </a>

                <div class="flex flex-wrap items-center gap-1.5 mt-2.5">
                  ${skillsHtml || `<span class="text-slate-500 text-xs">${escapeHtml(job.match_reason || 'Backend SDE')}</span>`}
                </div>
              </div>

              <!-- Action Controls -->
              <div class="flex items-center gap-2 w-full md:w-auto justify-end border-t md:border-t-0 pt-3 md:pt-0 border-slate-800/80">
                ${!isApplied ? `
                  <button data-key="${safeKey}" onclick="changeStatus(this.dataset.key, 'applied')" class="px-3 py-1.5 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-400 border border-emerald-500/30 text-xs font-medium transition flex items-center gap-1.5">
                    <i class="fa-solid fa-check"></i> Applied
                  </button>
                ` : `
                  <span class="px-2.5 py-1 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 text-xs font-semibold flex items-center gap-1">
                    <i class="fa-solid fa-circle-check"></i> Applied
                  </span>
                `}

                ${!isInterviewing ? `
                  <button data-key="${safeKey}" onclick="changeStatus(this.dataset.key, 'interviewing')" class="px-3 py-1.5 rounded-lg glass hover:bg-amber-950/20 text-amber-400 text-xs transition" title="Mark as Interviewing">
                    <i class="fa-solid fa-comments"></i>
                  </button>
                ` : `
                  <span class="px-2.5 py-1 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/30 text-xs font-semibold">Interviewing</span>
                `}

                <button data-key="${safeKey}" onclick="changeStatus(this.dataset.key, 'archived')" class="px-2.5 py-1.5 rounded-lg glass hover:bg-slate-800 text-slate-500 hover:text-slate-300 text-xs transition" title="Archive / Dismiss">
                  <i class="fa-solid fa-box-archive"></i>
                </button>

                <a href="${safeJobUrl}" target="_blank" rel="noopener noreferrer" class="px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-medium shadow-sm transition flex items-center gap-1">
                  Apply <i class="fa-solid fa-external-link text-[10px]"></i>
                </a>
              </div>
            </div>
          `;
        }).join('');

      } catch (e) {
        container.innerHTML = `<div class="text-center py-12 text-red-400 text-xs">Error loading jobs: ${escapeHtml(e.message)}</div>`;
      }
    }

    function renderPagination(totalCount) {
      const start = totalCount === 0 ? 0 : (currentPage - 1) * limit + 1;
      const end = Math.min(currentPage * limit, totalCount);
      document.getElementById('pagination-info').innerText = `Showing ${start}–${end} of ${totalCount} matched openings (Page ${currentPage} of ${totalPages})`;

      document.getElementById('btn-prev').disabled = (currentPage <= 1);
      document.getElementById('btn-next').disabled = (currentPage >= totalPages);

      // Render Page Numbers
      const pillsContainer = document.getElementById('page-pills');
      let html = '';
      const maxButtons = 5;
      let startPage = Math.max(1, currentPage - 2);
      let endPage = Math.min(totalPages, startPage + maxButtons - 1);
      if (endPage - startPage < maxButtons - 1) {
        startPage = Math.max(1, endPage - maxButtons + 1);
      }

      for (let p = startPage; p <= endPage; p++) {
        const isActive = (p === currentPage);
        html += `
          <button onclick="goToPage(${p})" class="px-3 py-1.5 rounded-lg text-xs font-medium transition ${isActive ? 'bg-cyan-600 text-white font-bold' : 'glass text-slate-400 hover:text-white'}">
            ${p}
          </button>
        `;
      }
      pillsContainer.innerHTML = html;
    }

    function goToPage(p) {
      currentPage = p;
      fetchJobs();
      window.scrollTo({ top: 300, behavior: 'smooth' });
    }

    function prevPage() {
      if (currentPage > 1) {
        currentPage--;
        fetchJobs();
        window.scrollTo({ top: 300, behavior: 'smooth' });
      }
    }

    function nextPage() {
      if (currentPage < totalPages) {
        currentPage++;
        fetchJobs();
        window.scrollTo({ top: 300, behavior: 'smooth' });
      }
    }

    async function changeStatus(dedupeKey, newStatus) {
      try {
        const res = await fetch(`/api/jobs/${encodeURIComponent(dedupeKey)}/status`, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({status: newStatus})
        });
        if (res.ok) {
          fetchJobs();
          loadStats();
        }
      } catch (e) {
        alert('Failed to update status');
      }
    }

    async function triggerScan() {
      const btn = document.getElementById('btn-scan');
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Scanning 22 Portals...';
      btn.disabled = true;
      try {
        const res = await fetch('/api/scan', {method: 'POST'});
        const data = await res.json();
        alert(data.message);
        setTimeout(() => {
          btn.innerHTML = '<i class="fa-solid fa-arrows-rotate"></i> Run Scan';
          btn.disabled = false;
          fetchJobs();
          loadStats();
        }, 15000);
      } catch (e) {
        alert('Failed to trigger scan');
        btn.disabled = false;
      }
    }

    async function triggerVerify() {
      if (!confirm('Audit link validity for currently active jobs?')) return;
      try {
        const res = await fetch('/api/verify', {method: 'POST'});
        const data = await res.json();
        alert(`Audit complete: Checked ${data.stats.checked}, Active: ${data.stats.active}, Closed/Expired: ${data.stats.expired}`);
        fetchJobs();
        loadStats();
      } catch (e) {
        alert('Failed to run verification');
      }
    }

    async function triggerCleanup() {
      if (!confirm('Purge unapplied/expired jobs older than 90 days? (Your applied jobs will NEVER be deleted)')) return;
      try {
        const res = await fetch('/api/cleanup?days=90', {method: 'POST'});
        const data = await res.json();
        alert(`Purged ${data.deleted_count} stale postings.`);
        fetchJobs();
        loadStats();
      } catch (e) {
        alert('Failed to run cleanup');
      }
    }

    // Initial Load
    loadStats();
    fetchJobs();
  </script>
</body>
</html>
    """
