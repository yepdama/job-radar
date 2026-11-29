// Shared by every page. Text is only ever set through textContent, never parsed as HTML.
const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', 'X-Job-Radar': '1' },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${res.status})`);
  return data;
}

function showError(error) {
  const box = $('error');
  box.textContent = `Something went wrong: ${error.message}`;
  box.hidden = false;
}

let toastTimer;
function toast(message, undo) {
  $('toast')?.remove();
  const box = el('div', { id: 'toast', role: 'status' }, el('span', { textContent: message }));
  if (undo) box.append(el('button', { textContent: 'Undo', onclick: () => { box.remove(); undo(); } }));
  document.body.append(box);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.remove(), 8000);
}

// Stored times are UTC without a zone
const when = (iso) => iso ? new Date(`${iso}Z`).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '';

const safeUrl = (url) => /^https?:\/\//i.test(url || '') ? url : '#';

const STATUS_ACTIONS = {
  new: [['applied', 'Mark applied'], ['archived', 'Dismiss']],
  applied: [['interviewing', 'Interviewing'], ['new', 'Not applied'], ['archived', 'Archive']],
  interviewing: [['applied', 'Back to applied'], ['archived', 'Archive']],
  archived: [['new', 'Restore']],
  expired: [['applied', 'Mark applied'], ['archived', 'Dismiss']],
};

async function setStatus(job, status) {
  await api(`/api/jobs/${encodeURIComponent(job.dedupe_key)}/status`, {
    method: 'POST', body: JSON.stringify({ status }),
  });
}

function jobRow(job, reload) {
  const level = job.score >= 70 ? ' high' : job.score >= 50 ? ' mid' : '';
  const skills = (job.matched_skills || '').split(',').map((s) => s.trim()).filter(Boolean);
  // The part before "Skills:" explains why a job ranks lower
  const warning = (job.match_reason || '').split('Skills:')[0].replace(/\s*\|\s*$/, '').replace(/\s*\|\s*/g, ', ');
  const meta = [job.company, job.location, job.status === 'new' ? `found ${when(job.discovered_at)}` : `${job.status} ${when(job.updated_at)}`];

  const buttons = (STATUS_ACTIONS[job.status] || []).map(([status, label]) => el('button', {
    textContent: label,
    onclick: async () => {
      try {
        await setStatus(job, status);
        toast(`${job.title}: ${status}`, async () => { await setStatus(job, job.status).catch(showError); reload(); });
        reload();
      } catch (e) { showError(e); }
    },
  }));

  return el('div', { className: 'row' },
    el('div', { className: `score${level}`, textContent: Math.round(job.score), title: 'Match score out of 100' }),
    el('div', { className: 'info' },
      el('a', { className: 'title', href: safeUrl(job.url), target: '_blank', rel: 'noopener noreferrer', textContent: job.title }),
      el('div', { className: 'meta', textContent: meta.filter(Boolean).join('  ·  ') }),
      el('div', { className: 'tags' },
        warning && el('span', { className: 'pill empty', textContent: warning }),
        ...skills.slice(0, 8).map((s) => el('span', { className: 'tag', textContent: s })))),
    el('div', { className: 'actions' }, ...buttons,
      el('a', { className: 'button primary', href: safeUrl(job.url), target: '_blank', rel: 'noopener noreferrer', textContent: 'Open' })));
}

function fillList(container, jobs, reload, emptyText) {
  container.replaceChildren(...(jobs.length
    ? jobs.map((job) => jobRow(job, reload))
    : [el('div', { className: 'empty-state', textContent: emptyText })]));
}

