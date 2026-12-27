import React, { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

// const API =
//   import.meta.env.VITE_API_URL ||
//   (import.meta.env.DEV ? 'http://localhost:9090/api/v1' : '/api/v1');

const API = import.meta.env.DEV
  ? (import.meta.env.VITE_API_URL || 'http://localhost:9090/api/v1')
  : '/api/v1';

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

const COMPLIANCE_ACTIVITY_COLS = [
  { key: 'EL', label: 'E-Learning (Async)' },
  { key: 'FC', label: 'Flipped Class (Sync)' },
  { key: 'AS', label: 'MS-Assignments (Sync)' },
  { key: 'PP', label: 'MS – Project Mentoring (Sync)' },
  { key: 'PI', label: 'MS-Project Implementation (Async)' },
  { key: 'AP', label: 'MS-Additional Practice (Async)' },
  { key: 'SA', label: 'Assessment (Sync)' },
];

const WIZARD_STEPS = [
  { num: 1, title: 'Qualification & Modules' },
  { num: 2, title: 'Topics Master' },
  { num: 3, title: 'Country & Holidays' },
  { num: 4, title: 'Schedule Planning' },
];

function formatShortDate(iso) {
  if (!iso || iso === '—') return '—';
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  const day = String(d.getDate()).padStart(2, '0');
  const mon = d.toLocaleString('en-US', { month: 'short' });
  const yr = String(d.getFullYear()).slice(-2);
  return `${day}-${mon}-${yr}`;
}

function formatIntakeLabel(iso) {
  if (!iso) return '';
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return '';
  return `${d.toLocaleString('en-US', { month: 'long' })} ${d.getFullYear()} intake`;
}

function formatCohortCode(baseName, socDate) {
  const label = baseName || 'Untitled';
  if (!socDate) return label;
  const d = new Date(`${socDate}T00:00:00`);
  if (Number.isNaN(d.getTime())) return label;
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const yy = String(d.getFullYear()).slice(-2);
  return `${label}-${mm}${yy}`;
}

const INITIAL_FORM = {
  request_type: 'QUALIFICATION',
  course_name: '',
  module_code: '',
  mode: 'Full-Time',
  soc_date: '2027-02-15',
  duration_months: '5',
  duration_days: '',
  schedule_type: 'Weekdays',
  sync_session_days: ['Monday', 'Tuesday', 'Thursday', 'Friday', 'Saturday'],
  async_session_days: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'],
  sync_weekday_timing: '19:00-22:00',
  sync_weekend_timing: '14:00-17:00',
  async_weekday_timing: '10:00-18:00',
  async_weekend_timing: '09:00-13:00',
};

function App() {
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem('scheduler_user');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [loginUsername, setLoginUsername] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [loginError, setLoginError] = useState('');
  const [loginBusy, setLoginBusy] = useState(false);

  const isPM = user?.role === 'PM';

  const [view, setView] = useState('dashboard'); // dashboard | create | detail
  const [step, setStep] = useState(1); // 1..4 inside unified Scheduler Agent wizard
  const [rows, setRows] = useState([]);
  const [stats, setStats] = useState({ holidays: 0, holiday_countries: {}, qualifications: 0, modules: 0, topics: 0, requests: 0 });
  const [qualifications, setQualifications] = useState([]);
  const [apiOnline, setApiOnline] = useState(true);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);

  // Step 1: create qualification & module edit mode
  const [newQualCode, setNewQualCode] = useState('');
  const [newQualName, setNewQualName] = useState('');
  const [moduleEditMode, setModuleEditMode] = useState(false);
  const [moduleEdits, setModuleEdits] = useState({});

  // Step 2: Topics Master preview/edit
  const [selectedTopicMod, setSelectedTopicMod] = useState('');
  const [topicRows, setTopicRows] = useState([]);
  const [topicEditMode, setTopicEditMode] = useState(false);
  const [topicEdits, setTopicEdits] = useState({});
  const [loadingTopics, setLoadingTopics] = useState(false);

  // Step 3: Country & Holidays
  const [selectedCountry, setSelectedCountry] = useState('');
  const [newCountryCode, setNewCountryCode] = useState('');
  const [holidayPreview, setHolidayPreview] = useState([]);

  // Control Room detail & archive filter
  const [showArchived, setShowArchived] = useState(false);
  const [selected, setSelected] = useState(null);
  const [logs, setLogs] = useState([]);
  const [activeTab, setActiveTab] = useState('QUALIFICATION');
  const [editMode, setEditMode] = useState(false);
  const [edits, setEdits] = useState({});
  const [editReqOpen, setEditReqOpen] = useState(false);
  const [reqDraft, setReqDraft] = useState(null);

  const [form, setForm] = useState(INITIAL_FORM);

  const flash = (type, text) => setNotice({ type, text });

  const refresh = async () => {
    try {
      const [reqRes, qualRes, statRes] = await Promise.all([
        fetch(`${API}/requests`),
        fetch(`${API}/qualifications`),
        fetch(`${API}/stats`),
      ]);
      if (!reqRes.ok) throw new Error(await reqRes.text());
      setRows(await reqRes.json());
      if (qualRes.ok) {
        const qList = await qualRes.json();
        setQualifications(qList);
      }
      if (statRes.ok) {
        const st = await statRes.json();
        setStats(st);
      }
      setApiOnline(true);
    } catch {
      setApiOnline(false);
    }
  };

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 7000);
    return () => clearInterval(timer);
  }, []);

  const activeQual = useMemo(
    () => qualifications.find((q) => q.code === form.course_name) || null,
    [qualifications, form.course_name],
  );

  // Auto-select first module for Step 2 Topics preview when qualification changes
  useEffect(() => {
    if (activeQual?.modules?.length) {
      const stillValid = activeQual.modules.some((m) => m.module_code === selectedTopicMod);
      if (!stillValid) setSelectedTopicMod(activeQual.modules[0].module_code);
    } else {
      setSelectedTopicMod('');
      setTopicRows([]);
    }
  }, [activeQual]);

  const loadTopicsForModule = async (modCode) => {
    if (!modCode) {
      setTopicRows([]);
      return;
    }
    setLoadingTopics(true);
    try {
      const res = await fetch(`${API}/topics?module_code=${encodeURIComponent(modCode)}`);
      if (res.ok) setTopicRows(await res.json());
    } finally {
      setLoadingTopics(false);
    }
  };

  useEffect(() => {
    if (view === 'create' && step === 2 && selectedTopicMod) {
      loadTopicsForModule(selectedTopicMod);
      setTopicEditMode(false);
      setTopicEdits({});
    }
  }, [view, step, selectedTopicMod]);

  const loadHolidayPreview = async (country) => {
    if (!country || country === '__NEW__') {
      setHolidayPreview([]);
      return;
    }
    try {
      const res = await fetch(`${API}/holidays?country_code=${encodeURIComponent(country)}`);
      if (res.ok) setHolidayPreview(await res.json());
    } catch {
      setHolidayPreview([]);
    }
  };

  useEffect(() => {
    if (view === 'create' && step === 3) {
      loadHolidayPreview(selectedCountry);
    }
  }, [view, step, selectedCountry]);

  const setField = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const toggleDay = (key, day) => {
    setField(key, form[key].includes(day) ? form[key].filter((d) => d !== day) : [...form[key], day]);
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoginBusy(true);
    setLoginError('');
    try {
      const res = await fetch(`${API}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: loginUsername, password: loginPassword }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Invalid username or password.');
      localStorage.setItem('scheduler_user', JSON.stringify(data));
      setUser(data);
      setLoginPassword('');
      setView('dashboard');
    } catch (err) {
      setLoginError(err.message);
    } finally {
      setLoginBusy(false);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem('scheduler_user');
    setUser(null);
    setSelected(null);
    setView('dashboard');
    setNotice(null);
    setLoginUsername('');
    setLoginPassword('');
    setLoginError('');
  };

  const openWizard = () => {
    if (!isPM) return;
    setNotice(null);
    setForm((f) => ({ ...f, course_name: '', module_code: '' }));
    setModuleEditMode(false);
    setModuleEdits({});
    setSelectedCountry('');
    setNewCountryCode('');
    setHolidayPreview([]);
    setStep(1);
    setView('create');
  };

  const createQualification = async (e) => {
    e.preventDefault();
    const code = newQualCode.trim().toUpperCase();
    const name = newQualName.trim() || code;
    if (!code) return;
    try {
      const res = await fetch(`${API}/qualifications`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code, name }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      setNewQualCode('');
      setNewQualName('');
      setForm((f) => ({ ...f, request_type: 'QUALIFICATION', course_name: data.code }));
      await refresh();
    } catch (err) {
      flash('err', `Could not create qualification: ${err.message}`);
    }
  };

  const uploadModules = async (e) => {
    const file = e.target.files?.[0];
    if (!file || !form.course_name) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await fetch(`${API}/qualifications/${encodeURIComponent(form.course_name)}/import-modules`, {
        method: 'POST',
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      await refresh();
      flash('ok', `Imported ${data.imported_or_updated} modules into ${data.qualification}.`);
    } catch (err) {
      flash('err', `Modules import failed: ${err.message}`);
    } finally {
      e.target.value = '';
    }
  };

  const saveModuleEdit = async (moduleId) => {
    const patch = moduleEdits[moduleId];
    if (!patch) return;
    try {
      const res = await fetch(`${API}/modules/${moduleId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (!res.ok) throw new Error(await res.text());
      await refresh();
      setModuleEdits((prev) => {
        const next = { ...prev };
        delete next[moduleId];
        return next;
      });
    } catch (err) {
      flash('err', `Module update failed: ${err.message}`);
    }
  };

  const uploadTopics = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await fetch(`${API}/topics/import`, { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      await refresh();
      if (selectedTopicMod) await loadTopicsForModule(selectedTopicMod);
      flash('ok', `Imported ${data.imported} topics across ${(data.modules_updated || []).length} modules.`);
    } catch (err) {
      flash('err', `Topics import failed: ${err.message}`);
    } finally {
      e.target.value = '';
    }
  };

  const saveTopicEdit = async (topicId) => {
    const patch = topicEdits[topicId];
    if (!patch) return;
    try {
      const res = await fetch(`${API}/topics/${topicId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (!res.ok) throw new Error(await res.text());
      await loadTopicsForModule(selectedTopicMod);
      await refresh();
      setTopicEdits((prev) => {
        const next = { ...prev };
        delete next[topicId];
        return next;
      });
    } catch (err) {
      flash('err', `Topic update failed: ${err.message}`);
    }
  };

  const uploadHolidays = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await fetch(`${API}/holidays/import`, { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      await refresh();
      const targetCountry = selectedCountry === '__NEW__' ? newCountryCode.trim().toUpperCase() : selectedCountry;
      if (targetCountry) {
        setSelectedCountry(targetCountry);
        await loadHolidayPreview(targetCountry);
      }
      flash('ok', `Holidays imported: ${JSON.stringify(data)}`);
    } catch (err) {
      flash('err', `Holidays import failed: ${err.message}`);
    } finally {
      e.target.value = '';
    }
  };

  const submitRequest = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const payload = {
        request_type: form.request_type,
        course_name: form.request_type === 'MODULE' ? null : form.course_name || null,
        module_code: form.request_type === 'MODULE' ? form.module_code || null : null,
        mode: form.mode,
        soc_date: form.soc_date,
        duration_months: form.duration_months ? Number(form.duration_months) : null,
        duration_days: form.duration_days ? Number(form.duration_days) : null,
        schedule_type: form.schedule_type,
        sync_session_days: form.sync_session_days,
        async_session_days: form.async_session_days,
        weekday_timing: form.sync_weekday_timing,
        weekend_timing: form.sync_weekend_timing,
      };
      if (!payload.duration_months && !payload.duration_days) {
        throw new Error('Please enter a Duration (either Months or Days).');
      }
      const res = await fetch(`${API}/requests`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const text = await res.text();
      let data;
      try { data = JSON.parse(text); } catch { data = { detail: text || res.statusText }; }
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      await refresh();
      setNotice(null);
      setView('dashboard');
    } catch (err) {
      if (err instanceof TypeError && /fetch/i.test(err.message)) {
        flash('err', `Cannot reach backend API (${API}). Please ensure FastAPI and PostgreSQL are running.`);
      } else {
        flash('err', err.message);
      }
    } finally {
      setBusy(false);
    }
  };

  const rerunRequest = async (id) => {
    try {
      const res = await fetch(`${API}/requests/${id}/run`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      flash('ok', `Schedule request ${id.slice(0, 8)} queued to re-run.`);
      setTimeout(refresh, 1200);
    } catch (err) {
      flash('err', `Re-run failed: ${err.message}`);
    }
  };

  const archiveRequest = async (id) => {
    try {
      const res = await fetch(`${API}/requests/${id}/archive`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      flash('ok', 'Schedule request archived.');
      await refresh();
    } catch (err) {
      flash('err', `Archive failed: ${err.message}`);
    }
  };

  const restoreRequest = async (id) => {
    try {
      const res = await fetch(`${API}/requests/${id}/restore`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      flash('ok', 'Schedule request restored.');
      await refresh();
    } catch (err) {
      flash('err', `Restore failed: ${err.message}`);
    }
  };

  const deleteRequest = async (id, label) => {
    if (!window.confirm(`Permanently delete draft request "${label}"? This cannot be undone.`)) return;
    try {
      const res = await fetch(`${API}/requests/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      flash('ok', `Deleted draft request "${label}".`);
      await refresh();
    } catch (err) {
      flash('err', `Delete failed: ${err.message}`);
    }
  };

  const openDetails = async (id) => {
    try {
      const [detRes, logRes] = await Promise.all([
        fetch(`${API}/requests/${id}`),
        fetch(`${API}/requests/${id}/logs`),
      ]);
      if (!detRes.ok) throw new Error(await detRes.text());
      const detail = await detRes.json();
      setSelected(detail);
      setLogs(logRes.ok ? await logRes.json() : []);
      setActiveTab('QUALIFICATION');
      setEditMode(false);
      setEdits({});
      setEditReqOpen(false);
      const cleanTime = (v, fallback) => {
        const s = String(v ?? '').trim();
        return !s || s === '-' || s.toUpperCase() === 'NA' || s.toUpperCase() === 'N/A' ? fallback : s;
      };
      setReqDraft({
        mode: detail.mode || 'Full-Time',
        soc_date: detail.soc_date || '',
        duration_months: detail.duration_months ?? '',
        duration_days: detail.duration_days ?? '',
        schedule_type: detail.schedule_type || 'Weekdays',
        weekday_timing: cleanTime(detail.weekday_timing, '19:00-22:00'),
        weekend_timing: cleanTime(detail.weekend_timing, '14:00-17:00'),
        async_weekday_timing: '10:00-18:00',
        async_weekend_timing: '09:00-13:00',
        sync_session_days: detail.sync_session_days || [],
        async_session_days: detail.async_session_days || [],
      });
      setView('detail');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveRequestAndRerun = async (e) => {
    e.preventDefault();
    if (!selected || !reqDraft) return;
    setBusy(true);
    try {
      const payload = {
        mode: reqDraft.mode,
        soc_date: reqDraft.soc_date,
        duration_months: reqDraft.duration_months ? Number(reqDraft.duration_months) : null,
        duration_days: reqDraft.duration_days ? Number(reqDraft.duration_days) : null,
        schedule_type: reqDraft.schedule_type,
        weekday_timing: reqDraft.weekday_timing,
        weekend_timing: reqDraft.weekend_timing,
        sync_session_days: reqDraft.sync_session_days,
        async_session_days: reqDraft.async_session_days,
      };
      if (!payload.duration_months && !payload.duration_days) {
        throw new Error('Please enter a Duration (either Months or Days).');
      }
      const patchRes = await fetch(`${API}/requests/${selected.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!patchRes.ok) throw new Error(await patchRes.text());
      const runRes = await fetch(`${API}/requests/${selected.id}/run`, { method: 'POST' });
      if (!runRes.ok) throw new Error(await runRes.text());
      flash('ok', 'Request updated and queued to re-run.');
      setEditReqOpen(false);
      setTimeout(async () => {
        await refresh();
        await openDetails(selected.id);
      }, 1500);
    } catch (err) {
      flash('err', `Update failed: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const saveSessionEdit = async (sessionId) => {
    const patch = edits[sessionId];
    if (!patch) return;
    try {
      const res = await fetch(`${API}/sessions/${sessionId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (!res.ok) throw new Error(await res.text());
      flash('ok', 'Session updated in database.');
      const detRes = await fetch(`${API}/requests/${selected.id}`);
      if (detRes.ok) setSelected(await detRes.json());
      setEdits((prev) => {
        const next = { ...prev };
        delete next[sessionId];
        return next;
      });
    } catch (err) {
      flash('err', err.message);
    }
  };

  const moduleGroups = useMemo(() => {
    const map = {};
    for (const s of selected?.sessions || []) {
      const key = s.module_code || selected?.course_name || 'GENERAL';
      if (!map[key]) map[key] = [];
      map[key].push(s);
    }
    return map;
  }, [selected]);

  const moduleKeys = Object.keys(moduleGroups);

  const learningDesignRows = useMemo(() => {
    return moduleKeys.map((modCode, idx) => {
      const sessions = moduleGroups[modCode] || [];
      const totals = { EL: 0, FC: 0, AS: 0, PP: 0, PI: 0, AP: 0, SA: 0 };
      let total = 0;
      for (const s of sessions) {
        const hrs = Number(s.duration_hours || 0);
        const t = (s.session_type || '').toUpperCase();
        if (t in totals) totals[t] += hrs;
        total += hrs;
      }
      return {
        slNo: idx + 1,
        modCode,
        modName: sessions[0]?.module_name || modCode,
        count: sessions.length,
        soc: sessions[0]?.date || '—',
        eoc: sessions[sessions.length - 1]?.date || '—',
        ...totals,
        total,
      };
    });
  }, [moduleGroups, moduleKeys]);

  const activeRows = rows.filter((r) => r.status !== 'ARCHIVED');
  const archivedCount = rows.filter((r) => r.status === 'ARCHIVED').length;
  const visibleRows = showArchived ? rows : activeRows;
  const scheduledCount = activeRows.filter((r) => r.status === 'SCHEDULED').length;
  const reviewCount = activeRows.filter((r) => r.status === 'REVIEW_REQUIRED' || r.status === 'FAILED').length;
  const missingTopics = activeQual?.missing_topic_modules || [];
  const qualReady = Boolean(activeQual && activeQual.module_count > 0 && missingTopics.length === 0);
  const countryEntries = Object.entries(stats.holiday_countries || {});
  const totalQualHours = (activeQual?.modules || []).reduce((sum, m) => sum + Number(m.total_hours || 0), 0);

  if (!user) {
    return (
      <div className="login-page">
        <div className="login-card">
          <img src="/Lithan_C2S.png" alt="Lithan C2S" className="login-logo" />
          <h1>Scheduler Agent</h1>
          <p className="login-sub">Cohort Planning</p>

          {loginError && <div className="notice err" style={{ marginBottom: 14 }}>{loginError}</div>}

          <form onSubmit={handleLogin} className="login-form">
            <div className="form-field">
              <label>Username</label>
              <input
                autoFocus
                required
                value={loginUsername}
                onChange={(e) => setLoginUsername(e.target.value)}
                placeholder="Enter username"
              />
            </div>
            <div className="form-field">
              <label>Password</label>
              <input
                type="password"
                required
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
                placeholder="Enter password"
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={loginBusy} style={{ width: '100%', marginTop: 6 }}>
              {loginBusy ? 'Signing in…' : 'Sign In'}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <img src="/Lithan_C2S.png" alt="Lithan C2S" className="brand-logo" />
          <div className="brand-text">
            <strong>Scheduler Agent</strong>
            <span>Cohort Planning</span>
          </div>
        </div>

        <nav className="nav">
          <button
            className={`nav-btn ${view === 'dashboard' || view === 'detail' ? 'active' : ''}`}
            onClick={() => setView('dashboard')}
          >
            <span>Control Room</span>
            <span className="nav-count">{rows.length}</span>
          </button>
          {isPM && (
            <button className={`nav-btn ${view === 'create' ? 'active' : ''}`} onClick={openWizard}>
              <span>Scheduler Agent</span>
            </button>
          )}
        </nav>

        <div className="sidebar-footer">
          <div className="signed-user">
            <strong>{user.username}</strong>
            <span className="role-pill">{user.role}</span>
          </div>
          <div className="signed-role-label">{user.display_name}</div>
          <button type="button" className="logout-btn" onClick={handleLogout}>
            Sign Out
          </button>
          <div className="engine-status">
            <span className={`status-dot ${apiOnline ? '' : 'offline'}`} />
            {apiOnline ? 'API Connected (:9090)' : 'API Offline'}
          </div>
        </div>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <div>
            <div className="eyebrow">Scheduler Agent</div>
            <h1>
              {view === 'dashboard' && 'Control Room'}
              {view === 'detail' && `${selected?.course_name || selected?.module_code || 'Schedule'} — Details`}
              {view === 'create' && 'Scheduler Agent'}
            </h1>
          </div>
          <div className="topbar-actions">
            <button className="btn btn-outline" onClick={refresh}>Refresh</button>
            {isPM && view === 'dashboard' && (
              <button className="btn btn-gold" onClick={openWizard}>+ New Schedule</button>
            )}
          </div>
        </header>

        {notice && !(view === 'create' && notice.type === 'ok') && (
          <div className={`notice ${notice.type}`}>
            <span>{notice.text}</span>
            <button onClick={() => setNotice(null)}>✕</button>
          </div>
        )}

        {view === 'dashboard' && (
          <>
            <div className="kpi-grid kpi-grid-3">
              <div className="kpi-card">
                <div className="kpi-label">TOTAL SCHEDULE REQUEST</div>
                <div className="kpi-value">{activeRows.length}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Scheduled</div>
                <div className="kpi-value">{scheduledCount}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Needs Review</div>
                <div className="kpi-value">{reviewCount}</div>
              </div>
            </div>

            <section className="card">
              <div className="card-head">
                <div>
                  <h2>Scheduling Requests</h2>
                </div>
                {isPM && archivedCount > 0 && (
                  <button
                    type="button"
                    className={`btn btn-sm ${showArchived ? 'btn-gold' : 'btn-outline'}`}
                    onClick={() => setShowArchived((v) => !v)}
                  >
                    {showArchived ? 'Hide Archived' : `Show Archived (${archivedCount})`}
                  </button>
                )}
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Cohort / Module</th>
                      <th>Mode</th>
                      <th>SOC</th>
                      <th>EOC</th>
                      <th>Duration</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleRows.map((r) => {
                      const displayCode = formatCohortCode(r.course_name || r.module_code, r.soc_date);
                      return (
                        <tr key={r.id} className={r.status === 'ARCHIVED' ? 'archived-row' : ''}>
                          <td>
                            <span className="cell-title">{displayCode}</span>
                            <span className="cell-sub">{r.request_type}</span>
                          </td>
                          <td>{r.mode || 'Full-Time'}</td>
                          <td>{r.soc_date}</td>
                          <td>{r.eoc_date || '—'}</td>
                          <td>{r.duration_days ? `${r.duration_days} days` : `${r.duration_months} mo.`}</td>
                          <td><span className={`badge ${r.status.toLowerCase()}`}>{r.status}</span></td>
                          <td>
                            <div className="row-actions">
                              <button className="btn btn-primary btn-sm" onClick={() => openDetails(r.id)}>
                                View
                              </button>
                              {isPM && r.status === 'SCHEDULED' && (
                                <button className="btn btn-outline btn-sm" onClick={() => archiveRequest(r.id)}>
                                  Archive
                                </button>
                              )}
                              {isPM && r.status === 'ARCHIVED' && (
                                <button className="btn btn-gold btn-sm" onClick={() => restoreRequest(r.id)}>
                                  Restore
                                </button>
                              )}
                              {isPM && (r.status === 'REVIEW_REQUIRED' || r.status === 'FAILED') && (
                                <>
                                  <button className="btn btn-gold btn-sm" onClick={() => rerunRequest(r.id)}>
                                    Re-run
                                  </button>
                                  <button className="btn btn-danger-outline btn-sm" onClick={() => deleteRequest(r.id, displayCode)}>
                                    Delete
                                  </button>
                                </>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                    {!visibleRows.length && (
                      <tr><td colSpan="7" className="empty-cell">No requests yet. Click <b>+ New Schedule</b> to start.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}

        {isPM && view === 'create' && (
          <>
            <div className="wizard-stepper">
              {WIZARD_STEPS.map((s) => {
                const isActive = step === s.num;
                const isDone =
                  (s.num === 1 && activeQual && activeQual.module_count > 0) ||
                  (s.num === 2 && qualReady) ||
                  (s.num === 3 && countryEntries.length > 0 && selectedCountry && selectedCountry !== '__NEW__');
                return (
                  <button
                    key={s.num}
                    type="button"
                    className={`wizard-step ${isActive ? 'active' : ''} ${isDone ? 'done' : ''}`}
                    onClick={() => setStep(s.num)}
                  >
                    <span className="wizard-step-title">{s.title}</span>
                    {isDone && !isActive && <span className="wizard-step-check" aria-label="Ready">✓</span>}
                  </button>
                );
              })}
            </div>

            {step === 1 && (
              <section className="card">
                <div className="card-head">
                  <div>
                    <h2>Qualification &amp; Modules</h2>
                    <p>Select an existing qualification to reuse its modules, or create a new one and upload its Modules CSV.</p>
                  </div>
                  <button type="button" className="btn btn-outline btn-sm" onClick={() => window.open(`${API}/templates/modules`)}>
                    Download Modules Template
                  </button>
                </div>

                <div className="form-field" style={{ marginBottom: 14 }}>
                  <label>Select Existing Qualification</label>
                  <select
                    value={form.course_name}
                    onChange={(e) => setForm((f) => ({ ...f, request_type: 'QUALIFICATION', course_name: e.target.value }))}
                  >
                    <option value="">— Choose a qualification —</option>
                    {qualifications.map((q) => (
                      <option key={q.id} value={q.code}>
                        {q.code} — {q.name} ({q.module_count} modules)
                      </option>
                    ))}
                  </select>
                </div>

                <form className="qual-create-bar" onSubmit={createQualification}>
                  <input
                    placeholder="Or new Qualification Code (e.g. ADAP-FDAD)"
                    value={newQualCode}
                    onChange={(e) => setNewQualCode(e.target.value)}
                    required
                  />
                  <input
                    placeholder="Qualification Name (optional)"
                    value={newQualName}
                    onChange={(e) => setNewQualName(e.target.value)}
                  />
                  <button type="submit" className="btn btn-primary btn-sm">+ Create</button>
                </form>

                {activeQual && (
                  <div className="wizard-panel">
                    <div className="wizard-panel-head">
                      <div>
                        <strong>{activeQual.code}</strong> — {activeQual.name}
                        <span className="db-pill">{activeQual.module_count} modules • {totalQualHours.toFixed(1)} hrs</span>
                      </div>
                      <div className="export-group">
                        {activeQual.modules?.length > 0 && (
                          <>
                            <button
                              type="button"
                              className={`btn btn-sm ${moduleEditMode ? 'btn-gold' : 'btn-outline'}`}
                              onClick={() => {
                                setModuleEditMode((v) => !v);
                                setModuleEdits({});
                              }}
                            >
                              {moduleEditMode ? 'Done Editing' : 'Edit Mode'}
                            </button>
                            <button
                              type="button"
                              className="btn btn-outline btn-sm"
                              disabled
                              title="Delete Mode is currently disabled"
                            >
                              Delete Mode
                            </button>
                          </>
                        )}
                        <label className="btn btn-outline btn-sm file-btn">
                          {activeQual.module_count > 0 ? 'Update Modules CSV' : 'Import Modules CSV'}
                          <input type="file" accept=".csv,.xlsx" onChange={uploadModules} hidden />
                        </label>
                      </div>
                    </div>

                    {activeQual.modules?.length > 0 ? (
                      <div className="table-wrap">
                        <table>
                          <thead>
                            <tr>
                              <th>Order</th>
                              <th>Module Code</th>
                              <th>Module Name</th>
                              <th>Duration Days</th>
                              <th>Total Learning Hours</th>
                              <th>Topics</th>
                              {moduleEditMode && <th>Save</th>}
                            </tr>
                          </thead>
                          <tbody>
                            {activeQual.modules.map((m) => {
                              const draft = moduleEdits[m.id] || {};
                              const updateDraft = (k, v) =>
                                setModuleEdits((prev) => ({ ...prev, [m.id]: { ...prev[m.id], [k]: v } }));
                              return (
                                <tr key={m.module_code}>
                                  <td className="center-cell">
                                    {moduleEditMode ? (
                                      <input
                                        className="inline-input"
                                        type="number"
                                        min="1"
                                        style={{ width: 56 }}
                                        defaultValue={m.module_order}
                                        onChange={(e) => updateDraft('module_order', e.target.value)}
                                      />
                                    ) : `M${m.module_order}`}
                                  </td>
                                  <td className="cell-title">{m.module_code}</td>
                                  <td style={{ minWidth: 220 }}>
                                    {moduleEditMode ? (
                                      <input
                                        className="inline-input"
                                        defaultValue={m.module_name}
                                        onChange={(e) => updateDraft('module_name', e.target.value)}
                                      />
                                    ) : m.module_name}
                                  </td>
                                  <td className="center-cell">
                                    {moduleEditMode ? (
                                      <input
                                        className="inline-input"
                                        type="number"
                                        min="1"
                                        style={{ width: 68 }}
                                        defaultValue={m.duration_days ?? ''}
                                        onChange={(e) => updateDraft('duration_days', e.target.value)}
                                      />
                                    ) : (m.duration_days ?? '—')}
                                  </td>
                                  <td className="center-cell">
                                    {moduleEditMode ? (
                                      <input
                                        className="inline-input"
                                        type="number"
                                        step="0.5"
                                        style={{ width: 80 }}
                                        defaultValue={Number(m.total_hours || 0)}
                                        onChange={(e) => updateDraft('total_hours', e.target.value)}
                                      />
                                    ) : Number(m.total_hours || 0).toFixed(1)}
                                  </td>
                                  <td className="center-cell">
                                    <span className={`badge ${m.topic_count > 0 ? 'scheduled' : 'review_required'}`}>
                                      {m.topic_count > 0 ? `${m.topic_count} topics` : 'Missing'}
                                    </span>
                                  </td>
                                  {moduleEditMode && (
                                    <td className="center-cell">
                                      <button
                                        type="button"
                                        className="btn btn-primary btn-sm"
                                        disabled={!Object.keys(draft).length}
                                        onClick={() => saveModuleEdit(m.id)}
                                      >
                                        Save
                                      </button>
                                    </td>
                                  )}
                                </tr>
                              );
                            })}
                          </tbody>
                          <tfoot>
                            <tr className="summary-total-row">
                              <td colSpan="3" style={{ textAlign: 'right' }}><b>Total</b></td>
                              <td className="center-cell">
                                <b>{activeQual.modules.reduce((sum, m) => sum + Number(m.duration_days || 0), 0)}</b>
                              </td>
                              <td className="center-cell">
                                <b>{totalQualHours.toFixed(1)} hrs</b>
                              </td>
                              <td colSpan={moduleEditMode ? 2 : 1} />
                            </tr>
                          </tfoot>
                        </table>
                      </div>
                    ) : (
                      <div className="empty-cell">No modules imported yet for <b>{activeQual.code}</b>. Click <b>Import Modules CSV</b> above.</div>
                    )}
                  </div>
                )}

                <div className="wizard-footer">
                  <span className="wizard-hint">
                    If module sequence and learning hours are unchanged, you can reuse the existing template and continue.
                  </span>
                  <button type="button" className="btn btn-primary" disabled={!activeQual} onClick={() => setStep(2)}>
                    Next: Topics Master →
                  </button>
                </div>
              </section>
            )}

            {step === 2 && (
              <section className="card">
                <div className="card-head">
                  <div>
                    <h2>Topics Master {activeQual ? `(${activeQual.code})` : ''}</h2>
                    <p>Review or edit existing topics per module, or upload an updated Topics Master CSV.</p>
                  </div>
                  <div className="export-group">
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => window.open(`${API}/templates/topics`)}>
                      Download Topics Template
                    </button>
                    <label className="btn btn-primary btn-sm file-btn">
                      Import Topics CSV
                      <input type="file" accept=".csv,.xlsx" onChange={uploadTopics} hidden />
                    </label>
                  </div>
                </div>

                {activeQual?.modules?.length ? (
                  <>
                    <div className="module-tabs">
                      {activeQual.modules.map((m) => (
                        <button
                          key={m.module_code}
                          type="button"
                          className={`tab-btn ${selectedTopicMod === m.module_code ? 'active' : ''} ${m.topic_count === 0 ? 'tab-warn' : ''}`}
                          onClick={() => setSelectedTopicMod(m.module_code)}
                        >
                          {m.module_code} ({m.topic_count})
                        </button>
                      ))}
                    </div>

                    {selectedTopicMod && (
                      <div className="wizard-panel">
                        <div className="wizard-panel-head">
                          <strong>{selectedTopicMod} — {topicRows.length} topic rows</strong>
                          {topicRows.length > 0 && (
                            <div className="export-group">
                              <button
                                type="button"
                                className={`btn btn-sm ${topicEditMode ? 'btn-gold' : 'btn-outline'}`}
                                onClick={() => setTopicEditMode((v) => !v)}
                              >
                                {topicEditMode ? 'Done Editing' : 'Edit Mode'}
                              </button>
                              <button
                                type="button"
                                className="btn btn-outline btn-sm"
                                disabled
                                title="Delete Mode is currently disabled"
                              >
                                Delete Mode
                              </button>
                            </div>
                          )}
                        </div>
                        {loadingTopics ? (
                          <div className="empty-cell">Loading topics…</div>
                        ) : topicRows.length > 0 ? (
                          <div className="table-wrap">
                            <table>
                              <thead>
                                <tr>
                                  <th>Day</th>
                                  <th>Code</th>
                                  <th>Type</th>
                                  <th>Mode</th>
                                  <th>Topic Details</th>
                                  <th>Hrs</th>
                                  <th>Role</th>
                                  {topicEditMode && <th>Save</th>}
                                </tr>
                              </thead>
                              <tbody>
                                {topicRows.map((t) => {
                                  const draft = topicEdits[t.id] || {};
                                  const updateDraft = (k, v) =>
                                    setTopicEdits((prev) => ({ ...prev, [t.id]: { ...prev[t.id], [k]: v } }));
                                  return (
                                    <tr key={t.id}>
                                      <td className="center-cell">{t.session_day}</td>
                                      <td>{t.session_code || '—'}</td>
                                      <td className="center-cell">{t.session_type}</td>
                                      <td className="center-cell">
                                        <span className={`badge ${String(t.delivery_mode).toLowerCase()}`}>{t.delivery_mode}</span>
                                      </td>
                                      <td style={{ minWidth: 240 }}>
                                        {topicEditMode ? (
                                          <input className="inline-input" defaultValue={t.topic_details} onChange={(e) => updateDraft('topic_details', e.target.value)} />
                                        ) : t.topic_details}
                                      </td>
                                      <td className="center-cell">
                                        {topicEditMode ? (
                                          <input className="inline-input" type="number" step="0.5" defaultValue={t.duration_hours} onChange={(e) => updateDraft('duration_hours', e.target.value)} />
                                        ) : t.duration_hours}
                                      </td>
                                      <td className="center-cell">
                                        {topicEditMode ? (
                                          <input className="inline-input" defaultValue={t.faculty_role || ''} onChange={(e) => updateDraft('faculty_role', e.target.value)} />
                                        ) : (t.faculty_role || '—')}
                                      </td>
                                      {topicEditMode && (
                                        <td className="center-cell">
                                          <button
                                            type="button"
                                            className="btn btn-primary btn-sm"
                                            disabled={!Object.keys(draft).length}
                                            onClick={() => saveTopicEdit(t.id)}
                                          >
                                            Save
                                          </button>
                                        </td>
                                      )}
                                    </tr>
                                  );
                                })}
                              </tbody>
                            </table>
                          </div>
                        ) : (
                          <div className="empty-cell">
                            No Topics Master rows for <b>{selectedTopicMod}</b>. Click <b>Import Topics CSV</b> above.
                          </div>
                        )}
                      </div>
                    )}
                  </>
                ) : (
                  <div className="empty-cell">Go back to Step 1 and select a qualification with modules.</div>
                )}

                <div className="wizard-footer">
                  <button type="button" className="btn btn-outline" onClick={() => setStep(1)}>← Back</button>
                  <span className="wizard-hint">
                    {missingTopics.length > 0
                      ? `Missing topics for: ${missingTopics.join(', ')}`
                      : 'All modules have Topics Master loaded.'}
                  </span>
                  <button type="button" className="btn btn-primary" onClick={() => setStep(3)}>
                    Next: Country &amp; Holidays →
                  </button>
                </div>
              </section>
            )}

            {step === 3 && (
              <section className="card">
                <div className="card-head">
                  <div>
                    <h2>Country &amp; Public Holidays</h2>
                    <p>Country-level data — shared across all qualifications running in the same country.</p>
                  </div>
                  <div className="export-group">
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => window.open(`${API}/templates/holidays`)}>
                      Download Holidays Template
                    </button>
                    <label className="btn btn-primary btn-sm file-btn">
                      Import Holidays CSV / Excel
                      <input type="file" accept=".csv,.xlsx" onChange={uploadHolidays} hidden />
                    </label>
                  </div>
                </div>

                <div className="form-grid" style={{ marginBottom: 16 }}>
                  <div className="form-field">
                    <label>Country</label>
                    <select value={selectedCountry} onChange={(e) => setSelectedCountry(e.target.value)}>
                      <option value="">— Select a country —</option>
                      {countryEntries.map(([code, cnt]) => (
                        <option key={code} value={code}>
                          {code} — {cnt} public holidays loaded
                        </option>
                      ))}
                      <option value="__NEW__">+ Add / Import New Country</option>
                    </select>
                  </div>
                  {selectedCountry === '__NEW__' && (
                    <div className="form-field">
                      <label>New Country Code</label>
                      <input
                        placeholder="e.g. MY, MM, IN, PH"
                        value={newCountryCode}
                        onChange={(e) => setNewCountryCode(e.target.value)}
                      />
                    </div>
                  )}
                </div>

                {selectedCountry && selectedCountry !== '__NEW__' && holidayPreview.length > 0 && (
                  <div className="wizard-panel">
                    <div className="wizard-panel-head">
                      <strong>{selectedCountry} — {holidayPreview.length} holidays loaded (reusable for same country)</strong>
                    </div>
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>Date</th>
                            <th>Public Holiday</th>
                            <th>Country</th>
                          </tr>
                        </thead>
                        <tbody>
                          {holidayPreview.slice(0, 12).map((h, i) => (
                            <tr key={`${h.date}-${i}`}>
                              <td>{formatShortDate(h.date)}</td>
                              <td>{h.name}</td>
                              <td>{h.country_code}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {holidayPreview.length > 12 && (
                      <div className="table-note">Showing first 12 of {holidayPreview.length} holidays in database.</div>
                    )}
                  </div>
                )}

                {selectedCountry === '__NEW__' && (
                  <div className="readiness-box warn">
                    Download the Holidays template above, fill in the new country&apos;s dates (with the Country column set), and click <b>Import Holidays CSV / Excel</b>.
                  </div>
                )}

                <div className="wizard-footer">
                  <button type="button" className="btn btn-outline" onClick={() => setStep(2)}>← Back</button>
                  <button type="button" className="btn btn-primary" onClick={() => setStep(4)}>
                    Next: Schedule Planning →
                  </button>
                </div>
              </section>
            )}

            {step === 4 && (
              <section className="card">
                <div className="card-head">
                  <div>
                    <h2>Schedule Planning</h2>
                    <p>Configure cohort timing rules and generate the schedule.</p>
                  </div>
                </div>

                <div className={`readiness-box ${form.request_type !== 'QUALIFICATION' || qualReady ? 'ok' : 'warn'}`} style={{ marginBottom: 18 }}>
                  <div className="readiness-head">
                    <strong>
                      {form.request_type === 'QUALIFICATION'
                        ? `Qualification: ${activeQual?.code || 'None selected'}`
                        : `Request Type: ${form.request_type}`}
                    </strong>
                    <span className={`badge ${form.request_type !== 'QUALIFICATION' || qualReady ? 'scheduled' : 'review_required'}`}>
                      {form.request_type !== 'QUALIFICATION' || qualReady ? 'READY' : 'MISSING DATA'}
                    </span>
                  </div>
                  <div className="readiness-grid">
                    {form.request_type === 'QUALIFICATION' && activeQual && (
                      <>
                        <div><b>Modules:</b> {activeQual.module_count} ({totalQualHours.toFixed(1)} hrs)</div>
                        <div><b>Topics:</b> {activeQual.ready_modules_count}/{activeQual.module_count} modules ready</div>
                      </>
                    )}
                    <div>
                      <b>Country Holidays:</b> {selectedCountry && selectedCountry !== '__NEW__' ? `${selectedCountry} (${stats.holiday_countries?.[selectedCountry] || 0})` : 'Not selected'}
                    </div>
                  </div>
                  {form.request_type === 'QUALIFICATION' && missingTopics.length > 0 && (
                    <div className="readiness-missing">
                      Missing Topics Master for: {missingTopics.join(', ')} — go back to Step 2 to import them.
                    </div>
                  )}
                </div>

                <form className="form-grid" onSubmit={submitRequest}>
                  <div className="form-field">
                    <label>Request Type</label>
                    <select value={form.request_type} onChange={(e) => setField('request_type', e.target.value)}>
                      <option value="QUALIFICATION">Qualification (Multi-Module)</option>
                      <option value="COURSE">Course</option>
                      <option value="MODULE">Single Module</option>
                    </select>
                  </div>

                  <div className="form-field">
                    <label>Delivery Mode</label>
                    <select value={form.mode} onChange={(e) => setField('mode', e.target.value)}>
                      <option value="Full-Time">Full-Time</option>
                      <option value="Part-Time">Part-Time</option>
                      <option value="Workshop">Workshop</option>
                    </select>
                  </div>

                  {form.request_type === 'MODULE' && (
                    <div className="form-field full">
                      <label>Module Code</label>
                      <input required value={form.module_code} onChange={(e) => setField('module_code', e.target.value)} placeholder="e.g. CLAS-DSSC-AID" />
                    </div>
                  )}

                  {form.request_type === 'COURSE' && (
                    <div className="form-field full">
                      <label>Course Name</label>
                      <input required value={form.course_name} onChange={(e) => setField('course_name', e.target.value)} placeholder="e.g. PDDS-FT" />
                    </div>
                  )}

                  <div className="form-field">
                    <label>SOC Date</label>
                    <input type="date" required value={form.soc_date} onChange={(e) => setField('soc_date', e.target.value)} />
                  </div>

                  <div className="form-field">
                    <label>Schedule Type</label>
                    <select value={form.schedule_type} onChange={(e) => setField('schedule_type', e.target.value)}>
                      <option value="Weekdays">Weekdays</option>
                      <option value="Weekends">Weekends</option>
                      <option value="CUSTOM">Custom</option>
                    </select>
                  </div>

                  <div className="form-field">
                    <label>Duration (Months)</label>
                    <input
                      type="number"
                      min="1"
                      placeholder="Optional (e.g. 5)"
                      value={form.duration_months}
                      onChange={(e) => setForm((f) => ({ ...f, duration_months: e.target.value, duration_days: e.target.value ? '' : f.duration_days }))}
                    />
                  </div>

                  <div className="form-field">
                    <label>Duration (Days)</label>
                    <input
                      type="number"
                      min="1"
                      placeholder="Optional (e.g. 2)"
                      value={form.duration_days}
                      onChange={(e) => setForm((f) => ({ ...f, duration_days: e.target.value, duration_months: e.target.value ? '' : f.duration_months }))}
                    />
                  </div>

                  <div className="timing-section-title">Sync Session Timings</div>
                  <div className="form-field">
                    <label>Sync Weekday Timing</label>
                    <input value={form.sync_weekday_timing} onChange={(e) => setField('sync_weekday_timing', e.target.value)} placeholder="19:00-22:00" />
                  </div>
                  <div className="form-field">
                    <label>Sync Weekend Timing</label>
                    <input value={form.sync_weekend_timing} onChange={(e) => setField('sync_weekend_timing', e.target.value)} placeholder="14:00-17:00" />
                  </div>

                  <div className="timing-section-title">Async Session Timings</div>
                  <div className="form-field">
                    <label>Async Weekday Timing</label>
                    <input value={form.async_weekday_timing} onChange={(e) => setField('async_weekday_timing', e.target.value)} placeholder="10:00-18:00" />
                  </div>
                  <div className="form-field">
                    <label>Async Weekend Timing</label>
                    <input value={form.async_weekend_timing} onChange={(e) => setField('async_weekend_timing', e.target.value)} placeholder="09:00-13:00" />
                  </div>

                  <div className="form-field full">
                    <label>Permitted Sync Days</label>
                    <div className="day-row">
                      {WEEKDAYS.map((d) => (
                        <button key={d} type="button" className={`day-chip ${form.sync_session_days.includes(d) ? 'active' : ''}`} onClick={() => toggleDay('sync_session_days', d)}>
                          {d.slice(0, 3)}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="form-field full">
                    <label>Permitted Async Days</label>
                    <div className="day-row">
                      {WEEKDAYS.map((d) => (
                        <button key={d} type="button" className={`day-chip ${form.async_session_days.includes(d) ? 'active gold' : ''}`} onClick={() => toggleDay('async_session_days', d)}>
                          {d.slice(0, 3)}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="form-field full wizard-footer" style={{ borderTop: '1px solid #dfe4ec', paddingTop: 14 }}>
                    <button type="button" className="btn btn-outline" onClick={() => setStep(3)}>← Back</button>
                    <button
                      type="submit"
                      className="btn btn-primary"
                      disabled={busy || (form.request_type === 'QUALIFICATION' && !qualReady)}
                    >
                      {busy ? 'Creating…' : 'Generate Schedule'}
                    </button>
                  </div>
                </form>
              </section>
            )}
          </>
        )}

        {view === 'detail' && selected && (
          <>
            <div className="back-bar">
              <button className="btn btn-outline btn-sm" onClick={() => setView('dashboard')}>
                ← Back to Control Room
              </button>
            </div>

            <section className="card compliance-doc">
              <div className="compliance-banner">
                <img src="/Lithan_C2S.png" alt="Lithan C2S" className="compliance-logo" />
                <div>
                  <h2>{selected.course_name || selected.module_code}</h2>
                  <p>
                    {selected.request_type} • SOC {selected.soc_date} → EOC {selected.eoc_date || 'TBD'} •{' '}
                    {selected.sessions?.length || 0} sessions • {moduleKeys.length} modules
                  </p>
                </div>
                <div className="export-group">
                  {isPM && (
                    <>
                      <button
                        type="button"
                        className={`btn btn-sm ${editReqOpen ? 'btn-gold' : 'btn-outline'}`}
                        onClick={() => setEditReqOpen((v) => !v)}
                      >
                        {editReqOpen ? 'Close Edit Request' : 'Edit Request'}
                      </button>
                      <button
                        className={`btn btn-sm ${editMode ? 'btn-gold' : 'btn-outline'}`}
                        onClick={() => setEditMode((m) => !m)}
                      >
                        {editMode ? 'Done Editing' : 'Edit Mode'}
                      </button>
                    </>
                  )}
                  <button className="btn btn-primary btn-sm" onClick={() => window.open(`${API}/requests/${selected.id}/export?format=excel`)}>
                    Full Excel (.xlsx)
                  </button>
                  <button className="btn btn-gold btn-sm" onClick={() => window.open(`${API}/requests/${selected.id}/export?format=pdf`)}>
                    Full PDF (.pdf)
                  </button>
                  <button className="btn btn-outline btn-sm" onClick={() => window.open(`${API}/requests/${selected.id}/export?format=sms`)}>
                    SMS Import
                  </button>
                </div>
              </div>

              {editReqOpen && reqDraft && (
                <form className="wizard-panel form-grid" style={{ marginBottom: 16 }} onSubmit={saveRequestAndRerun}>
                  <div className="form-field">
                    <label>SOC Date</label>
                    <input type="date" required value={reqDraft.soc_date} onChange={(e) => setReqDraft((d) => ({ ...d, soc_date: e.target.value }))} />
                  </div>
                  <div className="form-field">
                    <label>Delivery Mode</label>
                    <select value={reqDraft.mode} onChange={(e) => setReqDraft((d) => ({ ...d, mode: e.target.value }))}>
                      <option value="Full-Time">Full-Time</option>
                      <option value="Part-Time">Part-Time</option>
                      <option value="Workshop">Workshop</option>
                    </select>
                  </div>
                  <div className="form-field">
                    <label>Duration (Months)</label>
                    <input
                      type="number"
                      min="1"
                      placeholder="Optional"
                      value={reqDraft.duration_months}
                      onChange={(e) => setReqDraft((d) => ({ ...d, duration_months: e.target.value, duration_days: e.target.value ? '' : d.duration_days }))}
                    />
                  </div>
                  <div className="form-field">
                    <label>Duration (Days)</label>
                    <input
                      type="number"
                      min="1"
                      placeholder="Optional"
                      value={reqDraft.duration_days}
                      onChange={(e) => setReqDraft((d) => ({ ...d, duration_days: e.target.value, duration_months: e.target.value ? '' : d.duration_months }))}
                    />
                  </div>
                  <div className="timing-section-title">Sync Session Timings</div>
                  <div className="form-field">
                    <label>Sync Weekday Timing</label>
                    <input value={reqDraft.weekday_timing} onChange={(e) => setReqDraft((d) => ({ ...d, weekday_timing: e.target.value }))} placeholder="19:00-22:00" />
                  </div>
                  <div className="form-field">
                    <label>Sync Weekend Timing</label>
                    <input value={reqDraft.weekend_timing} onChange={(e) => setReqDraft((d) => ({ ...d, weekend_timing: e.target.value }))} placeholder="14:00-17:00" />
                  </div>
                  <div className="timing-section-title">Async Session Timings</div>
                  <div className="form-field">
                    <label>Async Weekday Timing</label>
                    <input value={reqDraft.async_weekday_timing} onChange={(e) => setReqDraft((d) => ({ ...d, async_weekday_timing: e.target.value }))} placeholder="10:00-18:00" />
                  </div>
                  <div className="form-field">
                    <label>Async Weekend Timing</label>
                    <input value={reqDraft.async_weekend_timing} onChange={(e) => setReqDraft((d) => ({ ...d, async_weekend_timing: e.target.value }))} placeholder="09:00-13:00" />
                  </div>
                  <div className="form-field full">
                    <label>Permitted Sync Days</label>
                    <div className="day-row">
                      {WEEKDAYS.map((day) => {
                        const active = reqDraft.sync_session_days.includes(day);
                        return (
                          <button
                            key={day}
                            type="button"
                            className={`day-chip ${active ? 'active' : ''}`}
                            onClick={() => setReqDraft((d) => ({
                              ...d,
                              sync_session_days: active
                                ? d.sync_session_days.filter((x) => x !== day)
                                : [...d.sync_session_days, day],
                            }))}
                          >
                            {day.slice(0, 3)}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                  <div className="form-field full">
                    <label>Permitted Async Days</label>
                    <div className="day-row">
                      {WEEKDAYS.map((day) => {
                        const active = reqDraft.async_session_days.includes(day);
                        return (
                          <button
                            key={day}
                            type="button"
                            className={`day-chip ${active ? 'active gold' : ''}`}
                            onClick={() => setReqDraft((d) => ({
                              ...d,
                              async_session_days: active
                                ? d.async_session_days.filter((x) => x !== day)
                                : [...d.async_session_days, day],
                            }))}
                          >
                            {day.slice(0, 3)}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                  <div className="form-field full wizard-footer" style={{ marginTop: 4 }}>
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => setEditReqOpen(false)}>Cancel</button>
                    <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                      {busy ? 'Saving…' : 'Save & Re-run'}
                    </button>
                  </div>
                </form>
              )}

              <div className="module-tabs">
                <button
                  className={`tab-btn ${activeTab === 'QUALIFICATION' ? 'active' : ''}`}
                  onClick={() => setActiveTab('QUALIFICATION')}
                >
                  Qualification Summary
                </button>
                <button
                  className={`tab-btn ${activeTab === 'LEARNING_DESIGN' ? 'active' : ''}`}
                  onClick={() => setActiveTab('LEARNING_DESIGN')}
                >
                  Learning Design
                </button>
                {moduleKeys.map((mc) => (
                  <button
                    key={mc}
                    className={`tab-btn ${activeTab === mc ? 'active' : ''}`}
                    onClick={() => setActiveTab(mc)}
                  >
                    {mc} ({moduleGroups[mc].length})
                  </button>
                ))}
                <button
                  className={`tab-btn ${activeTab === 'LOGS' ? 'active' : ''}`}
                  onClick={() => setActiveTab('LOGS')}
                >
                  Agent Logs ({logs.length})
                </button>
              </div>

              {activeTab === 'QUALIFICATION' && (
                <div className="qual-summary-block">
                  <div className="qual-summary-header">
                    <div className="qual-summary-title">{selected.course_name || selected.module_code || 'Qualification Schedule'}</div>
                    <div className="qual-summary-intake">{formatIntakeLabel(selected.soc_date)}</div>
                  </div>
                  <div className="table-wrap compliance-table-wrap">
                    <table className="compliance-table qual-summary-table">
                      <thead>
                        <tr>
                          <th style={{ width: 110 }}>Module Order</th>
                          <th style={{ width: 165 }}>Module Code</th>
                          <th>Module Name</th>
                          <th style={{ width: 110 }}>SOC</th>
                          <th style={{ width: 110 }}>EOC</th>
                        </tr>
                      </thead>
                      <tbody>
                        {learningDesignRows.map((row) => (
                          <tr key={row.modCode}>
                            <td className="center-cell"><b>M{row.slNo}</b></td>
                            <td className="cell-title center-cell">{row.modCode}</td>
                            <td>{row.modName}</td>
                            <td className="center-cell">{formatShortDate(row.soc)}</td>
                            <td className="center-cell">{formatShortDate(row.eoc)}</td>
                          </tr>
                        ))}
                        {!learningDesignRows.length && (
                          <tr><td colSpan="5" className="empty-cell">No modules scheduled yet.</td></tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {activeTab === 'LEARNING_DESIGN' && (
                <div className="learning-design-wrap">
                  <table className="compliance-table learning-design-table">
                    <thead>
                      <tr>
                        <th className="ld-sl">Sl No</th>
                        <th className="ld-name">Module Names</th>
                        <th className="ld-code">Module Code</th>
                        <th className="ld-date">SOC</th>
                        <th className="ld-date">EOC</th>
                        {COMPLIANCE_ACTIVITY_COLS.map((c) => <th key={c.key} className="ld-hrs">{c.label}</th>)}
                        <th className="ld-total">Total Hours</th>
                      </tr>
                    </thead>
                    <tbody>
                      {learningDesignRows.map((row) => (
                        <tr key={row.modCode}>
                          <td className="center-cell">{row.slNo}</td>
                          <td className="ld-name-cell">{row.modName}</td>
                          <td className="cell-title center-cell">{row.modCode}</td>
                          <td className="center-cell">{formatShortDate(row.soc)}</td>
                          <td className="center-cell">{formatShortDate(row.eoc)}</td>
                          {COMPLIANCE_ACTIVITY_COLS.map((c) => (
                            <td key={c.key} className="center-cell">{row[c.key].toFixed(1)}</td>
                          ))}
                          <td className="center-cell"><b>{row.total.toFixed(1)}</b></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {activeTab === 'LOGS' && (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr><th>Agent</th><th>Action</th><th>Outcome</th><th>Details</th></tr>
                    </thead>
                    <tbody>
                      {logs.map((l, i) => (
                        <tr key={i}>
                          <td className="cell-title">{l.agent}</td>
                          <td>{l.action}</td>
                          <td><span className={`badge ${l.outcome.toLowerCase()}`}>{l.outcome}</span></td>
                          <td>{l.details || '—'}</td>
                        </tr>
                      ))}
                      {!logs.length && <tr><td colSpan="4" className="empty-cell">No execution logs yet.</td></tr>}
                    </tbody>
                  </table>
                </div>
              )}

              {moduleKeys.includes(activeTab) && (
                <div className="compliance-module-block">
                  <div className="module-toolbar">
                    <div className="module-meta">
                      <span className="module-meta-title">CLASS SCHEDULE — {activeTab}</span>
                      <span className="module-meta-sub">
                        {moduleGroups[activeTab][0]?.module_name || activeTab} • {moduleGroups[activeTab].length} sessions
                      </span>
                    </div>
                    <div className="export-group">
                      <button
                        className="btn btn-primary btn-sm"
                        onClick={() => window.open(`${API}/requests/${selected.id}/export?format=excel&module_code=${encodeURIComponent(activeTab)}`)}
                      >
                        Download Module Excel
                      </button>
                      <button
                        className="btn btn-gold btn-sm"
                        onClick={() => window.open(`${API}/requests/${selected.id}/export?format=pdf&module_code=${encodeURIComponent(activeTab)}`)}
                      >
                        Download Module PDF
                      </button>
                      <button
                        className="btn btn-outline btn-sm"
                        onClick={() => window.open(`${API}/requests/${selected.id}/export?format=sms&module_code=${encodeURIComponent(activeTab)}`)}
                      >
                        Module SMS Import
                      </button>
                    </div>
                  </div>
                  <div className="table-wrap compliance-table-wrap">
                    <table className="compliance-table">
                      <thead>
                        <tr>
                          <th>Session No</th>
                          <th>Session Type - Mode</th>
                          <th>Session Details</th>
                          <th>Duration Hrs</th>
                          <th>Faculty Name</th>
                          <th>Date</th>
                          <th>Day</th>
                          <th>Time</th>
                          {editMode && <th>Save</th>}
                        </tr>
                      </thead>
                      <tbody>
                        {moduleGroups[activeTab].map((s, idx) => {
                          const draft = edits[s.id] || {};
                          const updateDraft = (k, v) =>
                            setEdits((prev) => ({ ...prev, [s.id]: { ...prev[s.id], [k]: v } }));
                          const isSync = String(s.mode || '').toUpperCase() === 'SYNC';
                          const modeShort = isSync ? 'Sync' : 'Async';
                          const typeMode = s.session_type ? `${s.session_type}-${modeShort}` : modeShort;
                          const timeDisplay = isSync ? `${s.start_time} - ${s.end_time}` : 'Before Next Sync Session';
                          return (
                            <tr key={s.id || s.session_number}>
                              <td className="center-cell">{idx + 1}</td>
                              <td className="center-cell">
                                <span className={`badge ${isSync ? 'sync' : 'async'}`}>{typeMode}</span>
                              </td>
                              <td style={{ minWidth: 240 }}>
                                {editMode ? (
                                  <input className="inline-input" defaultValue={s.session_details || ''} onChange={(e) => updateDraft('session_details', e.target.value)} />
                                ) : (s.session_details || '—')}
                              </td>
                              <td className="center-cell">
                                {editMode ? (
                                  <input className="inline-input" type="number" step="0.5" defaultValue={s.duration_hours ?? ''} onChange={(e) => updateDraft('duration_hours', e.target.value)} />
                                ) : (s.duration_hours ?? '—')}
                              </td>
                              <td className="center-cell">
                                {editMode ? (
                                  <input className="inline-input" defaultValue={s.faculty_name || ''} onChange={(e) => updateDraft('faculty_name', e.target.value)} />
                                ) : (s.faculty_name || 'TBA')}
                              </td>
                              <td className="center-cell">{s.date}</td>
                              <td className="center-cell">{(s.day || '').slice(0, 3)}</td>
                              <td className="center-cell" style={{ minWidth: isSync && editMode ? 150 : 140 }}>
                                {editMode && isSync ? (
                                  <div className="time-edit-pair">
                                    <input className="inline-input" defaultValue={s.start_time} onChange={(e) => updateDraft('start_time', e.target.value)} />
                                    <input className="inline-input" defaultValue={s.end_time} onChange={(e) => updateDraft('end_time', e.target.value)} />
                                  </div>
                                ) : timeDisplay}
                              </td>
                              {editMode && (
                                <td className="center-cell">
                                  <button
                                    className="btn btn-primary btn-sm"
                                    disabled={!Object.keys(draft).length}
                                    onClick={() => saveSessionEdit(s.id)}
                                  >
                                    Save
                                  </button>
                                </td>
                              )}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
