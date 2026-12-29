import React, { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import AdminDashboard from './AdminDashboard';
import ImportPreviewModal from './ImportPreviewModal';

// API base URL: prefers VITE_API_URL for separate deployments; falls back to localhost in dev or relative /api/v1.
const API =
  import.meta.env.VITE_API_URL ||
  (import.meta.env.DEV ? 'http://localhost:9090/api/v1' : '/api/v1');

/** Read the persisted JWT token from localStorage (returns empty string if absent). */
const getStoredToken = () => {
  try {
    return JSON.parse(localStorage.getItem('scheduler_user') || 'null')?.token || '';
  } catch {
    return '';
  }
};

/** Append ?token=... for browser download links that cannot attach Authorization headers. */
const authDownloadUrl = (url) => {
  const token = getStoredToken();
  if (!token) return url;
  const sep = url.includes('?') ? '&' : '?';
  return `${url}${sep}token=${encodeURIComponent(token)}`;
};

const openExport = (url) => window.open(authDownloadUrl(url));

/** Authenticated fetch wrapper that injects the Bearer JWT and signals expiry on HTTP 401. */
const authFetch = async (url, options = {}) => {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const res = await window.fetch(url, { ...options, headers });
  if (res.status === 401 && !String(url).includes('/auth/login')) {
    window.dispatchEvent(new Event('scheduler-auth-expired'));
  }
  return res;
};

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

const COUNTRY_LABELS = {
  SG: 'Singapore',
  MY: 'Malaysia',
  IN: 'India',
  MM: 'Myanmar',
  PH: 'Philippines',
  ID: 'Indonesia',
  VN: 'Vietnam',
  TH: 'Thailand',
  AU: 'Australia',
  UK: 'United Kingdom',
  US: 'United States',
};

const formatCountryLabel = (code) =>
  COUNTRY_LABELS[code] ? `${code} — ${COUNTRY_LABELS[code]}` : code;

/** Return true for synchronous modes (handles labels like KN-Sync, MS-Sync (M), SYNC). */
const isSyncMode = (mode) => {
  const u = String(mode || '').toUpperCase();
  return u.includes('SYNC') && !u.includes('ASYNC');
};

/**
 * Display label for the schedule "Session Type - Mode" column.
 * Prefers the exact Session Mode from Topics Master; falls back to "<type>-Sync/Async"
 * only for legacy rows that stored plain SYNC/ASYNC.
 */
const formatSessionTypeMode = (s) => {
  const raw = String(s?.mode || '').trim();
  const u = raw.toUpperCase();
  if (raw && u !== 'SYNC' && u !== 'ASYNC') return raw;
  const modeShort = isSyncMode(raw) ? 'Sync' : 'Async';
  return s?.session_type ? `${s.session_type}-${modeShort}` : modeShort;
};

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

function SmartImportPanel({ importType, title, placeholder, onConfirmImport, disabled, compact = false }) {
  const [file, setFile] = useState(null);
  const [userQuery, setUserQuery] = useState('');
  const [sheetName, setSheetName] = useState('');
  const [analysis, setAnalysis] = useState(null);
  const [mapping, setMapping] = useState({});
  const [busyAnalyze, setBusyAnalyze] = useState(false);
  const [busyImport, setBusyImport] = useState(false);
  const [localError, setLocalError] = useState('');

  const runAnalyze = async (overrideFile, overrideSheet) => {
    const f = overrideFile || file;
    if (!f) return;
    setBusyAnalyze(true);
    setLocalError('');
    try {
      const fd = new FormData();
      fd.append('file', f);
      fd.append('import_type', importType);
      if (overrideSheet !== undefined ? overrideSheet : sheetName) {
        fd.append('sheet_name', overrideSheet !== undefined ? overrideSheet : sheetName);
      }
      if (userQuery.trim()) {
        fd.append('user_query', userQuery.trim());
      }
      const res = await authFetch(`${API}/import/analyze`, { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not analyze file.');
      setAnalysis(data);
      setMapping(data.mapping || {});
      setSheetName(data.selected_sheet || '');
    } catch (err) {
      setLocalError(err.message);
      setAnalysis(null);
    } finally {
      setBusyAnalyze(false);
    }
  };

  const handleFileChange = (e) => {
    const picked = e.target.files?.[0] || null;
    setFile(picked);
    setAnalysis(null);
    setMapping({});
    setSheetName('');
    setLocalError('');
    if (picked) {
      runAnalyze(picked, '');
    }
  };

  const handleSheetChange = (nextSheet) => {
    setSheetName(nextSheet);
    runAnalyze(file, nextSheet);
  };

  const missingRequired = (analysis?.required_fields || []).filter((f) => !mapping[f]);
  const allFields = analysis ? [...(analysis.required_fields || []), ...(analysis.optional_fields || [])] : [];

  const handleConfirm = async () => {
    if (!file || missingRequired.length > 0) return;
    setBusyImport(true);
    setLocalError('');
    try {
      await onConfirmImport(file, sheetName || null, mapping);
      setFile(null);
      setAnalysis(null);
      setMapping({});
      setUserQuery('');
      setSheetName('');
    } catch (err) {
      setLocalError(err.message);
    } finally {
      setBusyImport(false);
    }
  };

  const reset = () => {
    setFile(null);
    setAnalysis(null);
    setMapping({});
    setUserQuery('');
    setSheetName('');
    setLocalError('');
  };

  return (
    <div className={`smart-import-box ${compact ? 'compact' : ''}`}>
      <div className="smart-import-head">
        <div>
          {(!compact || title) && <strong>{title}</strong>}
          <span className="smart-badge">Groq AI Column Validation</span>
        </div>
        {analysis && (
          <button type="button" className="btn btn-outline btn-sm" onClick={reset}>
            Clear
          </button>
        )}
      </div>

      <div className={`smart-import-controls ${compact ? 'compact' : ''}`}>
        <label className={`btn btn-outline btn-sm file-btn ${disabled ? 'disabled' : ''}`}>
          {file ? file.name : 'Choose CSV / Excel'}
          <input type="file" accept=".csv,.xlsx" onChange={handleFileChange} disabled={disabled} hidden />
        </label>
        <input
          className="smart-nlp-input"
          value={userQuery}
          onChange={(e) => setUserQuery(e.target.value)}
          placeholder={placeholder}
          disabled={disabled}
        />
        <button
          type="button"
          className="btn btn-primary btn-sm"
          disabled={!file || busyAnalyze || disabled}
          onClick={() => runAnalyze()}
        >
          {busyAnalyze ? 'Analyzing…' : 'Ask AI / Validate'}
        </button>
      </div>

      {localError && <div className="notice err" style={{ marginTop: 10, marginBottom: 0 }}>{localError}</div>}

      {analysis && (
        <div className="smart-result">
          <div className="smart-result-head">
            <div className="smart-result-meta">
              <span className={`badge ${missingRequired.length === 0 ? 'scheduled' : 'review_required'}`}>
                {analysis.exact_match
                  ? 'EXACT MATCH'
                  : analysis.provider === 'groq'
                    ? `GROQ AI (${analysis.model || 'LLM'})`
                    : 'SMART FALLBACK'}
              </span>
              <span><b>{analysis.row_count}</b> rows detected</span>
              {analysis.sheet_names?.length > 1 && (
                <select
                  className="smart-sheet-select"
                  value={sheetName}
                  onChange={(e) => handleSheetChange(e.target.value)}
                >
                  {analysis.sheet_names.map((sn) => (
                    <option key={sn} value={sn}>Sheet: {sn}</option>
                  ))}
                </select>
              )}
            </div>
            <button
              type="button"
              className="btn btn-gold btn-sm"
              disabled={busyImport || missingRequired.length > 0 || disabled}
              onClick={handleConfirm}
            >
              {busyImport ? 'Importing…' : 'Confirm & Import'}
            </button>
          </div>

          {analysis.notes && <div className="smart-notes">{analysis.notes}</div>}
          {(analysis.warnings || []).length > 0 && (
            <div className="smart-warnings">
              {analysis.warnings.map((w, i) => <div key={i}>• {w}</div>)}
            </div>
          )}

          <div className={`smart-map-grid ${compact ? 'compact' : ''}`}>
            {allFields.map((field) => {
              const isReq = (analysis.required_fields || []).includes(field);
              const isMissing = isReq && !mapping[field];
              return (
                <div key={field} className={`smart-map-item ${isMissing ? 'missing' : ''}`}>
                  <label>
                    {field}
                    {isReq && <span className="req-star">*</span>}
                  </label>
                  <select
                    value={mapping[field] || ''}
                    onChange={(e) => setMapping((prev) => ({ ...prev, [field]: e.target.value || null }))}
                  >
                    <option value="">— Not mapped —</option>
                    {(analysis.source_headers || []).map((h) => (
                      <option key={h} value={h}>{h}</option>
                    ))}
                  </select>
                </div>
              );
            })}
          </div>

          {missingRequired.length > 0 && (
            <div className="readiness-missing" style={{ color: '#9e2a2b', marginTop: 8 }}>
              Required fields still unmapped: {missingRequired.join(', ')}. Map them above or refine your instruction and click <b>Ask AI / Validate</b>.
            </div>
          )}
        </div>
      )}
    </div>
  );
}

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

  const isAdmin = user?.role === 'ADMIN';
  const isPM = user?.role === 'PM' || user?.role === 'ADMIN';
  const isLA = user?.role === 'LA';

  const [view, setView] = useState(() => (user?.role === 'ADMIN' ? 'admin' : 'dashboard')); // admin | dashboard | analytics | create | detail | faculty
  const [step, setStep] = useState(1); // 1..4 inside unified Scheduler Agent wizard
  const [showAiPanel, setShowAiPanel] = useState(true);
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

  // Step 3: Country & Holidays (CSV/Excel OR Groq AI)
  const [selectedCountry, setSelectedCountry] = useState('');
  const [selectedCountries, setSelectedCountries] = useState([]);
  const [newCountryCode, setNewCountryCode] = useState('');
  const [addingCountry, setAddingCountry] = useState(false);
  const [holidayPreview, setHolidayPreview] = useState([]);
  const [holidayFilterCountry, setHolidayFilterCountry] = useState('ALL');
  const [holidayFilterYear, setHolidayFilterYear] = useState('ALL');
  const [holidayEditMode, setHolidayEditMode] = useState(false);
  const [holidayEdits, setHolidayEdits] = useState({});
  const [newHolidayDraft, setNewHolidayDraft] = useState({ date: '', name: '', country_code: 'SG' });
  const [holidaySourceMode, setHolidaySourceMode] = useState('groq'); // groq | csv
  const [groqHolidayCountry, setGroqHolidayCountry] = useState('SG');
  const [groqHolidayYear, setGroqHolidayYear] = useState('2027');
  const [groqHolidayResult, setGroqHolidayResult] = useState(null);
  const [groqHolidayBusy, setGroqHolidayBusy] = useState(false);
  const [groqHolidayError, setGroqHolidayError] = useState('');

  // Control Room detail, analytics, faculty & filters
  const [showArchived, setShowArchived] = useState(false);
  const [analyticsIncludeArchived, setAnalyticsIncludeArchived] = useState(false);
  const [analyticsYear, setAnalyticsYear] = useState('ALL');
  const [analyticsDateBy, setAnalyticsDateBy] = useState('created'); // created | soc
  const [reqSearch, setReqSearch] = useState('');
  const [reqStatusFilter, setReqStatusFilter] = useState('ACTIVE'); // ACTIVE | ALL | SCHEDULED | REVIEW_REQUIRED | FAILED | ARCHIVED
  const [reqModeFilter, setReqModeFilter] = useState('ALL');
  const [reqCountryFilter, setReqCountryFilter] = useState('ALL');
  const [reqPage, setReqPage] = useState(1);
  const [reqPageSize, setReqPageSize] = useState(10);

  // Faculty Directory & Bulk Assign + Clash Detection
  const [facultyList, setFacultyList] = useState([]);
  const [facultyForm, setFacultyForm] = useState({ name: '', role: 'Lecturer', email: '' });
  const [facultyEditId, setFacultyEditId] = useState(null);
  const [facultyEditDraft, setFacultyEditDraft] = useState({});
  const [bulkLecturer, setBulkLecturer] = useState('');
  const [bulkMentor, setBulkMentor] = useState('');
  const [lecturerApplyTo, setLecturerApplyTo] = useState('all_sync'); // all_sync | selected
  const [mentorApplyTo, setMentorApplyTo] = useState('all_sync'); // all_sync | selected
  const [selectedSessionIds, setSelectedSessionIds] = useState([]);
  const [clashReport, setClashReport] = useState([]);
  const [pendingClashWarning, setPendingClashWarning] = useState(null);
  const [busyAssign, setBusyAssign] = useState(false);

  const [selected, setSelected] = useState(null);
  const [importPreview, setImportPreview] = useState(null);
  const [busyCommitImport, setBusyCommitImport] = useState(false);
  const [logs, setLogs] = useState([]);
  const [activeTab, setActiveTab] = useState('QUALIFICATION');
  const [editMode, setEditMode] = useState(false);
  const [edits, setEdits] = useState({});
  const [ldEdits, setLdEdits] = useState({});
  const [editReqOpen, setEditReqOpen] = useState(false);
  const [reqDraft, setReqDraft] = useState(null);

  const [form, setForm] = useState(INITIAL_FORM);

  const flash = (type, text) => setNotice({ type, text });

  const refresh = async () => {
    if (!getStoredToken()) return;
    try {
      const [reqRes, qualRes, statRes, facRes] = await Promise.all([
        authFetch(`${API}/requests`),
        authFetch(`${API}/qualifications`),
        authFetch(`${API}/stats`),
        authFetch(`${API}/faculty`),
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
      if (facRes.ok) {
        setFacultyList(await facRes.json());
      }
      setApiOnline(true);
    } catch {
      setApiOnline(false);
    }
  };

  useEffect(() => {
    const onExpired = () => {
      localStorage.removeItem('scheduler_user');
      setUser(null);
      setSelected(null);
      setLoginError('Session expired or unauthorized. Please sign in again.');
    };
    window.addEventListener('scheduler-auth-expired', onExpired);
    return () => window.removeEventListener('scheduler-auth-expired', onExpired);
  }, []);

  useEffect(() => {
    if (!user?.token) return;
    let active = true;
    authFetch(`${API}/auth/me`)
      .then(async (res) => {
        if (!active) return;
        if (res.ok) {
          const me = await res.json();
          setUser((prev) => {
            if (!prev) return prev;
            const merged = { ...prev, ...me };
            localStorage.setItem('scheduler_user', JSON.stringify(merged));
            return merged;
          });
          refresh();
        }
      })
      .catch(() => {});
    const timer = setInterval(refresh, 7000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [user?.token]);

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
      const res = await authFetch(`${API}/topics?module_code=${encodeURIComponent(modCode)}`);
      if (res.ok) setTopicRows(await res.json());
    } finally {
      setLoadingTopics(false);
    }
  };

  const topicSessionOffset = useMemo(() => {
    if (!activeQual?.modules?.length || !selectedTopicMod) return 0;
    let offset = 0;
    const sortedMods = [...activeQual.modules].sort(
      (a, b) => (a.module_order ?? 0) - (b.module_order ?? 0),
    );
    for (const m of sortedMods) {
      if (m.module_code === selectedTopicMod) break;
      offset += Number(m.topic_count || 0);
    }
    return offset;
  }, [activeQual, selectedTopicMod]);

  useEffect(() => {
    if (view === 'create' && step === 2 && selectedTopicMod) {
      loadTopicsForModule(selectedTopicMod);
      setTopicEditMode(false);
      setTopicEdits({});
    }
  }, [view, step, selectedTopicMod]);

  const loadHolidayPreview = async (countryFilter = holidayFilterCountry) => {
    try {
      const qs = countryFilter && countryFilter !== 'ALL'
        ? `?country_code=${encodeURIComponent(countryFilter)}`
        : '';
      const res = await authFetch(`${API}/holidays${qs}`);
      if (res.ok) setHolidayPreview(await res.json());
    } catch {
      setHolidayPreview([]);
    }
  };

  useEffect(() => {
    if (view === 'create' && step === 3) {
      loadHolidayPreview(holidayFilterCountry);
    }
  }, [view, step, holidayFilterCountry]);

  const holidayYears = useMemo(() => {
    const years = new Set();
    for (const h of holidayPreview) {
      if (h.date && h.date.length >= 4) years.add(h.date.slice(0, 4));
    }
    return Array.from(years).sort();
  }, [holidayPreview]);

  const filteredHolidays = useMemo(() => {
    if (holidayFilterYear === 'ALL') return holidayPreview;
    return holidayPreview.filter((h) => String(h.date || '').startsWith(holidayFilterYear));
  }, [holidayPreview, holidayFilterYear]);

  const saveHolidayEdit = async (holidayId) => {
    const draft = holidayEdits[holidayId];
    if (!draft) return;
    try {
      const res = await authFetch(`${API}/holidays/${holidayId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(draft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update holiday.');
      setHolidayEdits((prev) => {
        const next = { ...prev };
        delete next[holidayId];
        return next;
      });
      await loadHolidayPreview(holidayFilterCountry);
      await refresh();
      flash('ok', `Updated holiday: ${data.name || '(Unnamed)'} (${data.date}, ${data.country_code}).`);
    } catch (err) {
      flash('err', `Holiday update failed: ${err.message}`);
    }
  };

  const addSingleHoliday = async (e) => {
    e.preventDefault();
    if (!newHolidayDraft.date) {
      flash('err', 'Please choose a holiday date.');
      return;
    }
    try {
      const payload = {
        date: newHolidayDraft.date,
        name: newHolidayDraft.name.trim(),
        country_code: (newHolidayDraft.country_code || 'SG').trim().toUpperCase(),
      };
      const res = await authFetch(`${API}/holidays`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not add holiday.');
      setNewHolidayDraft((d) => ({ ...d, date: '', name: '' }));
      await loadHolidayPreview(holidayFilterCountry);
      await refresh();
      flash('ok', `Saved holiday: ${data.name || '(Unnamed)'} (${data.date}, ${data.country_code}).`);
    } catch (err) {
      flash('err', `Add holiday failed: ${err.message}`);
    }
  };

  const setField = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const toggleDay = (key, day) => {
    setField(key, form[key].includes(day) ? form[key].filter((d) => d !== day) : [...form[key], day]);
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoginBusy(true);
    setLoginError('');
    try {
      const res = await window.fetch(`${API}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: loginUsername, password: loginPassword }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Invalid username or password.');
      localStorage.setItem('scheduler_user', JSON.stringify(data));
      setUser(data);
      setLoginPassword('');
      setView(data.role === 'ADMIN' ? 'admin' : 'dashboard');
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
    setSelectedCountries([]);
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
      const res = await authFetch(`${API}/qualifications`, {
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

  const uploadModulesMapped = async (file, sheetName, mapping) => {
    if (!form.course_name) throw new Error('Select a qualification first.');
    const fd = new FormData();
    fd.append('file', file);
    if (sheetName) fd.append('sheet_name', sheetName);
    if (mapping) fd.append('mapping_json', JSON.stringify(mapping));
    const res = await authFetch(`${API}/qualifications/${encodeURIComponent(form.course_name)}/import-modules`, {
      method: 'POST',
      body: fd,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
    await refresh();
    flash('ok', `Imported ${data.imported_or_updated} modules into ${data.qualification}.`);
  };

  const uploadTopicsMapped = async (file, sheetName, mapping) => {
    const fd = new FormData();
    fd.append('file', file);
    if (sheetName) fd.append('sheet_name', sheetName);
    if (mapping) fd.append('mapping_json', JSON.stringify(mapping));
    const res = await authFetch(`${API}/topics/import`, { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
    await refresh();
    if (selectedTopicMod) await loadTopicsForModule(selectedTopicMod);
    flash('ok', `Imported ${data.imported} topics across ${(data.modules_updated || []).length} modules.`);
  };

  const openImportPreview = async ({ importType, file, targetCode = '', countryCode = '', defaultMode = 'upsert', onSaved }) => {
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    fd.append('import_type', importType);
    if (targetCode) fd.append('qualification_code', targetCode);
    if (countryCode) fd.append('country_code', countryCode);
    try {
      const res = await authFetch(`${API}/import/preview`, { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not preview import file.');
      setImportPreview({
        importType,
        file,
        data,
        importMode: defaultMode,
        targetCode,
        countryCode,
        onSaved,
      });
    } catch (err) {
      flash('err', `Preview failed: ${err.message}`);
    }
  };

  const confirmImportPreview = async () => {
    if (!importPreview) return;
    setBusyCommitImport(true);
    try {
      const { importType, file, importMode, targetCode, countryCode, onSaved } = importPreview;
      const fd = new FormData();
      fd.append('file', file);
      fd.append('import_mode', importMode);
      let url = '';
      if (importType === 'modules') {
        url = `${API}/qualifications/${encodeURIComponent(targetCode)}/import-modules`;
      } else if (importType === 'topics') {
        url = `${API}/topics/import`;
      } else if (importType === 'holidays') {
        url = `${API}/holidays/import`;
        if (countryCode) fd.append('country_code', countryCode);
      } else if (importType === 'faculty') {
        url = `${API}/faculty/import`;
      }
      const res = await authFetch(url, { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Import save failed.');
      setImportPreview(null);
      await refresh();
      if (onSaved) await onSaved(data);
    } catch (err) {
      flash('err', `Save failed: ${err.message}`);
    } finally {
      setBusyCommitImport(false);
    }
  };

  const uploadModules = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !form.course_name) return;
    await openImportPreview({
      importType: 'modules',
      file,
      targetCode: form.course_name,
      defaultMode: 'replace',
      onSaved: (data) => {
        flash('ok', `Modules saved (${data.imported ?? 0} new, ${data.updated ?? 0} updated, ${data.skipped ?? 0} skipped).`);
      },
    });
  };

  const saveModuleEdit = async (moduleId) => {
    const patch = moduleEdits[moduleId];
    if (!patch) return;
    try {
      const res = await authFetch(`${API}/modules/${moduleId}`, {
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

  const syncModuleDurations = async () => {
    if (!activeQual) return;
    try {
      const res = await authFetch(`${API}/qualifications/${encodeURIComponent(activeQual.code)}/sync-durations`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not sync duration days.');
      await refresh();
      flash('ok', `Synced duration days from Topics Master (${data.updated} module(s) updated).`);
    } catch (err) {
      flash('err', `Sync failed: ${err.message}`);
    }
  };

  const uploadTopics = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    await openImportPreview({
      importType: 'topics',
      file,
      defaultMode: 'replace',
      onSaved: async (data) => {
        if (selectedTopicMod) await loadTopicsForModule(selectedTopicMod);
        flash('ok', `Topics saved (${data.imported ?? 0} new, ${data.updated ?? 0} updated, ${data.skipped ?? 0} skipped) across ${(data.modules_updated || []).length} module(s).`);
      },
    });
  };

  const saveTopicEdit = async (topicId) => {
    const patch = topicEdits[topicId];
    if (!patch) return;
    try {
      const res = await authFetch(`${API}/topics/${topicId}`, {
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

  const uploadHolidaysMapped = async (file, sheetName, mapping) => {
    const targetCountry = (selectedCountry === '__NEW__' ? newCountryCode : selectedCountry).trim().toUpperCase() || 'SG';
    const fd = new FormData();
    fd.append('file', file);
    if (sheetName) fd.append('sheet_name', sheetName);
    if (mapping) fd.append('mapping_json', JSON.stringify(mapping));
    fd.append('country_code', targetCountry);
    const res = await authFetch(`${API}/holidays/import`, { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
    await refresh();
    const chosen = (data.countries && data.countries[0]) || targetCountry;
    setSelectedCountry(chosen);
    setSelectedCountries((prev) => Array.from(new Set([...prev, ...(data.countries || [chosen])])));
    setHolidayFilterCountry(chosen);
    setAddingCountry(false);
    await loadHolidayPreview(chosen);
    flash('ok', `Holidays saved: ${data.imported} new, ${data.updated} updated.`);
  };

  const uploadHolidays = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const cc = addingCountry ? newCountryCode.trim().toUpperCase() : (holidayFilterCountry !== 'ALL' ? holidayFilterCountry : '');
    await openImportPreview({
      importType: 'holidays',
      file,
      countryCode: cc,
      defaultMode: 'upsert',
      onSaved: async (data) => {
        const targetCountry = (data.countries && data.countries[0]) || cc;
        if (data.countries?.length) {
          setSelectedCountries((prev) => Array.from(new Set([...prev, ...data.countries])));
        }
        if (targetCountry && targetCountry !== 'ALL') {
          setSelectedCountry(targetCountry);
          setHolidayFilterCountry(targetCountry);
          setAddingCountry(false);
          await loadHolidayPreview(targetCountry);
        } else {
          await loadHolidayPreview(holidayFilterCountry);
        }
        flash('ok', `Holidays saved (${data.imported ?? 0} new, ${data.updated ?? 0} updated, ${data.skipped ?? 0} skipped).`);
      },
    });
  };

  const fetchHolidaysGroq = async () => {
    const countryInput = (selectedCountry && selectedCountry !== '__NEW__' ? selectedCountry : groqHolidayCountry).trim();
    if (!countryInput || !groqHolidayYear) {
      setGroqHolidayError('Please enter both Country and Year.');
      return;
    }
    setGroqHolidayBusy(true);
    setGroqHolidayError('');
    try {
      const res = await authFetch(`${API}/holidays/fetch-groq`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ country: countryInput, year: Number(groqHolidayYear) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Groq holiday lookup failed.');
      setGroqHolidayResult(data);
    } catch (err) {
      setGroqHolidayError(err.message);
      setGroqHolidayResult(null);
    } finally {
      setGroqHolidayBusy(false);
    }
  };

  const saveGroqHolidays = async () => {
    if (!groqHolidayResult?.holidays?.length) return;
    setGroqHolidayBusy(true);
    setGroqHolidayError('');
    try {
      const res = await authFetch(`${API}/holidays/save-batch`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ holidays: groqHolidayResult.holidays }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to save holidays.');
      await refresh();
      setSelectedCountry(groqHolidayResult.country_code);
      setSelectedCountries((prev) => Array.from(new Set([...prev, groqHolidayResult.country_code])));
      setHolidayFilterCountry(groqHolidayResult.country_code);
      setHolidayFilterYear(String(groqHolidayResult.year));
      setAddingCountry(false);
      await loadHolidayPreview(groqHolidayResult.country_code);
      setGroqHolidayResult(null);
      flash('ok', `Saved ${data.imported} new and ${data.updated} updated holidays for ${groqHolidayResult.country_code}.`);
    } catch (err) {
      setGroqHolidayError(err.message);
    } finally {
      setGroqHolidayBusy(false);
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
        holiday_countries: selectedCountries.length
          ? selectedCountries
          : (selectedCountry && selectedCountry !== '__NEW__' ? [selectedCountry] : []),
        weekday_timing: form.sync_weekday_timing,
        weekend_timing: form.sync_weekend_timing,
      };
      if (!payload.duration_months && !payload.duration_days) {
        throw new Error('Please enter a Duration (either Months or Days).');
      }
      const res = await authFetch(`${API}/requests`, {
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
      const res = await authFetch(`${API}/requests/${id}/run`, { method: 'POST' });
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
      const res = await authFetch(`${API}/requests/${id}/archive`, { method: 'POST' });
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
      const res = await authFetch(`${API}/requests/${id}/restore`, { method: 'POST' });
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
      const res = await authFetch(`${API}/requests/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || JSON.stringify(data));
      flash('ok', `Deleted draft request "${label}".`);
      await refresh();
    } catch (err) {
      flash('err', `Delete failed: ${err.message}`);
    }
  };

  const loadFacultyClashes = async (requestId) => {
    if (!requestId) {
      setClashReport([]);
      return;
    }
    try {
      const res = await authFetch(`${API}/requests/${requestId}/faculty-clashes`);
      if (res.ok) {
        const data = await res.json();
        setClashReport(data.clashes || []);
      }
    } catch {
      setClashReport([]);
    }
  };

  const addFacultyMember = async (e) => {
    e.preventDefault();
    const name = facultyForm.name.trim();
    if (!name) return;
    try {
      const res = await authFetch(`${API}/faculty`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          role: facultyForm.role,
          email: facultyForm.email.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not add faculty member.');
      setFacultyForm({ name: '', role: 'Lecturer', email: '' });
      await refresh();
      flash('ok', `Added faculty member: ${data.name} (${data.role}).`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveFacultyMember = async (id) => {
    try {
      const res = await authFetch(`${API}/faculty/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(facultyEditDraft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update faculty member.');
      setFacultyEditId(null);
      setFacultyEditDraft({});
      await refresh();
      flash('ok', 'Faculty member updated.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const removeFacultyMember = async (id, name) => {
    if (!window.confirm(`Remove "${name}" from the Faculty Directory?`)) return;
    try {
      const res = await authFetch(`${API}/faculty/${id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(await res.text());
      await refresh();
      flash('ok', `Removed "${name}" from Faculty Directory.`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const uploadFacultyCsv = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    await openImportPreview({
      importType: 'faculty',
      file,
      defaultMode: 'upsert',
      onSaved: (data) => {
        flash('ok', `Faculty saved (${data.imported ?? 0} new, ${data.updated ?? 0} updated, ${data.skipped ?? 0} skipped).`);
      },
    });
  };

  useEffect(() => {
    setSelectedSessionIds([]);
    setPendingClashWarning(null);
  }, [activeTab, selected?.id]);

  const toggleSessionSelection = (sessionId) => {
    setSelectedSessionIds((prev) =>
      prev.includes(sessionId) ? prev.filter((x) => x !== sessionId) : [...prev, sessionId],
    );
  };

  const assignModuleFaculty = async (roleType, force = false) => {
    if (!selected || !moduleKeys.includes(activeTab)) return;
    const targetName = (roleType === 'mentor' ? bulkMentor : bulkLecturer).trim();
    const applyTo = roleType === 'mentor' ? mentorApplyTo : lecturerApplyTo;
    const roleLabel = roleType === 'mentor' ? 'Mentor' : 'Lecturer';

    if (!targetName) {
      flash('err', `Please select or enter a ${roleLabel} name to assign.`);
      return;
    }
    if (applyTo === 'selected' && selectedSessionIds.length === 0) {
      flash('err', `Please tick one or more session checkboxes below before assigning ${roleLabel}.`);
      return;
    }

    setBusyAssign(true);
    try {
      const res = await authFetch(`${API}/requests/${selected.id}/assign-faculty`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          module_code: activeTab,
          faculty_name: targetName,
          apply_to: applyTo,
          session_ids: applyTo === 'selected' ? selectedSessionIds : [],
          force,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Faculty assignment failed.');
      if (data.clash_detected && !force) {
        setPendingClashWarning({ roleType, clashes: data.clashes || [] });
        flash('err', `Faculty clash detected (${data.clashes.length} conflict(s)). Review warning before assigning.`);
        return;
      }
      setPendingClashWarning(null);
      const detRes = await authFetch(`${API}/requests/${selected.id}`);
      if (detRes.ok) setSelected(await detRes.json());
      await loadFacultyClashes(selected.id);
      if (applyTo === 'selected') setSelectedSessionIds([]);
      flash('ok', `Assigned ${roleLabel} "${targetName}" to ${data.assigned} session(s) in ${activeTab}${data.clash_detected ? ' (with override).' : '.'}`);
    } catch (err) {
      flash('err', err.message);
    } finally {
      setBusyAssign(false);
    }
  };

  const openDetails = async (id) => {
    try {
      const [detRes, logRes] = await Promise.all([
        authFetch(`${API}/requests/${id}`),
        authFetch(`${API}/requests/${id}/logs`),
      ]);
      if (!detRes.ok) throw new Error(await detRes.text());
      const detail = await detRes.json();
      setSelected(detail);
      setLogs(logRes.ok ? await logRes.json() : []);
      setActiveTab('QUALIFICATION');
      setEditMode(false);
      setEdits({});
      setLdEdits({});
      setPendingClashWarning(null);
      setEditReqOpen(false);
      loadFacultyClashes(id);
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
      const patchRes = await authFetch(`${API}/requests/${selected.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!patchRes.ok) throw new Error(await patchRes.text());
      const runRes = await authFetch(`${API}/requests/${selected.id}/run`, { method: 'POST' });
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
      const res = await authFetch(`${API}/sessions/${sessionId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (!res.ok) throw new Error(await res.text());
      const saved = await res.json();
      if (saved.clashes?.length) {
        flash('err', `Session saved, but faculty clash detected with ${saved.clashes[0].conflict_cohort} (${saved.clashes[0].date} ${saved.clashes[0].conflict_time}).`);
      } else {
        flash('ok', 'Session updated in database.');
      }
      const detRes = await authFetch(`${API}/requests/${selected.id}`);
      if (detRes.ok) setSelected(await detRes.json());
      await loadFacultyClashes(selected.id);
      setEdits((prev) => {
        const next = { ...prev };
        delete next[sessionId];
        return next;
      });
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveLearningDesignRow = async (row) => {
    if (!row.id) {
      flash('err', `Cannot save ${row.modCode}: module record not linked to a qualification.`);
      return;
    }
    const draft = ldEdits[row.id] || {};
    const num = (key) => (draft[key] !== undefined ? Number(draft[key] || 0) : Number(row[key] || 0));
    const payload = {
      module_name: draft.modName !== undefined ? draft.modName : row.modName,
      el_hours: num('EL'),
      fc_hours: num('FC'),
      as_hours: num('AS'),
      pp_hours: num('PP'),
      pi_hours: num('PI'),
      ap_hours: num('AP'),
      sa_hours: num('SA'),
    };
    payload.total_hours = Number(
      (payload.el_hours + payload.fc_hours + payload.as_hours +
       payload.pp_hours + payload.pi_hours + payload.ap_hours + payload.sa_hours).toFixed(2)
    );
    try {
      const res = await authFetch(`${API}/modules/${row.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(await res.text());
      flash('ok', `Saved Learning Design for ${row.modCode} to database.`);
      const detRes = await authFetch(`${API}/requests/${selected.id}`);
      if (detRes.ok) setSelected(await detRes.json());
      setLdEdits((prev) => {
        const next = { ...prev };
        delete next[row.id];
        return next;
      });
      await refresh();
    } catch (err) {
      flash('err', `Save failed: ${err.message}`);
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
    const ldList = selected?.learning_design || [];
    if (ldList.length > 0) {
      return ldList.map((m, idx) => {
        const sessions = moduleGroups[m.module_code] || [];
        const total = Number(m.total || (
          Number(m.EL || 0) + Number(m.FC || 0) + Number(m.AS || 0) +
          Number(m.PP || 0) + Number(m.PI || 0) + Number(m.AP || 0) + Number(m.SA || 0)
        ));
        return {
          id: m.id || null,
          slNo: m.module_order ?? idx + 1,
          modCode: m.module_code,
          modName: m.module_name || sessions[0]?.module_name || m.module_code,
          count: sessions.length,
          soc: sessions[0]?.date || '—',
          eoc: sessions[sessions.length - 1]?.date || '—',
          EL: Number(m.EL || 0),
          FC: Number(m.FC || 0),
          AS: Number(m.AS || 0),
          PP: Number(m.PP || 0),
          PI: Number(m.PI || 0),
          AP: Number(m.AP || 0),
          SA: Number(m.SA || 0),
          total,
        };
      });
    }
    return moduleKeys.map((modCode, idx) => {
      const sessions = moduleGroups[modCode] || [];
      const totals = { EL: 0, FC: 0, AS: 0, PP: 0, PI: 0, AP: 0, SA: 0 };
      let total = 0;
      for (const s of sessions) {
        const hrs = Number(s.duration_hours || 0);
        let t = (s.session_type || '').toUpperCase();
        if (t === 'PM') t = 'PP';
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
  }, [selected, moduleGroups, moduleKeys]);

  const activeRows = rows.filter((r) => r.status !== 'ARCHIVED');
  const archivedCount = rows.filter((r) => r.status === 'ARCHIVED').length;
  const visibleRows = showArchived ? rows : activeRows;

  useEffect(() => {
    setReqPage(1);
  }, [reqSearch, reqStatusFilter, reqModeFilter, reqCountryFilter, reqPageSize, showArchived]);

  const requestFilterCountries = useMemo(() => {
    const set = new Set(Object.keys(stats.holiday_countries || {}));
    for (const r of rows) {
      for (const c of r.holiday_countries || []) set.add(c);
    }
    return Array.from(set).sort();
  }, [stats.holiday_countries, rows]);

  const filteredRequests = useMemo(() => {
    const q = reqSearch.trim().toLowerCase();
    return rows.filter((r) => {
      if (reqStatusFilter === 'ACTIVE') {
        if (r.status === 'ARCHIVED' && !showArchived) return false;
      } else if (reqStatusFilter !== 'ALL') {
        if (r.status !== reqStatusFilter) return false;
      }
      if (reqModeFilter !== 'ALL' && (r.mode || 'Full-Time') !== reqModeFilter) return false;
      if (reqCountryFilter !== 'ALL' && !(r.holiday_countries || []).includes(reqCountryFilter)) return false;
      if (q) {
        const displayCode = formatCohortCode(r.course_name || r.module_code, r.soc_date).toLowerCase();
        const rawCourse = String(r.course_name || r.module_code || '').toLowerCase();
        const soc = String(r.soc_date || '').toLowerCase();
        if (!displayCode.includes(q) && !rawCourse.includes(q) && !soc.includes(q)) return false;
      }
      return true;
    });
  }, [rows, reqSearch, reqStatusFilter, reqModeFilter, reqCountryFilter, showArchived]);

  const totalReqPages = Math.max(1, Math.ceil(filteredRequests.length / reqPageSize));
  const safeReqPage = Math.min(reqPage, totalReqPages);
  const paginatedRequests = filteredRequests.slice(
    (safeReqPage - 1) * reqPageSize,
    safeReqPage * reqPageSize,
  );

  const clashBySessionId = useMemo(() => {
    const map = {};
    for (const c of clashReport) {
      if (c.session_id) {
        if (!map[c.session_id]) map[c.session_id] = [];
        map[c.session_id].push(c);
      }
    }
    return map;
  }, [clashReport]);

  const hasActiveFilters = Boolean(
    reqSearch.trim() || reqStatusFilter !== 'ACTIVE' || reqModeFilter !== 'ALL' || reqCountryFilter !== 'ALL',
  );
  const scheduledCount = activeRows.filter((r) => r.status === 'SCHEDULED').length;
  const reviewCount = activeRows.filter((r) => r.status === 'REVIEW_REQUIRED' || r.status === 'FAILED').length;
  const pmAnalytics = useMemo(() => {
    const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const sourceRows = analyticsIncludeArchived ? rows : activeRows;
    const refYM = (r) => {
      const raw = analyticsDateBy === 'soc' ? (r.soc_date || '') : (r.created_at || r.soc_date || '');
      return raw.length >= 7 ? raw.slice(0, 7) : '';
    };
    const yearMap = {};
    for (const r of sourceRows) {
      const ym = refYM(r);
      if (ym) {
        const yr = ym.slice(0, 4);
        yearMap[yr] = (yearMap[yr] || 0) + 1;
      }
    }
    const years = Object.keys(yearMap).sort();
    const byYear = years.map((yr) => ({ year: yr, count: yearMap[yr] }));
    const filtered = analyticsYear === 'ALL'
      ? sourceRows
      : sourceRows.filter((r) => refYM(r).startsWith(analyticsYear));

    const monthCounts = Array(12).fill(0);
    const intakeMonthSet = new Set();
    const qualMap = {};
    const modeMap = {};
    const countryMap = {};
    const qualNameLookup = {};
    for (const q of qualifications) {
      qualNameLookup[q.code] = q.name;
    }

    let scheduled = 0;
    let review = 0;
    let archived = 0;
    for (const r of filtered) {
      const ym = refYM(r);
      if (ym.length === 7) {
        const mIdx = Number(ym.slice(5, 7)) - 1;
        if (mIdx >= 0 && mIdx < 12) monthCounts[mIdx] += 1;
      }
      if (r.soc_date && r.soc_date.length >= 7) {
        intakeMonthSet.add(r.soc_date.slice(0, 7));
      }
      if (r.status === 'SCHEDULED') scheduled += 1;
      else if (r.status === 'ARCHIVED') archived += 1;
      else review += 1;

      const modeLabel = r.mode || 'Full-Time';
      modeMap[modeLabel] = (modeMap[modeLabel] || 0) + 1;

      const cList = r.holiday_countries || [];
      if (cList.length === 0) {
        countryMap.Unspecified = (countryMap.Unspecified || 0) + 1;
      } else {
        for (const c of cList) {
          countryMap[c] = (countryMap[c] || 0) + 1;
        }
      }

      const code = r.course_name || r.module_code || 'Unassigned';
      if (!qualMap[code]) {
        qualMap[code] = {
          code,
          name: qualNameLookup[code] || r.request_type || '',
          intakes: 0,
          scheduled: 0,
          chips: new Set(),
        };
      }
      qualMap[code].intakes += 1;
      if (r.status === 'SCHEDULED') qualMap[code].scheduled += 1;
      if (r.soc_date) {
        const d = new Date(`${r.soc_date}T00:00:00`);
        if (!Number.isNaN(d.getTime())) {
          qualMap[code].chips.add(`${MONTH_NAMES[d.getMonth()]} ${String(d.getFullYear()).slice(-2)}`);
        }
      }
    }

    const totalIntakes = filtered.length;
    const maxMonthCount = Math.max(1, ...monthCounts);
    const qualRanking = Object.values(qualMap)
      .map((q) => ({
        ...q,
        sharePct: totalIntakes > 0 ? Math.round((q.intakes / totalIntakes) * 1000) / 10 : 0,
        chips: Array.from(q.chips),
      }))
      .sort((a, b) => b.intakes - a.intakes || a.code.localeCompare(b.code));
    const maxQualCount = qualRanking[0]?.intakes || 1;

    const modeBreakdown = Object.entries(modeMap)
      .map(([label, count]) => ({
        label,
        count,
        pct: totalIntakes > 0 ? Math.round((count / totalIntakes) * 1000) / 10 : 0,
      }))
      .sort((a, b) => b.count - a.count);

    const statusBreakdown = [
      { label: 'Scheduled', key: 'navy', count: scheduled, pct: totalIntakes > 0 ? Math.round((scheduled / totalIntakes) * 1000) / 10 : 0 },
      { label: 'Needs Review / Failed', key: 'warn', count: review, pct: totalIntakes > 0 ? Math.round((review / totalIntakes) * 1000) / 10 : 0 },
      ...(analyticsIncludeArchived
        ? [{ label: 'Archived', key: 'muted', count: archived, pct: totalIntakes > 0 ? Math.round((archived / totalIntakes) * 1000) / 10 : 0 }]
        : []),
    ];

    const countryBreakdown = Object.entries(countryMap)
      .map(([code, count]) => ({ code, count }))
      .sort((a, b) => b.count - a.count || a.code.localeCompare(b.code));

    // Build Cohort Timeline (Gantt) spanning earliest SOC month to latest EOC month
    const ganttRows = filtered
      .filter((r) => r.soc_date)
      .sort((a, b) => String(a.soc_date).localeCompare(String(b.soc_date)));
    let gantt = { months: [], items: [] };
    if (ganttRows.length > 0) {
      let minD = null;
      let maxD = null;
      for (const r of ganttRows) {
        const s = new Date(`${r.soc_date}T00:00:00`);
        const eRaw = r.eoc_date || r.soc_date;
        const e = new Date(`${eRaw}T00:00:00`);
        if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) continue;
        if (!minD || s < minD) minD = new Date(s.getFullYear(), s.getMonth(), 1);
        const endMonthEnd = new Date(e.getFullYear(), e.getMonth() + 1, 0);
        if (!maxD || endMonthEnd > maxD) maxD = endMonthEnd;
      }
      if (minD && maxD) {
        const months = [];
        const cursor = new Date(minD.getFullYear(), minD.getMonth(), 1);
        while (cursor <= maxD || months.length < 6) {
          months.push({
            key: `${cursor.getFullYear()}-${String(cursor.getMonth() + 1).padStart(2, '0')}`,
            label: `${MONTH_NAMES[cursor.getMonth()]} ${String(cursor.getFullYear()).slice(-2)}`,
          });
          cursor.setMonth(cursor.getMonth() + 1);
          if (months.length > 36) break;
        }
        const rangeStartMs = minD.getTime();
        const rangeEndDate = new Date(minD.getFullYear(), minD.getMonth() + months.length, 0);
        const rangeSpanMs = Math.max(1, rangeEndDate.getTime() - rangeStartMs);
        const items = ganttRows.map((r) => {
          const s = new Date(`${r.soc_date}T00:00:00`);
          const e = new Date(`${r.eoc_date || r.soc_date}T00:00:00`);
          const rawLeft = ((s.getTime() - rangeStartMs) / rangeSpanMs) * 100;
          const rawWidth = ((Math.max(e.getTime(), s.getTime() + 86400000) - s.getTime()) / rangeSpanMs) * 100;
          const leftPct = Math.max(0, Math.min(96, rawLeft));
          const widthPct = Math.max(4, Math.min(100 - leftPct, rawWidth));
          return {
            id: r.id,
            displayCode: formatCohortCode(r.course_name || r.module_code, r.soc_date),
            mode: r.mode || 'Full-Time',
            status: r.status,
            soc: r.soc_date,
            eoc: r.eoc_date || r.soc_date,
            countries: r.holiday_countries || [],
            leftPct,
            widthPct,
          };
        });
        gantt = { months, items };
      }
    }

    return {
      sourceTotal: sourceRows.length,
      years,
      byYear,
      monthNames: MONTH_NAMES,
      monthCounts,
      maxMonthCount,
      totalIntakes,
      scheduled,
      review,
      archived,
      uniqueIntakeMonths: intakeMonthSet.size,
      qualRanking,
      maxQualCount,
      topQual: qualRanking[0] || null,
      modeBreakdown,
      statusBreakdown,
      countryBreakdown,
      gantt,
    };
  }, [rows, activeRows, analyticsIncludeArchived, qualifications, analyticsYear, analyticsDateBy]);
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
          {isAdmin && (
            <button
              className={`nav-btn ${view === 'admin' ? 'active' : ''}`}
              onClick={() => setView('admin')}
            >
              <span>Admin Dashboard</span>
            </button>
          )}
          <button
            className={`nav-btn ${view === 'dashboard' || view === 'detail' ? 'active' : ''}`}
            onClick={() => setView('dashboard')}
          >
            <span>Control Room</span>
            <span className="nav-count">{rows.length}</span>
          </button>
          {isPM && (
            <>
              <button className={`nav-btn ${view === 'analytics' ? 'active' : ''}`} onClick={() => setView('analytics')}>
                <span>PM Analytics</span>
                <span className="nav-count">{activeRows.length}</span>
              </button>
              <button className={`nav-btn ${view === 'create' ? 'active' : ''}`} onClick={openWizard}>
                <span>Scheduler Agent</span>
              </button>
              <button className={`nav-btn ${view === 'faculty' ? 'active' : ''}`} onClick={() => setView('faculty')}>
                <span>Faculty Directory</span>
                <span className="nav-count">{facultyList.length}</span>
              </button>
            </>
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
              {view === 'admin' && 'Admin Dashboard'}
              {view === 'dashboard' && 'Control Room'}
              {view === 'analytics' && 'PM Analytics'}
              {view === 'detail' && `${formatCohortCode(selected?.course_name || selected?.module_code, selected?.soc_date) || 'Schedule'} — Details`}
              {view === 'create' && 'Scheduler Agent'}
              {view === 'faculty' && 'Faculty Directory'}
            </h1>
          </div>
          <div className="topbar-actions">
            <button className="btn btn-outline" onClick={refresh}>Refresh</button>
            {isPM && (view === 'dashboard' || view === 'analytics') && (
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

        {isAdmin && view === 'admin' && (
          <AdminDashboard
            apiBase={API}
            authFetch={authFetch}
            authDownloadUrl={authDownloadUrl}
            currentUser={user}
            qualifications={qualifications}
            rows={rows}
            facultyList={facultyList}
            refresh={refresh}
            flash={flash}
            onViewSchedule={openDetails}
            onBackToControlRoom={() => setView('dashboard')}
            formatCohortCode={formatCohortCode}
            openImportPreview={openImportPreview}
          />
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
              <div className="card-head" style={{ flexWrap: 'wrap' }}>
                <div>
                  <h2>Scheduling Requests</h2>
                </div>
                {isPM && archivedCount > 0 && (
                  <button
                    type="button"
                    className={`btn btn-sm ${showArchived ? 'btn-gold' : 'btn-outline'}`}
                    onClick={() => {
                      const next = !showArchived;
                      setShowArchived(next);
                      setReqStatusFilter(next ? 'ALL' : 'ACTIVE');
                    }}
                  >
                    {showArchived ? 'Hide Archived' : `Show Archived (${archivedCount})`}
                  </button>
                )}
              </div>

              <div className="filter-toolbar">
                <input
                  className="filter-search"
                  placeholder="Search cohort code, qualification, or SOC date…"
                  value={reqSearch}
                  onChange={(e) => setReqSearch(e.target.value)}
                />
                <select value={reqStatusFilter} onChange={(e) => setReqStatusFilter(e.target.value)} aria-label="Filter by status">
                  <option value="ACTIVE">Active Only</option>
                  <option value="ALL">All Statuses</option>
                  <option value="SCHEDULED">Scheduled</option>
                  <option value="REVIEW_REQUIRED">Needs Review</option>
                  <option value="FAILED">Failed</option>
                  <option value="ARCHIVED">Archived</option>
                </select>
                <select value={reqModeFilter} onChange={(e) => setReqModeFilter(e.target.value)} aria-label="Filter by mode">
                  <option value="ALL">All Modes</option>
                  <option value="Full-Time">Full-Time</option>
                  <option value="Part-Time">Part-Time</option>
                  <option value="Workshop">Workshop</option>
                </select>
                <select value={reqCountryFilter} onChange={(e) => setReqCountryFilter(e.target.value)} aria-label="Filter by country">
                  <option value="ALL">All Countries</option>
                  {requestFilterCountries.map((c) => (
                    <option key={c} value={c}>{formatCountryLabel(c)}</option>
                  ))}
                </select>
                {hasActiveFilters && (
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={() => {
                      setReqSearch('');
                      setReqStatusFilter('ACTIVE');
                      setReqModeFilter('ALL');
                      setReqCountryFilter('ALL');
                      setShowArchived(false);
                    }}
                  >
                    Clear
                  </button>
                )}
              </div>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Cohort / Module</th>
                      <th>Mode</th>
                      <th>Countries</th>
                      <th>SOC</th>
                      <th>EOC</th>
                      <th>Duration</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {paginatedRequests.map((r) => {
                      const displayCode = formatCohortCode(r.course_name || r.module_code, r.soc_date);
                      const cList = r.holiday_countries || [];
                      return (
                        <tr key={r.id} className={r.status === 'ARCHIVED' ? 'archived-row' : ''}>
                          <td>
                            <span className="cell-title">{displayCode}</span>
                            <span className="cell-sub">{r.request_type}</span>
                          </td>
                          <td>{r.mode || 'Full-Time'}</td>
                          <td>
                            {cList.length > 0 ? (
                              <div className="country-tag-row">
                                {cList.map((c) => <span key={c} className="qual-intake-chip">{c}</span>)}
                              </div>
                            ) : '—'}
                          </td>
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
                    {!paginatedRequests.length && (
                      <tr>
                        <td colSpan="8" className="empty-cell">
                          {hasActiveFilters
                            ? 'No scheduling requests match your search/filters.'
                            : <>No requests yet. Click <b>+ New Schedule</b> to start.</>}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>

              <div className="pagination-bar">
                <div className="pagination-info">
                  {filteredRequests.length > 0
                    ? `Showing ${(safeReqPage - 1) * reqPageSize + 1}–${Math.min(safeReqPage * reqPageSize, filteredRequests.length)} of ${filteredRequests.length}`
                    : 'Showing 0 results'}
                </div>
                <div className="pagination-controls">
                  <select
                    value={reqPageSize}
                    onChange={(e) => setReqPageSize(Number(e.target.value))}
                    aria-label="Rows per page"
                  >
                    <option value={10}>10 / page</option>
                    <option value={20}>20 / page</option>
                    <option value={50}>50 / page</option>
                  </select>
                  <button
                    type="button"
                    className="btn btn-outline btn-xs"
                    disabled={safeReqPage <= 1}
                    onClick={() => setReqPage((p) => Math.max(1, p - 1))}
                  >
                    ← Prev
                  </button>
                  <span className="pagination-page">Page {safeReqPage} of {totalReqPages}</span>
                  <button
                    type="button"
                    className="btn btn-outline btn-xs"
                    disabled={safeReqPage >= totalReqPages}
                    onClick={() => setReqPage((p) => Math.min(totalReqPages, p + 1))}
                  >
                    Next →
                  </button>
                </div>
              </div>
            </section>
          </>
        )}

        {isPM && view === 'analytics' && (
          <>
            <section className="card analytics-toolbar-card">
              <div className="card-head" style={{ marginBottom: 0, paddingBottom: 0, borderBottom: 'none', flexWrap: 'wrap' }}>
                <div>
                  <h2>Executive Overview</h2>
                  <p>Track intake velocity, qualification demand, operational mix, and overlapping cohort timelines.</p>
                </div>
                <div className="analytics-controls">
                  <div className="analytics-mode-pills">
                    <button
                      type="button"
                      className={`ai-mode-pill ${analyticsDateBy === 'created' ? 'active' : ''}`}
                      onClick={() => setAnalyticsDateBy('created')}
                    >
                      By Created Date
                    </button>
                    <button
                      type="button"
                      className={`ai-mode-pill ${analyticsDateBy === 'soc' ? 'active' : ''}`}
                      onClick={() => setAnalyticsDateBy('soc')}
                    >
                      By Intake Date (SOC)
                    </button>
                  </div>
                  <select
                    className="analytics-year-select"
                    value={analyticsYear}
                    onChange={(e) => setAnalyticsYear(e.target.value)}
                    aria-label="Filter analytics by year"
                  >
                    <option value="ALL">All Years</option>
                    {pmAnalytics.years.map((yr) => (
                      <option key={yr} value={yr}>{yr}</option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className={`btn btn-sm ${analyticsIncludeArchived ? 'btn-gold' : 'btn-outline'}`}
                    onClick={() => setAnalyticsIncludeArchived((v) => !v)}
                  >
                    {analyticsIncludeArchived ? 'Incl. Archived' : `Excl. Archived (${archivedCount})`}
                  </button>
                </div>
              </div>
            </section>

            <div className="analytics-summary-strip">
              <div className="analytics-mini-card">
                <div className="analytics-mini-label">Total Intakes</div>
                <div className="analytics-mini-value">{pmAnalytics.totalIntakes}</div>
                <div className="analytics-mini-sub">
                  {pmAnalytics.scheduled} scheduled • {pmAnalytics.review} review
                </div>
              </div>
              <div className="analytics-mini-card">
                <div className="analytics-mini-label">Distinct Intake Months</div>
                <div className="analytics-mini-value">{pmAnalytics.uniqueIntakeMonths}</div>
                <div className="analytics-mini-sub">Unique SOC year-months</div>
              </div>
              <div className="analytics-mini-card">
                <div className="analytics-mini-label">Qualifications Scheduled</div>
                <div className="analytics-mini-value">{pmAnalytics.qualRanking.length}</div>
                <div className="analytics-mini-sub">of {qualifications.length} configured</div>
              </div>
              <div className="analytics-mini-card accent-gold">
                <div className="analytics-mini-label">Top Qualification</div>
                <div className="analytics-mini-value small">
                  {pmAnalytics.topQual ? pmAnalytics.topQual.code : '—'}
                </div>
                <div className="analytics-mini-sub">
                  {pmAnalytics.topQual
                    ? `${pmAnalytics.topQual.intakes} intake${pmAnalytics.topQual.intakes === 1 ? '' : 's'} (${pmAnalytics.topQual.sharePct}%)`
                    : 'No intakes yet'}
                </div>
              </div>
            </div>

            <div className="pm-analytics-grid" style={{ marginBottom: 16 }}>
              <section className="analytics-subpanel">
                <div className="analytics-subpanel-head">
                  <strong>Schedules by Year &amp; Month</strong>
                  <span>{analyticsDateBy === 'soc' ? 'Grouped by SOC date' : 'Grouped by created date'}</span>
                </div>

                <div className="year-pill-row">
                  <button
                    type="button"
                    className={`year-pill ${analyticsYear === 'ALL' ? 'active' : ''}`}
                    onClick={() => setAnalyticsYear('ALL')}
                  >
                    All <span>{pmAnalytics.sourceTotal}</span>
                  </button>
                  {pmAnalytics.byYear.map((item) => (
                    <button
                      key={item.year}
                      type="button"
                      className={`year-pill ${analyticsYear === item.year ? 'active' : ''}`}
                      onClick={() => setAnalyticsYear(item.year)}
                    >
                      {item.year} <span>{item.count}</span>
                    </button>
                  ))}
                </div>

                <div className="month-bar-chart" role="img" aria-label="Schedules by month bar chart">
                  {pmAnalytics.monthCounts.map((cnt, idx) => {
                    const heightPct = cnt > 0 ? Math.max(12, Math.round((cnt / pmAnalytics.maxMonthCount) * 100)) : 0;
                    const isPeak = cnt > 0 && cnt === pmAnalytics.maxMonthCount;
                    return (
                      <div key={pmAnalytics.monthNames[idx]} className="month-bar-col">
                        <div className="month-bar-count">{cnt > 0 ? cnt : ''}</div>
                        <div className="month-bar-track">
                          <div
                            className={`month-bar-fill ${isPeak ? 'peak' : ''}`}
                            style={{ height: `${heightPct}%` }}
                            title={`${pmAnalytics.monthNames[idx]}: ${cnt} schedule(s)`}
                          />
                        </div>
                        <div className="month-bar-label">{pmAnalytics.monthNames[idx]}</div>
                      </div>
                    );
                  })}
                </div>
              </section>

              <section className="analytics-subpanel">
                <div className="analytics-subpanel-head">
                  <strong>Qualifications by Intake Count</strong>
                  <span>Ranked highest to lowest</span>
                </div>

                {pmAnalytics.qualRanking.length > 0 ? (
                  <div className="qual-rank-list">
                    {pmAnalytics.qualRanking.map((q, idx) => (
                      <div key={q.code} className="qual-rank-item">
                        <div className="qual-rank-top">
                          <div className="qual-rank-title">
                            <span className={`qual-rank-num ${idx === 0 ? 'top' : ''}`}>#{idx + 1}</span>
                            <div>
                              <strong>{q.code}</strong>
                              {q.name && <span className="qual-rank-name">{q.name}</span>}
                            </div>
                          </div>
                          <div className="qual-rank-stat">
                            <b>{q.intakes}</b> intake{q.intakes === 1 ? '' : 's'} ({q.sharePct}%)
                          </div>
                        </div>
                        <div className="qual-rank-bar-track">
                          <div
                            className={`qual-rank-bar-fill ${idx === 0 ? 'top' : ''}`}
                            style={{ width: `${Math.max(8, Math.round((q.intakes / pmAnalytics.maxQualCount) * 100))}%` }}
                          />
                        </div>
                        {q.chips.length > 0 && (
                          <div className="qual-intake-chips">
                            {q.chips.map((c) => (
                              <span key={c} className="qual-intake-chip">{c}</span>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="empty-cell">No intakes found for the selected year.</div>
                )}
              </section>
            </div>

            <div className="pm-analytics-grid" style={{ marginBottom: 16 }}>
              <section className="analytics-subpanel">
                <div className="analytics-subpanel-head">
                  <strong>Delivery Mode &amp; Status Mix</strong>
                  <span>Distribution across {pmAnalytics.totalIntakes} intake(s)</span>
                </div>
                <div className="breakdown-group-label">Delivery Mode</div>
                <div className="breakdown-list">
                  {pmAnalytics.modeBreakdown.map((m) => (
                    <div key={m.label} className="breakdown-row">
                      <div className="breakdown-row-head">
                        <span>{m.label}</span>
                        <b>{m.count} ({m.pct}%)</b>
                      </div>
                      <div className="breakdown-bar-track">
                        <div className="breakdown-bar-fill gold" style={{ width: `${Math.max(m.count ? 6 : 0, m.pct)}%` }} />
                      </div>
                    </div>
                  ))}
                  {!pmAnalytics.modeBreakdown.length && <div className="empty-cell" style={{ padding: '10px 0' }}>No data yet.</div>}
                </div>

                <div className="breakdown-group-label" style={{ marginTop: 14 }}>Schedule Status</div>
                <div className="breakdown-list">
                  {pmAnalytics.statusBreakdown.map((st) => (
                    <div key={st.label} className="breakdown-row">
                      <div className="breakdown-row-head">
                        <span>{st.label}</span>
                        <b>{st.count} ({st.pct}%)</b>
                      </div>
                      <div className="breakdown-bar-track">
                        <div className={`breakdown-bar-fill ${st.key}`} style={{ width: `${Math.max(st.count ? 6 : 0, st.pct)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section className="analytics-subpanel">
                <div className="analytics-subpanel-head">
                  <strong>Country Coverage &amp; Faculty Pool</strong>
                  <button type="button" className="btn btn-outline btn-xs" onClick={() => setView('faculty')}>
                    Manage Faculty
                  </button>
                </div>

                <div className="breakdown-group-label">Intakes by Country</div>
                <div className="qual-intake-chips" style={{ marginBottom: 16 }}>
                  {pmAnalytics.countryBreakdown.map((c) => (
                    <span key={c.code} className="country-stat-pill">
                      <b>{c.code === 'Unspecified' ? 'Default / Unspecified' : formatCountryLabel(c.code)}</b>
                      <span>{c.count}</span>
                    </span>
                  ))}
                  {!pmAnalytics.countryBreakdown.length && <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>No intakes yet.</span>}
                </div>

                <div className="breakdown-group-label">Faculty Directory ({facultyList.length})</div>
                <div className="faculty-pool-grid">
                  <div className="faculty-pool-tile">
                    <div className="faculty-pool-val">
                      {facultyList.filter((f) => /lecturer/i.test(f.role || '')).length}
                    </div>
                    <div className="faculty-pool-label">Lecturers</div>
                  </div>
                  <div className="faculty-pool-tile">
                    <div className="faculty-pool-val">
                      {facultyList.filter((f) => /mentor/i.test(f.role || '')).length}
                    </div>
                    <div className="faculty-pool-label">Mentors</div>
                  </div>
                  <div className="faculty-pool-tile">
                    <div className="faculty-pool-val">
                      {facultyList.filter((f) => /assessor/i.test(f.role || '')).length}
                    </div>
                    <div className="faculty-pool-label">Assessors</div>
                  </div>
                </div>
              </section>
            </div>

            <section className="card gantt-card">
              <div className="card-head" style={{ flexWrap: 'wrap' }}>
                <div>
                  <h2>Cohort Timeline (Gantt View)</h2>
                  <p>Visual overlap across active intakes. Click any cohort bar to inspect its full schedule.</p>
                </div>
                <div className="gantt-legend">
                  <span><i className="dot scheduled" /> Scheduled</span>
                  <span><i className="dot review" /> Needs Review</span>
                  {analyticsIncludeArchived && <span><i className="dot archived" /> Archived</span>}
                </div>
              </div>

              {pmAnalytics.gantt.items.length > 0 ? (
                <div className="gantt-scroll">
                  <div className="gantt-inner" style={{ minWidth: Math.max(760, 210 + pmAnalytics.gantt.months.length * 76) }}>
                    <div className="gantt-header">
                      <div className="gantt-label gantt-corner">Cohort / Mode</div>
                      <div className="gantt-months" style={{ gridTemplateColumns: `repeat(${pmAnalytics.gantt.months.length}, minmax(0, 1fr))` }}>
                        {pmAnalytics.gantt.months.map((m) => (
                          <div key={m.key} className="gantt-month-cell">{m.label}</div>
                        ))}
                      </div>
                    </div>

                    {pmAnalytics.gantt.items.map((item) => {
                      const barClass = item.status === 'ARCHIVED'
                        ? 'archived'
                        : (item.status === 'SCHEDULED' ? 'scheduled' : 'review');
                      return (
                        <div key={item.id} className="gantt-row">
                          <div className="gantt-label">
                            <strong>{item.displayCode}</strong>
                            <span>{item.mode}{item.countries.length ? ` • ${item.countries.join(', ')}` : ''}</span>
                          </div>
                          <div
                            className="gantt-track"
                            style={{ backgroundSize: `${100 / pmAnalytics.gantt.months.length}% 100%` }}
                          >
                            <button
                              type="button"
                              className={`gantt-bar ${barClass}`}
                              style={{ left: `${item.leftPct}%`, width: `${item.widthPct}%` }}
                              title={`${item.displayCode}\n${formatShortDate(item.soc)} → ${formatShortDate(item.eoc)}\nStatus: ${item.status}`}
                              onClick={() => openDetails(item.id)}
                            >
                              {formatShortDate(item.soc)} → {formatShortDate(item.eoc)}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : (
                <div className="empty-cell">No cohorts available to display on the timeline for the selected filter.</div>
              )}
            </section>
          </>
        )}

        {isPM && view === 'faculty' && (
          <section className="card">
            <div className="card-head" style={{ flexWrap: 'wrap' }}>
              <div>
                <h2>Faculty Directory</h2>
                <p>Manage lecturers, mentors, and assessors for one-click bulk assignment and automatic clash detection.</p>
              </div>
              <div className="export-group">
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => openExport(`${API}/templates/faculty`)}
                >
                  Download CSV Format
                </button>
                <label className="btn btn-primary btn-sm file-btn">
                  Import Faculty CSV
                  <input type="file" accept=".csv,.xlsx" onChange={uploadFacultyCsv} hidden />
                </label>
                <button type="button" className="btn btn-outline btn-sm" onClick={() => setView('dashboard')}>
                  ← Back to Control Room
                </button>
              </div>
            </div>

            <form className="faculty-add-form" onSubmit={addFacultyMember}>
              <input
                required
                placeholder="Full Name (e.g. Dr. Alex Tan)"
                value={facultyForm.name}
                onChange={(e) => setFacultyForm((f) => ({ ...f, name: e.target.value }))}
              />
              <select
                value={facultyForm.role}
                onChange={(e) => setFacultyForm((f) => ({ ...f, role: e.target.value }))}
              >
                <option value="Lecturer">Lecturer</option>
                <option value="Mentor">Mentor</option>
                <option value="Assessor">Assessor</option>
                <option value="Lecturer & Mentor">Lecturer &amp; Mentor</option>
              </select>
              <input
                type="email"
                placeholder="Email (optional)"
                value={facultyForm.email}
                onChange={(e) => setFacultyForm((f) => ({ ...f, email: e.target.value }))}
              />
              <button type="submit" className="btn btn-primary btn-sm">+ Add Faculty</button>
            </form>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Role</th>
                    <th>Email</th>
                    <th>Status</th>
                    <th style={{ width: 150 }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {facultyList.map((f) => {
                    const isEditing = facultyEditId === f.id;
                    return (
                      <tr key={f.id}>
                        <td>
                          {isEditing ? (
                            <input
                              className="inline-input"
                              value={facultyEditDraft.name ?? f.name}
                              onChange={(e) => setFacultyEditDraft((d) => ({ ...d, name: e.target.value }))}
                            />
                          ) : <span className="cell-title">{f.name}</span>}
                        </td>
                        <td>
                          {isEditing ? (
                            <select
                              className="inline-input"
                              value={facultyEditDraft.role ?? f.role}
                              onChange={(e) => setFacultyEditDraft((d) => ({ ...d, role: e.target.value }))}
                            >
                              <option value="Lecturer">Lecturer</option>
                              <option value="Mentor">Mentor</option>
                              <option value="Assessor">Assessor</option>
                              <option value="Lecturer & Mentor">Lecturer &amp; Mentor</option>
                            </select>
                          ) : f.role}
                        </td>
                        <td>
                          {isEditing ? (
                            <input
                              className="inline-input"
                              type="email"
                              value={facultyEditDraft.email ?? f.email}
                              onChange={(e) => setFacultyEditDraft((d) => ({ ...d, email: e.target.value }))}
                            />
                          ) : (f.email || '—')}
                        </td>
                        <td>
                          <span className={`badge ${f.active ? 'scheduled' : 'archived'}`}>
                            {f.active ? 'ACTIVE' : 'INACTIVE'}
                          </span>
                        </td>
                        <td>
                          <div className="row-actions">
                            {isEditing ? (
                              <>
                                <button type="button" className="btn btn-primary btn-xs" onClick={() => saveFacultyMember(f.id)}>
                                  Save
                                </button>
                                <button type="button" className="btn btn-outline btn-xs" onClick={() => { setFacultyEditId(null); setFacultyEditDraft({}); }}>
                                  Cancel
                                </button>
                              </>
                            ) : (
                              <>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-xs"
                                  onClick={() => { setFacultyEditId(f.id); setFacultyEditDraft({ name: f.name, role: f.role, email: f.email }); }}
                                >
                                  Edit
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-danger-outline btn-xs"
                                  onClick={() => removeFacultyMember(f.id, f.name)}
                                >
                                  Delete
                                </button>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  {!facultyList.length && (
                    <tr><td colSpan="5" className="empty-cell">No faculty members yet. Add lecturers and mentors above to use bulk assignment.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {isPM && view === 'create' && (
          <>
            <div className="wizard-stepper">
              {WIZARD_STEPS.map((s) => {
                const isActive = step === s.num;
                const isDone =
                  (s.num === 1 && activeQual && activeQual.module_count > 0) ||
                  (s.num === 2 && qualReady) ||
                  (s.num === 3 && countryEntries.length > 0 && selectedCountries.length > 0);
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
              <div className={`wizard-split ${showAiPanel ? '' : 'ai-collapsed'}`}>
                <section className="card wizard-split-main">
                  <div className="card-head">
                    <div>
                      <h2>Qualification &amp; Modules</h2>
                      <p>Select an existing qualification to reuse its modules, or create a new one and upload its Modules CSV.</p>
                    </div>
                    <div className="export-group">
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => openExport(`${API}/templates/modules`)}>
                        Download Template
                      </button>
                      <label className={`btn btn-primary btn-sm file-btn ${!activeQual ? 'disabled' : ''}`}>
                        {activeQual?.module_count > 0 ? 'Update Modules CSV' : 'Import Modules CSV'}
                        <input type="file" accept=".csv,.xlsx" onChange={uploadModules} disabled={!activeQual} hidden />
                      </label>
                      {!showAiPanel && (
                        <button
                          type="button"
                          className="btn btn-sm btn-ai-toggle"
                          onClick={() => setShowAiPanel(true)}
                        >
                          Show Smart AI
                        </button>
                      )}
                    </div>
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
                                className="btn btn-outline btn-sm"
                                onClick={syncModuleDurations}
                                title="Calculate and save each module's duration days from Topics Master"
                              >
                                Sync Days from Topics
                              </button>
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
                        </div>
                      </div>

                      {activeQual.modules?.length > 0 ? (
                        <div className="table-wrap">
                          <table className="qual-modules-table">
                            <thead>
                              <tr>
                                <th className="qm-order">Order</th>
                                <th className="qm-code">Module Code</th>
                                <th className="qm-name">Module Name</th>
                                <th className="qm-num">Duration Days</th>
                                <th className="qm-num">Total Learning Hours</th>
                                <th className="qm-topics">Topics</th>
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
                                    <td className="cell-title qm-code-cell">{m.module_code}</td>
                                    <td className="qm-name-cell">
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

                {showAiPanel && (
                  <aside className="wizard-split-ai">
                    <div className="ai-panel-header">
                      <div>
                        <strong>Smart AI Import</strong>
                        <span className="smart-badge">Optional</span>
                      </div>
                      <button type="button" className="btn btn-outline btn-xs" onClick={() => setShowAiPanel(false)}>
                        Hide
                      </button>
                    </div>
                    <p className="ai-panel-desc">
                      Uploading a custom Excel/CSV that doesn&apos;t match our template? Use Groq AI to map columns automatically, or hide this panel to use standard import.
                    </p>
                    {!activeQual && (
                      <div className="readiness-box warn" style={{ marginBottom: 10 }}>
                        Select or create a qualification on the left first.
                      </div>
                    )}
                    <SmartImportPanel
                      compact
                      importType="modules"
                      title={activeQual ? `Modules (${activeQual.code})` : 'Modules'}
                      placeholder='e.g. "Use Learning Design tab, map Unit Code to module_code"'
                      onConfirmImport={uploadModulesMapped}
                      disabled={!activeQual}
                    />
                  </aside>
                )}
              </div>
            )}

            {step === 2 && (
              <div className={`wizard-split ${showAiPanel ? '' : 'ai-collapsed'}`}>
                <section className="card wizard-split-main">
                  <div className="card-head">
                    <div>
                      <h2>Topics Master {activeQual ? `(${activeQual.code})` : ''}</h2>
                      <p>Review or edit existing topics per module, or upload an updated Topics Master CSV.</p>
                    </div>
                    <div className="export-group">
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => openExport(`${API}/templates/topics`)}>
                        Download Template
                      </button>
                      <label className="btn btn-primary btn-sm file-btn">
                        Import Topics CSV
                        <input type="file" accept=".csv,.xlsx" onChange={uploadTopics} hidden />
                      </label>
                      {!showAiPanel && (
                        <button
                          type="button"
                          className="btn btn-sm btn-ai-toggle"
                          onClick={() => setShowAiPanel(true)}
                        >
                          Show Smart AI
                        </button>
                      )}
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
                              <table className="topics-master-table">
                                <thead>
                                  <tr>
                                    <th className="tm-sid">Session ID</th>
                                    <th className="tm-day">Day</th>
                                    <th className="tm-code">Code</th>
                                    <th className="tm-type">Type</th>
                                    <th className="tm-mode">Mode</th>
                                    <th className="tm-details">Topic Details</th>
                                    <th className="tm-hrs">Hrs</th>
                                    <th className="tm-role">Role</th>
                                    {topicEditMode && <th className="tm-save">Save</th>}
                                  </tr>
                                </thead>
                                <tbody>
                                  {topicRows.map((t, idx) => {
                                    const draft = topicEdits[t.id] || {};
                                    const updateDraft = (k, v) =>
                                      setTopicEdits((prev) => ({ ...prev, [t.id]: { ...prev[t.id], [k]: v } }));
                                    return (
                                      <tr key={t.id}>
                                        <td className="center-cell"><b>{topicSessionOffset + idx + 1}</b></td>
                                        <td className="center-cell">{t.session_day}</td>
                                        <td className="tm-code-cell">{t.session_code || '—'}</td>
                                        <td className="center-cell">{t.session_type}</td>
                                        <td className="center-cell">
                                          {topicEditMode ? (
                                            <input
                                              className="inline-input"
                                              style={{ width: 112 }}
                                              defaultValue={t.delivery_mode || ''}
                                              onChange={(e) => updateDraft('delivery_mode', e.target.value)}
                                            />
                                          ) : (
                                            <span className={`badge ${isSyncMode(t.delivery_mode) ? 'sync' : 'async'}`}>{t.delivery_mode}</span>
                                          )}
                                        </td>
                                        <td className="tm-details-cell">
                                          {topicEditMode ? (
                                            <input className="inline-input" defaultValue={t.topic_details} onChange={(e) => updateDraft('topic_details', e.target.value)} />
                                          ) : t.topic_details}
                                        </td>
                                        <td className="center-cell">
                                          {topicEditMode ? (
                                            <input className="inline-input" type="number" step="0.5" defaultValue={t.duration_hours} onChange={(e) => updateDraft('duration_hours', e.target.value)} />
                                          ) : t.duration_hours}
                                        </td>
                                        <td className="tm-role-cell center-cell">
                                          {topicEditMode ? (
                                            <input className="inline-input" defaultValue={t.faculty_role || ''} onChange={(e) => updateDraft('faculty_role', e.target.value)} />
                                          ) : (t.faculty_role || '—')}
                                        </td>
                                        {topicEditMode && (
                                          <td className="center-cell">
                                            <button
                                              type="button"
                                              className="btn btn-primary btn-xs"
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

                {showAiPanel && (
                  <aside className="wizard-split-ai">
                    <div className="ai-panel-header">
                      <div>
                        <strong>Smart AI Import</strong>
                        <span className="smart-badge">Optional</span>
                      </div>
                      <button type="button" className="btn btn-outline btn-xs" onClick={() => setShowAiPanel(false)}>
                        Hide
                      </button>
                    </div>
                    <p className="ai-panel-desc">
                      Upload any custom Topics Master Excel/CSV — Groq AI detects sheets, maps columns, and extracts module codes from session codes.
                    </p>
                    <SmartImportPanel
                      compact
                      importType="topics"
                      title={activeQual ? `Topics (${activeQual.code})` : 'Topics Master'}
                      placeholder='e.g. "Map Session Title to topic_details"'
                      onConfirmImport={uploadTopicsMapped}
                      disabled={false}
                    />
                  </aside>
                )}
              </div>
            )}

            {step === 3 && (
              <div className={`wizard-split ${showAiPanel ? '' : 'ai-collapsed'}`}>
                <section className="card wizard-split-main">
                  <div className="card-head">
                    <div>
                      <h2>Country &amp; Public Holidays</h2>
                      <p>Country-level data — shared across all qualifications running in the same country.</p>
                    </div>
                    <div className="export-group">
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => openExport(`${API}/templates/holidays`)}>
                        Download Template
                      </button>
                      <label className="btn btn-primary btn-sm file-btn">
                        Import Holidays CSV
                        <input type="file" accept=".csv,.xlsx" onChange={uploadHolidays} hidden />
                      </label>
                      {!showAiPanel && (
                        <button
                          type="button"
                          className="btn btn-sm btn-ai-toggle"
                          onClick={() => setShowAiPanel(true)}
                        >
                          Show Smart AI
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="country-select-box">
                    <div className="country-select-head">
                      <div>
                        <strong>1. Select Countries for This Schedule</strong>
                        <p>Select one or more countries for multi-country intakes. Public holidays from all selected countries will be excluded when generating the schedule.</p>
                      </div>
                      <span className={`badge ${selectedCountries.length > 0 ? 'scheduled' : 'review_required'}`}>
                        {selectedCountries.length > 0
                          ? `${selectedCountries.length} selected: ${selectedCountries.join(', ')}`
                          : 'None selected'}
                      </span>
                    </div>

                    <div className="country-select-grid">
                      {countryEntries.map(([code, cnt]) => {
                        const active = selectedCountries.includes(code);
                        return (
                          <label key={code} className={`country-check-card ${active ? 'active' : ''}`}>
                            <input
                              type="checkbox"
                              checked={active}
                              onChange={() => {
                                setSelectedCountries((prev) =>
                                  active ? prev.filter((c) => c !== code) : [...prev, code],
                                );
                                if (!active) {
                                  setSelectedCountry(code);
                                  setHolidayFilterCountry(code);
                                  setNewHolidayDraft((d) => ({ ...d, country_code: code }));
                                }
                              }}
                            />
                            <div className="country-check-info">
                              <strong>{formatCountryLabel(code)}</strong>
                              <span>{cnt} holidays in database</span>
                            </div>
                          </label>
                        );
                      })}
                      <button
                        type="button"
                        className={`country-add-card ${addingCountry ? 'active' : ''}`}
                        onClick={() => {
                          setAddingCountry((v) => !v);
                          setSelectedCountry(addingCountry ? '' : '__NEW__');
                        }}
                      >
                        + Add New Country
                      </button>
                    </div>

                    {addingCountry && (
                      <div className="readiness-box warn" style={{ marginTop: 12, marginBottom: 0 }}>
                        <div className="form-grid" style={{ marginBottom: 8 }}>
                          <div className="form-field">
                            <label>New Country Code</label>
                            <input
                              placeholder="e.g. MY, MM, IN, PH"
                              value={newCountryCode}
                              onChange={(e) => {
                                const v = e.target.value.toUpperCase();
                                setNewCountryCode(v);
                                setGroqHolidayCountry(v);
                                setNewHolidayDraft((d) => ({ ...d, country_code: v || 'SG' }));
                              }}
                            />
                          </div>
                        </div>
                        Download the Holidays template above, fill in the country&apos;s dates, and click <b>Import Holidays CSV</b> — or use <b>Smart AI Holidays</b> on the right.
                      </div>
                    )}
                  </div>

                  <div className="wizard-panel">
                    <div className="wizard-panel-head" style={{ flexWrap: 'wrap', gap: 10 }}>
                      <div>
                        <strong>2. Holidays in Database</strong>
                        <span className="db-pill">{filteredHolidays.length} shown</span>
                      </div>
                      <div className="holiday-filter-bar">
                        <select
                          value={holidayFilterCountry}
                          onChange={(e) => {
                            const next = e.target.value;
                            setHolidayFilterCountry(next);
                            setHolidayFilterYear('ALL');
                            if (next !== 'ALL') {
                              setNewHolidayDraft((d) => ({ ...d, country_code: next }));
                            }
                          }}
                          aria-label="Filter holidays by country"
                        >
                          <option value="ALL">All Countries</option>
                          {countryEntries.map(([code]) => (
                            <option key={code} value={code}>{formatCountryLabel(code)}</option>
                          ))}
                        </select>
                        <select
                          value={holidayFilterYear}
                          onChange={(e) => setHolidayFilterYear(e.target.value)}
                          aria-label="Filter holidays by year"
                        >
                          <option value="ALL">All Years</option>
                          {holidayYears.map((yr) => (
                            <option key={yr} value={yr}>{yr}</option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className={`btn btn-sm ${holidayEditMode ? 'btn-gold' : 'btn-outline'}`}
                          onClick={() => {
                            setHolidayEditMode((v) => !v);
                            setHolidayEdits({});
                          }}
                        >
                          {holidayEditMode ? 'Done Editing' : 'Edit Mode'}
                        </button>
                      </div>
                    </div>

                    {holidayEditMode && (
                      <form className="holiday-add-bar" onSubmit={addSingleHoliday}>
                        <input
                          type="date"
                          required
                          value={newHolidayDraft.date}
                          onChange={(e) => setNewHolidayDraft((d) => ({ ...d, date: e.target.value }))}
                        />
                        <input
                          placeholder="Holiday name (e.g. Hari Raya Puasa / Eid)"
                          value={newHolidayDraft.name}
                          onChange={(e) => setNewHolidayDraft((d) => ({ ...d, name: e.target.value }))}
                        />
                        <input
                          placeholder="Code (SG)"
                          maxLength={10}
                          style={{ width: 78, textTransform: 'uppercase' }}
                          value={newHolidayDraft.country_code}
                          onChange={(e) => setNewHolidayDraft((d) => ({ ...d, country_code: e.target.value.toUpperCase() }))}
                        />
                        <button type="submit" className="btn btn-primary btn-sm">+ Add Holiday</button>
                      </form>
                    )}

                    <div className="table-wrap holidays-scroll-wrap">
                      <table className="holidays-table">
                        <thead>
                          <tr>
                            <th style={{ width: holidayEditMode ? 150 : 120 }}>Date</th>
                            <th>Public Holiday</th>
                            <th style={{ width: holidayEditMode ? 90 : 120 }}>Country</th>
                            {holidayEditMode && <th style={{ width: 70 }}>Save</th>}
                          </tr>
                        </thead>
                        <tbody>
                          {filteredHolidays.map((h) => {
                            const draft = holidayEdits[h.id] || {};
                            const updateDraft = (k, v) =>
                              setHolidayEdits((prev) => ({ ...prev, [h.id]: { ...prev[h.id], [k]: v } }));
                            return (
                              <tr key={h.id}>
                                <td className="center-cell">
                                  {holidayEditMode ? (
                                    <input
                                      className="inline-input"
                                      type="date"
                                      value={draft.date !== undefined ? draft.date : h.date}
                                      onChange={(e) => updateDraft('date', e.target.value)}
                                    />
                                  ) : formatShortDate(h.date)}
                                </td>
                                <td>
                                  {holidayEditMode ? (
                                    <input
                                      className="inline-input"
                                      value={draft.name !== undefined ? draft.name : (h.name || '')}
                                      placeholder="Holiday name"
                                      onChange={(e) => updateDraft('name', e.target.value)}
                                    />
                                  ) : (h.name || '—')}
                                </td>
                                <td className="center-cell">
                                  {holidayEditMode ? (
                                    <input
                                      className="inline-input"
                                      maxLength={10}
                                      style={{ textAlign: 'center', textTransform: 'uppercase' }}
                                      value={draft.country_code !== undefined ? draft.country_code : h.country_code}
                                      onChange={(e) => updateDraft('country_code', e.target.value.toUpperCase())}
                                    />
                                  ) : (
                                    <span className="badge scheduled">{h.country_code}</span>
                                  )}
                                </td>
                                {holidayEditMode && (
                                  <td className="center-cell">
                                    <button
                                      type="button"
                                      className="btn btn-primary btn-xs"
                                      disabled={!Object.keys(draft).length}
                                      onClick={() => saveHolidayEdit(h.id)}
                                    >
                                      Save
                                    </button>
                                  </td>
                                )}
                              </tr>
                            );
                          })}
                          {!filteredHolidays.length && (
                            <tr>
                              <td colSpan={holidayEditMode ? 4 : 3} className="empty-cell">
                                No holidays found for this filter. Import a CSV above or use <b>Smart AI Holidays</b> on the right.
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  <div className="wizard-footer">
                    <button type="button" className="btn btn-outline" onClick={() => setStep(2)}>← Back</button>
                    <button type="button" className="btn btn-primary" onClick={() => setStep(4)}>
                      Next: Schedule Planning →
                    </button>
                  </div>
                </section>

                {showAiPanel && (
                  <aside className="wizard-split-ai">
                    <div className="ai-panel-header">
                      <div>
                        <strong>Smart AI Holidays</strong>
                        <span className="smart-badge">Optional</span>
                      </div>
                      <button type="button" className="btn btn-outline btn-xs" onClick={() => setShowAiPanel(false)}>
                        Hide
                      </button>
                    </div>
                    <p className="ai-panel-desc">
                      Fetch public holidays for any country &amp; year with Groq AI, or map a custom holidays spreadsheet.
                    </p>
                    <div className="ai-mode-pills">
                      <button
                        type="button"
                        className={`ai-mode-pill ${holidaySourceMode === 'groq' ? 'active' : ''}`}
                        onClick={() => setHolidaySourceMode('groq')}
                      >
                        AI Fetch by Year
                      </button>
                      <button
                        type="button"
                        className={`ai-mode-pill ${holidaySourceMode === 'csv' ? 'active' : ''}`}
                        onClick={() => setHolidaySourceMode('csv')}
                      >
                        AI Column Map
                      </button>
                    </div>

                    {holidaySourceMode === 'groq' && (
                      <div className="smart-import-box compact">
                        <div className="smart-import-controls compact">
                          <input
                            className="smart-nlp-input"
                            placeholder="Country (e.g. Singapore, SG, MY, IN, MM)"
                            value={groqHolidayCountry}
                            onChange={(e) => setGroqHolidayCountry(e.target.value)}
                          />
                          <select
                            className="smart-nlp-input"
                            value={groqHolidayYear}
                            onChange={(e) => setGroqHolidayYear(e.target.value)}
                          >
                            <option value="2025">2025</option>
                            <option value="2026">2026</option>
                            <option value="2027">2027</option>
                            <option value="2028">2028</option>
                            <option value="2029">2029</option>
                          </select>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={groqHolidayBusy}
                            onClick={fetchHolidaysGroq}
                          >
                            {groqHolidayBusy ? 'Fetching…' : 'Fetch Holidays'}
                          </button>
                        </div>
                        {groqHolidayError && (
                          <div className="notice err" style={{ marginTop: 10, marginBottom: 0 }}>{groqHolidayError}</div>
                        )}
                        {groqHolidayResult && (
                          <div className="smart-result">
                            <div className="smart-result-head">
                              <div className="smart-result-meta">
                                <span className="badge scheduled">
                                  {groqHolidayResult.country_code} • {groqHolidayResult.year}
                                </span>
                                <span><b>{groqHolidayResult.holidays.length}</b> holidays ({groqHolidayResult.model})</span>
                              </div>
                              <button
                                type="button"
                                className="btn btn-gold btn-sm"
                                disabled={groqHolidayBusy}
                                onClick={saveGroqHolidays}
                              >
                                Confirm &amp; Save to DB
                              </button>
                            </div>
                            {groqHolidayResult.notes && <div className="smart-notes">{groqHolidayResult.notes}</div>}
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
                                  {groqHolidayResult.holidays.map((h, i) => (
                                    <tr key={`${h.date}-${i}`}>
                                      <td>{formatShortDate(h.date)}</td>
                                      <td>{h.name}</td>
                                      <td>{h.country_code}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {holidaySourceMode === 'csv' && (
                      <SmartImportPanel
                        compact
                        importType="holidays"
                        title="Custom Holidays File"
                        placeholder='e.g. "Map Holiday Date to Date"'
                        onConfirmImport={uploadHolidaysMapped}
                        disabled={false}
                      />
                    )}
                  </aside>
                )}
              </div>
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
                      <b>Country Holidays:</b>{' '}
                      {selectedCountries.length > 0
                        ? selectedCountries.map((c) => `${c} (${stats.holiday_countries?.[c] || 0})`).join(', ')
                        : selectedCountry && selectedCountry !== '__NEW__'
                          ? `${selectedCountry} (${stats.holiday_countries?.[selectedCountry] || 0})`
                          : 'All loaded holidays'}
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
                  <h2>{formatCohortCode(selected.course_name || selected.module_code, selected.soc_date)}</h2>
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
                        {editReqOpen ? 'Close Edit Schedule Request' : 'Edit Schedule Request'}
                      </button>
                      <button
                        type="button"
                        className="btn btn-outline btn-sm"
                        title="Rebuild all sessions from the latest Topics Master and Public Holidays"
                        onClick={async () => {
                          if (!window.confirm('Regenerate all sessions for this cohort using the latest Topics Master & holidays? Existing manual session edits will be replaced.')) return;
                          await rerunRequest(selected.id);
                          setTimeout(async () => {
                            await refresh();
                            await openDetails(selected.id);
                          }, 1800);
                        }}
                      >
                        Regenerate from Topics
                      </button>
                      {activeTab !== 'QUALIFICATION' && (
                        <button
                          className={`btn btn-sm ${editMode ? 'btn-gold' : 'btn-outline'}`}
                          onClick={() => setEditMode((m) => !m)}
                        >
                          {editMode ? 'Done Editing' : 'Edit Mode'}
                        </button>
                      )}
                    </>
                  )}
                  <button className="btn btn-gold btn-sm" onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=compliance`)}>
                    Compliance Bundle (.zip)
                  </button>
                  <button className="btn btn-primary btn-sm" onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=excel`)}>
                    Modules Excel (.zip)
                  </button>
                  <button className="btn btn-outline btn-sm" onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=pdf`)}>
                    Modules PDF (.zip)
                  </button>
                  <button className="btn btn-outline btn-sm" onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=sms`)}>
                    Modules SMS (.zip)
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
                    <div>
                      <div className="qual-summary-title">{selected.course_name || selected.module_code || 'Qualification Schedule'}</div>
                      <div className="qual-summary-intake">{formatIntakeLabel(selected.soc_date)}</div>
                    </div>
                    <div className="export-group">
                      <button
                        className="btn btn-gold btn-sm"
                        onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=compliance`)}
                      >
                        Compliance Bundle (.zip)
                      </button>
                      <button
                        className="btn btn-outline btn-sm"
                        style={{ background: '#ffffff', color: '#193e6b', borderColor: '#ffffff' }}
                        onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=excel`)}
                      >
                        All Excel (.zip)
                      </button>
                      <button
                        className="btn btn-outline btn-sm"
                        style={{ background: 'transparent', color: '#ffffff', borderColor: '#f4ecda' }}
                        onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=pdf`)}
                      >
                        All PDF (.zip)
                      </button>
                      <button
                        className="btn btn-outline btn-sm"
                        style={{ background: 'transparent', color: '#ffffff', borderColor: '#f4ecda' }}
                        onClick={() => openExport(`${API}/requests/${selected.id}/export-all-modules?format=sms`)}
                      >
                        All SMS (.zip)
                      </button>
                    </div>
                  </div>
                  <div className="table-wrap compliance-table-wrap">
                    <table className="compliance-table qual-summary-table">
                      <thead>
                        <tr>
                          <th className="qs-order">Module Order</th>
                          <th className="qs-code">Module Code</th>
                          <th className="qs-name">Module Name</th>
                          <th className="qs-date">SOC</th>
                          <th className="qs-date">EOC</th>
                          <th className="qs-downloads">Downloads</th>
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
                            <td className="center-cell">
                              <div className="row-export-btns">
                                <button
                                  type="button"
                                  className="btn btn-primary btn-xs"
                                  onClick={() => openExport(`${API}/requests/${selected.id}/export?format=excel&module_code=${encodeURIComponent(row.modCode)}`)}
                                >
                                  Excel
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-gold btn-xs"
                                  onClick={() => openExport(`${API}/requests/${selected.id}/export?format=pdf&module_code=${encodeURIComponent(row.modCode)}`)}
                                >
                                  PDF
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-xs"
                                  onClick={() => openExport(`${API}/requests/${selected.id}/export?format=sms&module_code=${encodeURIComponent(row.modCode)}`)}
                                >
                                  SMS
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                        {!learningDesignRows.length && (
                          <tr><td colSpan="6" className="empty-cell">No modules scheduled yet.</td></tr>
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
                        {editMode && isPM && <th style={{ width: 68 }}>Save</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {learningDesignRows.map((row) => {
                        const rowId = row.id || row.modCode;
                        const draft = ldEdits[rowId] || {};
                        const updateLd = (k, v) =>
                          setLdEdits((prev) => ({ ...prev, [rowId]: { ...prev[rowId], [k]: v } }));
                        const liveTotal = COMPLIANCE_ACTIVITY_COLS.reduce((sum, c) => {
                          const val = draft[c.key] !== undefined ? Number(draft[c.key] || 0) : Number(row[c.key] || 0);
                          return sum + (Number.isFinite(val) ? val : 0);
                        }, 0);
                        return (
                          <tr key={row.modCode}>
                            <td className="center-cell">{row.slNo}</td>
                            <td className="ld-name-cell">
                              {editMode && isPM && row.id ? (
                                <input
                                  className="inline-input"
                                  value={draft.modName !== undefined ? draft.modName : row.modName}
                                  onChange={(e) => updateLd('modName', e.target.value)}
                                />
                              ) : row.modName}
                            </td>
                            <td className="cell-title center-cell">{row.modCode}</td>
                            <td className="center-cell">{formatShortDate(row.soc)}</td>
                            <td className="center-cell">{formatShortDate(row.eoc)}</td>
                            {COMPLIANCE_ACTIVITY_COLS.map((c) => (
                              <td key={c.key} className="center-cell">
                                {editMode && isPM && row.id ? (
                                  <input
                                    className="inline-input"
                                    type="number"
                                    step="0.5"
                                    min="0"
                                    style={{ width: 56, textAlign: 'center' }}
                                    value={draft[c.key] !== undefined ? draft[c.key] : row[c.key]}
                                    onChange={(e) => updateLd(c.key, e.target.value)}
                                  />
                                ) : row[c.key].toFixed(1)}
                              </td>
                            ))}
                            <td className="center-cell"><b>{liveTotal.toFixed(1)}</b></td>
                            {editMode && isPM && (
                              <td className="center-cell">
                                {row.id ? (
                                  <button
                                    type="button"
                                    className="btn btn-primary btn-xs"
                                    onClick={() => saveLearningDesignRow(row)}
                                  >
                                    Save
                                  </button>
                                ) : '—'}
                              </td>
                            )}
                          </tr>
                        );
                      })}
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
                        onClick={() => openExport(`${API}/requests/${selected.id}/export?format=excel&module_code=${encodeURIComponent(activeTab)}`)}
                      >
                        Download Module Excel
                      </button>
                      <button
                        className="btn btn-gold btn-sm"
                        onClick={() => openExport(`${API}/requests/${selected.id}/export?format=pdf&module_code=${encodeURIComponent(activeTab)}`)}
                      >
                        Download Module PDF
                      </button>
                      <button
                        className="btn btn-outline btn-sm"
                        onClick={() => openExport(`${API}/requests/${selected.id}/export?format=sms&module_code=${encodeURIComponent(activeTab)}`)}
                      >
                        Module SMS Import
                      </button>
                    </div>
                  </div>

                  <datalist id="faculty-datalist">
                    {facultyList.map((f) => <option key={f.id} value={f.name}>{f.role}</option>)}
                  </datalist>
                  <datalist id="faculty-datalist-lecturer">
                    {facultyList
                      .filter((f) => /lecturer/i.test(f.role) || !f.role)
                      .map((f) => <option key={f.id} value={f.name}>{f.role}</option>)}
                    {facultyList
                      .filter((f) => f.role && !/lecturer/i.test(f.role))
                      .map((f) => <option key={`o-${f.id}`} value={f.name}>{f.role}</option>)}
                  </datalist>
                  <datalist id="faculty-datalist-mentor">
                    {facultyList
                      .filter((f) => /mentor/i.test(f.role))
                      .map((f) => <option key={f.id} value={f.name}>{f.role}</option>)}
                    {facultyList
                      .filter((f) => !/mentor/i.test(f.role || ''))
                      .map((f) => <option key={`o-${f.id}`} value={f.name}>{f.role}</option>)}
                  </datalist>

                  {isPM && (() => {
                    const showCheckboxes = lecturerApplyTo === 'selected' || mentorApplyTo === 'selected';
                    const modSessions = moduleGroups[activeTab] || [];
                    const allIds = modSessions.map((x) => x.id);
                    const allChecked = allIds.length > 0 && allIds.every((id) => selectedSessionIds.includes(id));
                    return (
                      <>
                        <div className="faculty-assign-panel">
                          <div className="faculty-assign-row">
                            <div className="faculty-assign-field">
                              <label>Lecturer</label>
                              <input
                                list="faculty-datalist-lecturer"
                                placeholder="Choose or type lecturer…"
                                value={bulkLecturer}
                                onChange={(e) => setBulkLecturer(e.target.value)}
                              />
                            </div>
                            <div className="faculty-assign-field scope">
                              <label>Apply To</label>
                              <select value={lecturerApplyTo} onChange={(e) => setLecturerApplyTo(e.target.value)}>
                                <option value="all_sync">All Sync Sessions</option>
                                <option value="selected">Each Single Session (Select Below)</option>
                              </select>
                            </div>
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              disabled={busyAssign}
                              onClick={() => assignModuleFaculty('lecturer', false)}
                            >
                              {busyAssign ? 'Assigning…' : 'Assign Lecturer'}
                            </button>
                          </div>

                          <div className="faculty-assign-row">
                            <div className="faculty-assign-field">
                              <label>Mentor</label>
                              <input
                                list="faculty-datalist-mentor"
                                placeholder="Choose or type mentor…"
                                value={bulkMentor}
                                onChange={(e) => setBulkMentor(e.target.value)}
                              />
                            </div>
                            <div className="faculty-assign-field scope">
                              <label>Apply To</label>
                              <select value={mentorApplyTo} onChange={(e) => setMentorApplyTo(e.target.value)}>
                                <option value="all_sync">All Sync Sessions</option>
                                <option value="selected">Each Single Session (Select Below)</option>
                              </select>
                            </div>
                            <button
                              type="button"
                              className="btn btn-gold btn-sm"
                              disabled={busyAssign}
                              onClick={() => assignModuleFaculty('mentor', false)}
                            >
                              {busyAssign ? 'Assigning…' : 'Assign Mentor'}
                            </button>
                          </div>

                          <div className="faculty-select-helper">
                            {showCheckboxes ? (
                              <div className="export-group">
                                <span className="db-pill" style={{ marginLeft: 0 }}>
                                  Selected: {selectedSessionIds.length} session{selectedSessionIds.length === 1 ? '' : 's'}
                                </span>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-xs"
                                  onClick={() => setSelectedSessionIds(
                                    modSessions.filter((x) => isSyncMode(x.mode)).map((x) => x.id),
                                  )}
                                >
                                  Select All Sync
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-xs"
                                  onClick={() => setSelectedSessionIds(
                                    modSessions.filter((x) => ['FC', 'SA', 'OB', 'EL'].includes(String(x.session_type || '').toUpperCase())).map((x) => x.id),
                                  )}
                                >
                                  Select EL / FC / SA
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-xs"
                                  onClick={() => setSelectedSessionIds(
                                    modSessions.filter((x) => ['AS', 'PM', 'PP', 'PI', 'AP'].includes(String(x.session_type || '').toUpperCase())).map((x) => x.id),
                                  )}
                                >
                                  Select AS / PM / PP
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-xs"
                                  disabled={selectedSessionIds.length === 0}
                                  onClick={() => setSelectedSessionIds([])}
                                >
                                  Clear
                                </button>
                              </div>
                            ) : (
                              <span style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                                Tip: switch Apply To to <b>Each Single Session</b> to tick individual sessions below.
                              </span>
                            )}
                            <button
                              type="button"
                              className="btn btn-outline btn-xs"
                              onClick={() => setView('faculty')}
                            >
                              Manage Faculty ({facultyList.length})
                            </button>
                          </div>
                        </div>

                        {pendingClashWarning && (
                          <div className="clash-alert-box">
                            <div className="clash-alert-head">
                              <strong>⚠ Faculty Clash Detected ({pendingClashWarning.clashes.length} conflict{pendingClashWarning.clashes.length === 1 ? '' : 's'})</strong>
                              <div className="export-group">
                                <button type="button" className="btn btn-outline btn-xs" onClick={() => setPendingClashWarning(null)}>
                                  Cancel
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-danger-outline btn-xs"
                                  onClick={() => assignModuleFaculty(pendingClashWarning.roleType, true)}
                                >
                                  Assign Anyway (Override)
                                </button>
                              </div>
                            </div>
                            <ul>
                              {pendingClashWarning.clashes.slice(0, 8).map((c, i) => (
                                <li key={i}>
                                  <b>{c.faculty_name}</b> on {formatShortDate(c.date)} ({c.time}) conflicts with <b>{c.conflict_cohort}</b> / {c.conflict_module} ({c.conflict_time})
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        <div className="table-wrap compliance-table-wrap">
                          <table className="compliance-table">
                            <thead>
                              <tr>
                                {showCheckboxes && (
                                  <th style={{ width: 38 }}>
                                    <input
                                      type="checkbox"
                                      checked={allChecked}
                                      onChange={(e) => setSelectedSessionIds(e.target.checked ? allIds : [])}
                                      aria-label="Select all sessions in module"
                                    />
                                  </th>
                                )}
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
                              {modSessions.map((s, idx) => {
                                const draft = edits[s.id] || {};
                                const updateDraft = (k, v) =>
                                  setEdits((prev) => ({ ...prev, [s.id]: { ...prev[s.id], [k]: v } }));
                                const isSync = isSyncMode(s.mode);
                                const typeMode = formatSessionTypeMode(s);
                                const timeDisplay = isSync ? `${s.start_time} - ${s.end_time}` : 'Before Next Sync Session';
                                const isChecked = selectedSessionIds.includes(s.id);
                                return (
                                  <tr key={s.id || s.session_number} className={showCheckboxes && isChecked ? 'row-selected' : ''}>
                                    {showCheckboxes && (
                                      <td className="center-cell">
                                        <input
                                          type="checkbox"
                                          checked={isChecked}
                                          onChange={() => toggleSessionSelection(s.id)}
                                          aria-label={`Select session ${idx + 1}`}
                                        />
                                      </td>
                                    )}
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
                                        <input
                                          className="inline-input"
                                          list="faculty-datalist"
                                          defaultValue={s.faculty_name || ''}
                                          onChange={(e) => updateDraft('faculty_name', e.target.value)}
                                        />
                                      ) : (
                                        <span>{s.faculty_name || 'TBA'}</span>
                                      )}
                                      {clashBySessionId[s.id]?.length > 0 && (
                                        <span
                                          className="clash-badge"
                                          title={clashBySessionId[s.id]
                                            .map((c) => `Clashes with ${c.conflict_cohort} / ${c.conflict_module} (${c.conflict_time})`)
                                            .join('\n')}
                                        >
                                          ⚠ Clash
                                        </span>
                                      )}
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
                      </>
                    );
                  })()}

                  {!isPM && (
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
                          </tr>
                        </thead>
                        <tbody>
                          {(moduleGroups[activeTab] || []).map((s, idx) => {
                            const isSync = isSyncMode(s.mode);
                            const typeMode = formatSessionTypeMode(s);
                            const timeDisplay = isSync ? `${s.start_time} - ${s.end_time}` : 'Before Next Sync Session';
                            return (
                              <tr key={s.id || s.session_number}>
                                <td className="center-cell">{idx + 1}</td>
                                <td className="center-cell">
                                  <span className={`badge ${isSync ? 'sync' : 'async'}`}>{typeMode}</span>
                                </td>
                                <td style={{ minWidth: 240 }}>{s.session_details || '—'}</td>
                                <td className="center-cell">{s.duration_hours ?? '—'}</td>
                                <td className="center-cell">{s.faculty_name || 'TBA'}</td>
                                <td className="center-cell">{s.date}</td>
                                <td className="center-cell">{(s.day || '').slice(0, 3)}</td>
                                <td className="center-cell">{timeDisplay}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </section>
          </>
        )}
      </main>
      {importPreview && (
        <ImportPreviewModal
          preview={importPreview.data}
          file={importPreview.file}
          importMode={importPreview.importMode}
          onChangeMode={(mode) => setImportPreview((p) => (p ? { ...p, importMode: mode } : p))}
          onPickAnotherFile={(nextFile) =>
            openImportPreview({
              importType: importPreview.importType,
              file: nextFile,
              targetCode: importPreview.targetCode,
              countryCode: importPreview.countryCode,
              defaultMode: importPreview.importMode,
              onSaved: importPreview.onSaved,
            })
          }
          onCancel={() => setImportPreview(null)}
          onConfirm={confirmImportPreview}
          busy={busyCommitImport}
        />
      )}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