const PAGES = {
  async overview() {
    const [stats, top, health] = await Promise.all([
      api('/api/stats'),
      api('/api/jobs?status=new&min_score=45&sort_by=newest&limit=10'),
      api('/api/health'),
    ]);
    $('stats').replaceChildren(...[
      ['New to review', stats.new, '/jobs'],
      ['Applied', stats.applied, '/applications'],
      ['Interviewing', stats.interviewing, '/applications'],
      ['Sources with problems', health.problems.length, '/sources'],
    ].map(([label, value, href]) => el('a', { className: 'stat', href },
      el('b', { textContent: value }), el('span', { textContent: label }))));
    fillList($('latest'), top.jobs, () => PAGES.overview().catch(showError), 'No new jobs. Run a scan from the Tools page.');
  },

  async jobs() {
    const fields = ['search', 'company', 'status', 'min_score', 'sort_by'];
    const { companies } = await api('/api/companies');
    $('company').append(...companies.map((c) => el('option', { value: c.company, textContent: `${c.company} (${c.jobs})` })));
    let page = 1;
    let latest = 0;
    const load = async () => {
      const request = ++latest;
      const params = new URLSearchParams(fields.map((f) => [f, $(f).value.trim()]));
      params.set('page', page);
      try {
        const data = await api(`/api/jobs?${params}`);
        if (request !== latest) return; // a newer filter change already answered
        if (page > data.pages) { page = data.pages; return load(); }
        fillList($('list'), data.jobs, load, 'No jobs match these filters.');
        $('count').textContent = `${data.total} jobs · page ${data.page} of ${data.pages}`;
        $('prev').disabled = data.page <= 1;
        $('next').disabled = data.page >= data.pages;
      } catch (e) { showError(e); }
    };
    let timer;
    fields.forEach((f) => $(f).addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => { page = 1; load(); }, 250);
    }));
    $('prev').onclick = () => { page -= 1; load(); window.scrollTo(0, 0); };
    $('next').onclick = () => { page += 1; load(); window.scrollTo(0, 0); };
    await load();
  },

  async applications() {
    const load = async () => {
      for (const status of ['interviewing', 'applied']) {
        const data = await api(`/api/jobs?status=${status}&min_score=0&sort_by=newest&limit=100`);
        $(`${status}-count`).textContent = data.total > data.jobs.length ? `(showing ${data.jobs.length} of ${data.total})` : `(${data.total})`;
        fillList($(status), data.jobs, () => load().catch(showError),
          status === 'applied' ? 'Nothing yet. Use "Mark applied" on a job.' : 'No interviews yet.');
      }
    };
    await load();
  },

  async sources() {
    const { sources } = await api('/api/sources');
    $('list').replaceChildren(...(sources.length ? sources.map((s) => el('div', { className: 'row' },
      el('span', { className: `pill ${s.status}`, textContent: s.status }),
      el('div', { className: 'info' },
        el('div', { className: 'title', textContent: s.company }),
        el('div', { className: 'meta', textContent: s.error || (s.status === 'empty' ? 'Returned no jobs' : `${s.fetched} postings read`) }),
        s.status !== 'ok' && s.last_count && el('div', { className: 'meta', textContent: `Last good scan: ${s.last_count} postings` })),
      el('div', { className: 'meta', textContent: when(s.checked_at) })))
      : [el('div', { className: 'empty-state', textContent: 'No scan has recorded results yet.' })]));
  },

  async tools() {
    const scanButton = $('scan');
    let wasRunning = false;
    const poll = async () => {
      const { running, error } = await api('/api/scan');
      scanButton.disabled = running;
      scanButton.textContent = running ? 'Scanning…' : 'Run scan';
      if (running) setTimeout(() => poll().catch(showError), 4000);
      else if (wasRunning) toast(error ? `Scan failed: ${error}` : 'Scan finished');
      wasRunning = running;
    };
    const action = (id, question, run) => {
      $(id).onclick = async () => {
        if (question && !confirm(question)) return;
        $(id).disabled = true;
        try {
          await run();
        } catch (e) { showError(e); }
        if (id !== 'stop') $(id).disabled = false;
      };
    };
    action('scan', 'Scan all companies now? New matches are sent to your alert channels.', async () => {
      await api('/api/scan', { method: 'POST' });
      wasRunning = true;
      await poll();
    });
    action('verify', 'Check up to 100 job links and mark closed ones as expired?', async () => {
      const { stats } = await api('/api/verify', { method: 'POST' });
      toast(`Checked ${stats.checked}: ${stats.active} open, ${stats.expired} closed`);
    });
    action('cleanup', 'Permanently delete jobs older than 90 days? Applied and interviewing jobs are kept.', async () => {
      const data = await api('/api/cleanup?days=90', { method: 'POST' });
      toast(`Deleted ${data.deleted_count} jobs`);
    });
    action('stop', 'Stop the dashboard? Open it again with the Job Radar shortcut.', async () => {
      await api('/api/shutdown', { method: 'POST' });
      toast('Dashboard stopped. You can close this tab.');
    });
    await poll();
  },
};

PAGES[document.body.dataset.page]().catch(showError);
