/**
 * Role-gated Admin Dashboard (ADMIN only) providing full CRUD management across
 * Users, Qualifications, Modules, Topics Master, Schedules, and Faculty Directory.
 */
import React, { useEffect, useState } from 'react';

const ADMIN_TABS = [
  { key: 'users', label: 'Users' },
  { key: 'qualifications', label: 'Qualifications' },
  { key: 'modules', label: 'Modules' },
  { key: 'topics', label: 'Topics' },
  { key: 'schedules', label: 'Schedules' },
  { key: 'faculty', label: 'Faculty' },
];

export default function AdminDashboard({
  apiBase,
  authFetch,
  authDownloadUrl,
  currentUser,
  qualifications,
  rows,
  facultyList,
  refresh,
  flash,
  onViewSchedule,
  onBackToControlRoom,
  formatCohortCode,
  openImportPreview,
}) {
  const [tab, setTab] = useState('users');

  // a) Users
  const [users, setUsers] = useState([]);
  const [userForm, setUserForm] = useState({
    username: '',
    display_name: '',
    email: '',
    password: '',
    role: 'PM',
  });
  const [userEditId, setUserEditId] = useState(null);
  const [userEditDraft, setUserEditDraft] = useState({});

  // b) Qualifications
  const [qualForm, setQualForm] = useState({ code: '', name: '', mode: 'Full-Time', default_duration_months: '5' });
  const [qualEditId, setQualEditId] = useState(null);
  const [qualEditDraft, setQualEditDraft] = useState({});

  // c) Modules
  const [modQualCode, setModQualCode] = useState('');
  const [modForm, setModForm] = useState({
    module_order: '',
    module_code: '',
    module_name: '',
    duration_days: '',
    el_hours: '0',
    fc_hours: '0',
    as_hours: '0',
    pp_hours: '0',
    pi_hours: '0',
    ap_hours: '0',
    sa_hours: '0',
  });
  const [modEditId, setModEditId] = useState(null);
  const [modEditDraft, setModEditDraft] = useState({});

  // d) Topics
  const [topicQualCode, setTopicQualCode] = useState('');
  const [topicModCode, setTopicModCode] = useState('');
  const [topicRows, setTopicRows] = useState([]);
  const [topicForm, setTopicForm] = useState({
    session_day: '1',
    session_order: '1',
    session_code: '',
    session_type: 'FC',
    delivery_mode: 'SYNC',
    topic_details: '',
    duration_hours: '3',
    faculty_role: '',
  });
  const [topicEditId, setTopicEditId] = useState(null);
  const [topicEditDraft, setTopicEditDraft] = useState({});

  // e) Schedules
  const [schedSearch, setSchedSearch] = useState('');
  const [schedStatus, setSchedStatus] = useState('ALL');

  // f) Faculty
  const [facForm, setFacForm] = useState({ name: '', role: 'Lecturer', email: '' });
  const [facEditId, setFacEditId] = useState(null);
  const [facEditDraft, setFacEditDraft] = useState({});

  const loadUsers = async () => {
    try {
      const res = await authFetch(`${apiBase}/admin/users`);
      if (res.ok) setUsers(await res.json());
    } catch {
      /* handled by authFetch */
    }
  };

  useEffect(() => {
    if (tab === 'users') loadUsers();
  }, [tab]);

  useEffect(() => {
    if (!modQualCode && qualifications.length) {
      setModQualCode(qualifications[0].code);
    }
    if (!topicQualCode && qualifications.length) {
      setTopicQualCode(qualifications[0].code);
    }
  }, [qualifications]);

  const activeTopicQual = qualifications.find((q) => q.code === topicQualCode) || null;
  useEffect(() => {
    if (activeTopicQual?.modules?.length) {
      const stillValid = activeTopicQual.modules.some((m) => m.module_code === topicModCode);
      if (!stillValid) setTopicModCode(activeTopicQual.modules[0].module_code);
    } else {
      setTopicModCode('');
      setTopicRows([]);
    }
  }, [activeTopicQual]);

  const loadTopics = async (mc) => {
    if (!mc) {
      setTopicRows([]);
      return;
    }
    const res = await authFetch(`${apiBase}/topics?module_code=${encodeURIComponent(mc)}`);
    if (res.ok) setTopicRows(await res.json());
  };

  useEffect(() => {
    if (tab === 'topics' && topicModCode) {
      loadTopics(topicModCode);
    }
  }, [tab, topicModCode]);

  const activeModQual = qualifications.find((q) => q.code === modQualCode) || null;

  // --- User handlers ---
  const createUser = async (e) => {
    e.preventDefault();
    try {
      const res = await authFetch(`${apiBase}/admin/users`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(userForm),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not create user.');
      setUserForm({ username: '', display_name: '', email: '', password: '', role: 'PM' });
      await loadUsers();
      flash('ok', `Created user "${data.username}" (${data.role}).`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveUser = async (id) => {
    try {
      const payload = { ...userEditDraft };
      if (!payload.password) delete payload.password;
      const res = await authFetch(`${apiBase}/admin/users/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update user.');
      setUserEditId(null);
      setUserEditDraft({});
      await loadUsers();
      flash('ok', 'User updated.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const deleteUser = async (id, username) => {
    if (!window.confirm(`Delete user "${username}"? This cannot be undone.`)) return;
    try {
      const res = await authFetch(`${apiBase}/admin/users/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not delete user.');
      await loadUsers();
      flash('ok', `Deleted user "${username}".`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  // --- Qualification handlers ---
  const createQual = async (e) => {
    e.preventDefault();
    try {
      const res = await authFetch(`${apiBase}/qualifications`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          code: qualForm.code.trim().toUpperCase(),
          name: qualForm.name.trim() || qualForm.code.trim().toUpperCase(),
          mode: qualForm.mode,
          default_duration_months: qualForm.default_duration_months ? Number(qualForm.default_duration_months) : null,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not create qualification.');
      setQualForm({ code: '', name: '', mode: 'Full-Time', default_duration_months: '5' });
      await refresh();
      flash('ok', `Created qualification ${data.code}.`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveQual = async (id) => {
    try {
      const res = await authFetch(`${apiBase}/admin/qualifications/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(qualEditDraft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update qualification.');
      setQualEditId(null);
      setQualEditDraft({});
      await refresh();
      flash('ok', 'Qualification updated.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const deleteQual = async (id, code) => {
    if (!window.confirm(`Delete qualification "${code}" and ALL its modules?`)) return;
    try {
      const res = await authFetch(`${apiBase}/admin/qualifications/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not delete qualification.');
      await refresh();
      flash('ok', `Deleted qualification "${code}".`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const syncQualDays = async (code) => {
    try {
      const res = await authFetch(`${apiBase}/qualifications/${encodeURIComponent(code)}/sync-durations`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Sync failed.');
      await refresh();
      flash('ok', `Synced ${code} duration days (${data.updated} module(s) updated).`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  // --- Module handlers ---
  const createModule = async (e) => {
    e.preventDefault();
    if (!activeModQual) return;
    try {
      const res = await authFetch(`${apiBase}/admin/qualifications/${activeModQual.id}/modules`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(modForm),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not create module.');
      setModForm({
        module_order: '', module_code: '', module_name: '', duration_days: '',
        el_hours: '0', fc_hours: '0', as_hours: '0', pp_hours: '0', pi_hours: '0', ap_hours: '0', sa_hours: '0',
      });
      await refresh();
      flash('ok', `Created module ${data.module_code}.`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveModule = async (id) => {
    try {
      const res = await authFetch(`${apiBase}/modules/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(modEditDraft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update module.');
      setModEditId(null);
      setModEditDraft({});
      await refresh();
      flash('ok', 'Module updated.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const deleteModule = async (id, code) => {
    if (!window.confirm(`Delete module "${code}"?`)) return;
    try {
      const res = await authFetch(`${apiBase}/admin/modules/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not delete module.');
      await refresh();
      flash('ok', `Deleted module "${code}".`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const importModulesCsv = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !modQualCode) return;
    await openImportPreview({
      importType: 'modules',
      file,
      targetCode: modQualCode,
      defaultMode: 'replace',
      onSaved: (data) => {
        flash('ok', `Modules saved (${data.imported ?? 0} new, ${data.updated ?? 0} updated, ${data.skipped ?? 0} skipped).`);
      },
    });
  };

  // --- Topic handlers ---
  const createTopic = async (e) => {
    e.preventDefault();
    if (!topicModCode) return;
    try {
      const res = await authFetch(`${apiBase}/admin/topics`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...topicForm, module_code: topicModCode }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not create topic.');
      setTopicForm({
        session_day: '1', session_order: '1', session_code: '',
        session_type: 'FC', delivery_mode: 'SYNC', topic_details: '', duration_hours: '3', faculty_role: '',
      });
      await loadTopics(topicModCode);
      await refresh();
      flash('ok', 'Added topic row.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveTopic = async (id) => {
    try {
      const res = await authFetch(`${apiBase}/topics/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(topicEditDraft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update topic.');
      setTopicEditId(null);
      setTopicEditDraft({});
      await loadTopics(topicModCode);
      await refresh();
      flash('ok', 'Topic updated.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const deleteTopic = async (id) => {
    if (!window.confirm('Delete this topic row?')) return;
    try {
      const res = await authFetch(`${apiBase}/admin/topics/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not delete topic.');
      await loadTopics(topicModCode);
      await refresh();
      flash('ok', 'Topic deleted.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const clearModuleTopics = async () => {
    if (!topicModCode) return;
    if (!window.confirm(`Delete ALL topics for module "${topicModCode}"?`)) return;
    try {
      const res = await authFetch(`${apiBase}/admin/topics?module_code=${encodeURIComponent(topicModCode)}`, {
        method: 'DELETE',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not clear topics.');
      await loadTopics(topicModCode);
      await refresh();
      flash('ok', `Cleared ${data.deleted_count} topic(s) from ${topicModCode}.`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const importTopicsCsv = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    await openImportPreview({
      importType: 'topics',
      file,
      defaultMode: 'replace',
      onSaved: async (data) => {
        await loadTopics(topicModCode);
        flash('ok', `Topics saved (${data.imported ?? 0} new, ${data.updated ?? 0} updated, ${data.skipped ?? 0} skipped).`);
      },
    });
  };

  // --- Schedule handlers ---
  const setScheduleStatus = async (id, status) => {
    try {
      const res = await authFetch(`${apiBase}/admin/requests/${id}/status`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Status update failed.');
      await refresh();
      flash('ok', `Schedule status updated to ${status}.`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const rerunSchedule = async (id) => {
    try {
      const res = await authFetch(`${apiBase}/requests/${id}/run`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Re-run failed.');
      flash('ok', 'Schedule re-run queued.');
      setTimeout(refresh, 1500);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const forceDeleteSchedule = async (id, label) => {
    if (!window.confirm(`FORCE DELETE schedule "${label}" and ALL its sessions permanently?`)) return;
    try {
      const res = await authFetch(`${apiBase}/admin/requests/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Delete failed.');
      await refresh();
      flash('ok', `Deleted schedule "${label}".`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  // --- Faculty handlers ---
  const createFaculty = async (e) => {
    e.preventDefault();
    try {
      const res = await authFetch(`${apiBase}/faculty`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(facForm),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not add faculty.');
      setFacForm({ name: '', role: 'Lecturer', email: '' });
      await refresh();
      flash('ok', `Added faculty "${data.name}".`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const saveFaculty = async (id) => {
    try {
      const res = await authFetch(`${apiBase}/faculty/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(facEditDraft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update faculty.');
      setFacEditId(null);
      setFacEditDraft({});
      await refresh();
      flash('ok', 'Faculty updated.');
    } catch (err) {
      flash('err', err.message);
    }
  };

  const deleteFaculty = async (id, name) => {
    if (!window.confirm(`Delete faculty "${name}"?`)) return;
    try {
      const res = await authFetch(`${apiBase}/faculty/${id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(await res.text());
      await refresh();
      flash('ok', `Deleted faculty "${name}".`);
    } catch (err) {
      flash('err', err.message);
    }
  };

  const importFacultyCsv = async (e) => {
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

  const filteredSchedules = rows.filter((r) => {
    if (schedStatus !== 'ALL' && r.status !== schedStatus) return false;
    const q = schedSearch.trim().toLowerCase();
    if (!q) return true;
    const label = formatCohortCode(r.course_name || r.module_code, r.soc_date).toLowerCase();
    return label.includes(q) || String(r.course_name || '').toLowerCase().includes(q) || String(r.soc_date || '').includes(q);
  });

  return (
    <section className="card">
      <div className="card-head" style={{ flexWrap: 'wrap' }}>
        <div>
          <h2>System Administration</h2>
          <p>Full CRUD management across users, qualifications, modules, topics, schedules, and faculty.</p>
        </div>
        <button type="button" className="btn btn-outline btn-sm" onClick={onBackToControlRoom}>
          ← Back to Control Room
        </button>
      </div>

      <div className="admin-tabs">
        {ADMIN_TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            className={`tab-btn ${tab === t.key ? 'active' : ''}`}
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* a) USER MANAGEMENT */}
      {tab === 'users' && (
        <>
          <form className="admin-form-grid" onSubmit={createUser}>
            <input required placeholder="Username" value={userForm.username} onChange={(e) => setUserForm((f) => ({ ...f, username: e.target.value }))} />
            <input required placeholder="Display Name" value={userForm.display_name} onChange={(e) => setUserForm((f) => ({ ...f, display_name: e.target.value }))} />
            <input type="email" placeholder="Email (optional)" value={userForm.email} onChange={(e) => setUserForm((f) => ({ ...f, email: e.target.value }))} />
            <input required type="password" minLength={6} placeholder="Password (min 6)" value={userForm.password} onChange={(e) => setUserForm((f) => ({ ...f, password: e.target.value }))} />
            <select value={userForm.role} onChange={(e) => setUserForm((f) => ({ ...f, role: e.target.value }))}>
              <option value="ADMIN">ADMIN</option>
              <option value="PM">PM</option>
              <option value="LA">LA</option>
            </select>
            <button type="submit" className="btn btn-primary btn-sm">+ Create User</button>
          </form>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Username</th>
                  <th>Display Name</th>
                  <th>Email</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>New Password</th>
                  <th style={{ width: 150 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const isEditing = userEditId === u.id;
                  const isSelf = u.id === currentUser?.id;
                  return (
                    <tr key={u.id}>
                      <td className="cell-title">{u.username}{isSelf ? ' (You)' : ''}</td>
                      <td>
                        {isEditing ? (
                          <input className="inline-input" value={userEditDraft.display_name ?? u.display_name} onChange={(e) => setUserEditDraft((d) => ({ ...d, display_name: e.target.value }))} />
                        ) : u.display_name}
                      </td>
                      <td>
                        {isEditing ? (
                          <input className="inline-input" type="email" value={userEditDraft.email ?? u.email} onChange={(e) => setUserEditDraft((d) => ({ ...d, email: e.target.value }))} />
                        ) : (u.email || '—')}
                      </td>
                      <td>
                        {isEditing ? (
                          <select className="inline-input" disabled={isSelf} value={userEditDraft.role ?? u.role} onChange={(e) => setUserEditDraft((d) => ({ ...d, role: e.target.value }))}>
                            <option value="ADMIN">ADMIN</option>
                            <option value="PM">PM</option>
                            <option value="LA">LA</option>
                          </select>
                        ) : (
                          <span className={`role-badge ${u.role.toLowerCase()}`}>{u.role}</span>
                        )}
                      </td>
                      <td>
                        {isEditing ? (
                          <select className="inline-input" disabled={isSelf} value={String(userEditDraft.active ?? u.active)} onChange={(e) => setUserEditDraft((d) => ({ ...d, active: e.target.value === 'true' }))}>
                            <option value="true">ACTIVE</option>
                            <option value="false">INACTIVE</option>
                          </select>
                        ) : (
                          <span className={`badge ${u.active ? 'scheduled' : 'archived'}`}>{u.active ? 'ACTIVE' : 'INACTIVE'}</span>
                        )}
                      </td>
                      <td>
                        {isEditing ? (
                          <input className="inline-input" type="password" placeholder="Leave blank to keep" onChange={(e) => setUserEditDraft((d) => ({ ...d, password: e.target.value }))} />
                        ) : '••••••'}
                      </td>
                      <td>
                        <div className="row-actions">
                          {isEditing ? (
                            <>
                              <button type="button" className="btn btn-primary btn-xs" onClick={() => saveUser(u.id)}>Save</button>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setUserEditId(null); setUserEditDraft({}); }}>Cancel</button>
                            </>
                          ) : (
                            <>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setUserEditId(u.id); setUserEditDraft({ display_name: u.display_name, email: u.email, role: u.role, active: u.active }); }}>Edit</button>
                              <button type="button" className="btn btn-danger-outline btn-xs" disabled={isSelf} onClick={() => deleteUser(u.id, u.username)}>Delete</button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* b) QUALIFICATION MANAGEMENT */}
      {tab === 'qualifications' && (
        <>
          <form className="admin-form-grid" onSubmit={createQual}>
            <input required placeholder="Code (e.g. ADAP-FDAD)" value={qualForm.code} onChange={(e) => setQualForm((f) => ({ ...f, code: e.target.value.toUpperCase() }))} />
            <input placeholder="Qualification Name" value={qualForm.name} onChange={(e) => setQualForm((f) => ({ ...f, name: e.target.value }))} />
            <select value={qualForm.mode} onChange={(e) => setQualForm((f) => ({ ...f, mode: e.target.value }))}>
              <option value="Full-Time">Full-Time</option>
              <option value="Part-Time">Part-Time</option>
              <option value="Workshop">Workshop</option>
            </select>
            <input type="number" min="1" placeholder="Default Months" value={qualForm.default_duration_months} onChange={(e) => setQualForm((f) => ({ ...f, default_duration_months: e.target.value }))} />
            <button type="submit" className="btn btn-primary btn-sm">+ Create Qualification</button>
          </form>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Mode</th>
                  <th>Modules</th>
                  <th>Ready</th>
                  <th style={{ width: 220 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {qualifications.map((q) => {
                  const isEditing = qualEditId === q.id;
                  return (
                    <tr key={q.id}>
                      <td className="cell-title">
                        {isEditing ? (
                          <input className="inline-input" value={qualEditDraft.code ?? q.code} onChange={(e) => setQualEditDraft((d) => ({ ...d, code: e.target.value.toUpperCase() }))} />
                        ) : q.code}
                      </td>
                      <td>
                        {isEditing ? (
                          <input className="inline-input" value={qualEditDraft.name ?? q.name} onChange={(e) => setQualEditDraft((d) => ({ ...d, name: e.target.value }))} />
                        ) : q.name}
                      </td>
                      <td>
                        {isEditing ? (
                          <select className="inline-input" value={qualEditDraft.mode ?? q.mode} onChange={(e) => setQualEditDraft((d) => ({ ...d, mode: e.target.value }))}>
                            <option value="Full-Time">Full-Time</option>
                            <option value="Part-Time">Part-Time</option>
                            <option value="Workshop">Workshop</option>
                          </select>
                        ) : q.mode}
                      </td>
                      <td className="center-cell">{q.module_count}</td>
                      <td className="center-cell">
                        <span className={`badge ${q.missing_topic_modules.length === 0 && q.module_count > 0 ? 'scheduled' : 'review_required'}`}>
                          {q.ready_modules_count}/{q.module_count}
                        </span>
                      </td>
                      <td>
                        <div className="row-actions">
                          {isEditing ? (
                            <>
                              <button type="button" className="btn btn-primary btn-xs" onClick={() => saveQual(q.id)}>Save</button>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setQualEditId(null); setQualEditDraft({}); }}>Cancel</button>
                            </>
                          ) : (
                            <>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => syncQualDays(q.code)}>Sync Days</button>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setQualEditId(q.id); setQualEditDraft({ code: q.code, name: q.name, mode: q.mode }); }}>Edit</button>
                              <button type="button" className="btn btn-danger-outline btn-xs" onClick={() => deleteQual(q.id, q.code)}>Delete</button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {!qualifications.length && <tr><td colSpan="6" className="empty-cell">No qualifications yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* c) MODULES MANAGEMENT */}
      {tab === 'modules' && (
        <>
          <div className="filter-toolbar" style={{ marginBottom: 12 }}>
            <select value={modQualCode} onChange={(e) => setModQualCode(e.target.value)}>
              {qualifications.map((q) => <option key={q.id} value={q.code}>{q.code} — {q.name}</option>)}
            </select>
            <button type="button" className="btn btn-outline btn-sm" onClick={() => window.open(authDownloadUrl(`${apiBase}/templates/modules`))}>
              Download Template
            </button>
            <label className="btn btn-primary btn-sm file-btn">
              Import Modules CSV
              <input type="file" accept=".csv,.xlsx" onChange={importModulesCsv} hidden />
            </label>
          </div>

          <form className="admin-form-grid compact" onSubmit={createModule}>
            <input type="number" min="1" placeholder="Order" value={modForm.module_order} onChange={(e) => setModForm((f) => ({ ...f, module_order: e.target.value }))} />
            <input required placeholder="Module Code" value={modForm.module_code} onChange={(e) => setModForm((f) => ({ ...f, module_code: e.target.value.toUpperCase() }))} />
            <input required placeholder="Module Name" value={modForm.module_name} onChange={(e) => setModForm((f) => ({ ...f, module_name: e.target.value }))} />
            <input type="number" min="1" placeholder="Days" value={modForm.duration_days} onChange={(e) => setModForm((f) => ({ ...f, duration_days: e.target.value }))} />
            <input type="number" step="0.5" placeholder="EL" value={modForm.el_hours} onChange={(e) => setModForm((f) => ({ ...f, el_hours: e.target.value }))} />
            <input type="number" step="0.5" placeholder="FC" value={modForm.fc_hours} onChange={(e) => setModForm((f) => ({ ...f, fc_hours: e.target.value }))} />
            <input type="number" step="0.5" placeholder="AS" value={modForm.as_hours} onChange={(e) => setModForm((f) => ({ ...f, as_hours: e.target.value }))} />
            <input type="number" step="0.5" placeholder="PP" value={modForm.pp_hours} onChange={(e) => setModForm((f) => ({ ...f, pp_hours: e.target.value }))} />
            <input type="number" step="0.5" placeholder="PI" value={modForm.pi_hours} onChange={(e) => setModForm((f) => ({ ...f, pi_hours: e.target.value }))} />
            <input type="number" step="0.5" placeholder="AP" value={modForm.ap_hours} onChange={(e) => setModForm((f) => ({ ...f, ap_hours: e.target.value }))} />
            <input type="number" step="0.5" placeholder="SA" value={modForm.sa_hours} onChange={(e) => setModForm((f) => ({ ...f, sa_hours: e.target.value }))} />
            <button type="submit" className="btn btn-primary btn-sm">+ Add Module</button>
          </form>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Ord</th><th>Code</th><th>Name</th><th>Days</th>
                  <th>EL</th><th>FC</th><th>AS</th><th>PP</th><th>PI</th><th>AP</th><th>SA</th>
                  <th>Total</th><th>Topics</th><th style={{ width: 140 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {(activeModQual?.modules || []).map((m) => {
                  const isEditing = modEditId === m.id;
                  const numInput = (key) => (
                    <input
                      className="inline-input"
                      type="number"
                      step="0.5"
                      style={{ width: 52 }}
                      value={modEditDraft[key] ?? m[key]}
                      onChange={(e) => setModEditDraft((d) => ({ ...d, [key]: e.target.value }))}
                    />
                  );
                  return (
                    <tr key={m.id}>
                      <td className="center-cell">{isEditing ? numInput('module_order') : `M${m.module_order}`}</td>
                      <td className="cell-title">{m.module_code}</td>
                      <td style={{ minWidth: 160 }}>
                        {isEditing ? (
                          <input className="inline-input" value={modEditDraft.module_name ?? m.module_name} onChange={(e) => setModEditDraft((d) => ({ ...d, module_name: e.target.value }))} />
                        ) : m.module_name}
                      </td>
                      <td className="center-cell">{isEditing ? numInput('duration_days') : (m.duration_days ?? '—')}</td>
                      <td className="center-cell">{isEditing ? numInput('el_hours') : m.el_hours}</td>
                      <td className="center-cell">{isEditing ? numInput('fc_hours') : m.fc_hours}</td>
                      <td className="center-cell">{isEditing ? numInput('as_hours') : m.as_hours}</td>
                      <td className="center-cell">{isEditing ? numInput('pp_hours') : m.pp_hours}</td>
                      <td className="center-cell">{isEditing ? numInput('pi_hours') : m.pi_hours}</td>
                      <td className="center-cell">{isEditing ? numInput('ap_hours') : m.ap_hours}</td>
                      <td className="center-cell">{isEditing ? numInput('sa_hours') : m.sa_hours}</td>
                      <td className="center-cell"><b>{Number(m.total_hours || 0).toFixed(1)}</b></td>
                      <td className="center-cell">{m.topic_count}</td>
                      <td>
                        <div className="row-actions">
                          {isEditing ? (
                            <>
                              <button type="button" className="btn btn-primary btn-xs" onClick={() => saveModule(m.id)}>Save</button>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setModEditId(null); setModEditDraft({}); }}>Cancel</button>
                            </>
                          ) : (
                            <>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setModEditId(m.id); setModEditDraft({ ...m }); }}>Edit</button>
                              <button type="button" className="btn btn-danger-outline btn-xs" onClick={() => deleteModule(m.id, m.module_code)}>Delete</button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {!(activeModQual?.modules?.length) && <tr><td colSpan="14" className="empty-cell">No modules in this qualification.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* d) TOPICS MANAGEMENT */}
      {tab === 'topics' && (
        <>
          <div className="filter-toolbar" style={{ marginBottom: 12 }}>
            <select value={topicQualCode} onChange={(e) => setTopicQualCode(e.target.value)}>
              {qualifications.map((q) => <option key={q.id} value={q.code}>{q.code}</option>)}
            </select>
            <select value={topicModCode} onChange={(e) => setTopicModCode(e.target.value)}>
              {(activeTopicQual?.modules || []).map((m) => <option key={m.id} value={m.module_code}>{m.module_code} ({m.topic_count})</option>)}
            </select>
            <button type="button" className="btn btn-outline btn-sm" onClick={() => window.open(authDownloadUrl(`${apiBase}/templates/topics`))}>
              Download Template
            </button>
            <label className="btn btn-primary btn-sm file-btn">
              Import Topics CSV
              <input type="file" accept=".csv,.xlsx" onChange={importTopicsCsv} hidden />
            </label>
            <button type="button" className="btn btn-danger-outline btn-sm" disabled={!topicModCode || !topicRows.length} onClick={clearModuleTopics}>
              Clear Module Topics
            </button>
          </div>

          <form className="admin-form-grid compact" onSubmit={createTopic}>
            <input type="number" min="1" placeholder="Day" value={topicForm.session_day} onChange={(e) => setTopicForm((f) => ({ ...f, session_day: e.target.value }))} />
            <input type="number" min="1" placeholder="Ord" value={topicForm.session_order} onChange={(e) => setTopicForm((f) => ({ ...f, session_order: e.target.value }))} />
            <input placeholder="Session Code" value={topicForm.session_code} onChange={(e) => setTopicForm((f) => ({ ...f, session_code: e.target.value }))} />
            <input placeholder="Type (FC)" value={topicForm.session_type} onChange={(e) => setTopicForm((f) => ({ ...f, session_type: e.target.value.toUpperCase() }))} />
            <input
              list="delivery-mode-list"
              placeholder="Mode (e.g. KN-Async, MS-Sync)"
              value={topicForm.delivery_mode}
              onChange={(e) => setTopicForm((f) => ({ ...f, delivery_mode: e.target.value }))}
            />
            <datalist id="delivery-mode-list">
              <option value="SYNC" />
              <option value="ASYNC" />
              <option value="KN-Async" />
              <option value="KN-Sync" />
              <option value="SK-Async" />
              <option value="MS-Sync" />
              <option value="MS-Async" />
              <option value="MS-Sync (M)" />
              <option value="EL-Async" />
              <option value="FC-Sync" />
            </datalist>
            <input type="number" step="0.5" placeholder="Hrs" value={topicForm.duration_hours} onChange={(e) => setTopicForm((f) => ({ ...f, duration_hours: e.target.value }))} />
            <input placeholder="Role" value={topicForm.faculty_role} onChange={(e) => setTopicForm((f) => ({ ...f, faculty_role: e.target.value }))} />
            <input required style={{ gridColumn: 'span 3' }} placeholder="Topic Details" value={topicForm.topic_details} onChange={(e) => setTopicForm((f) => ({ ...f, topic_details: e.target.value }))} />
            <button type="submit" className="btn btn-primary btn-sm" disabled={!topicModCode}>+ Add Topic</button>
          </form>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Day</th><th>Ord</th><th>Code</th><th>Type</th><th>Mode</th><th>Topic Details</th><th>Hrs</th><th>Role</th><th style={{ width: 140 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {topicRows.map((t) => {
                  const isEditing = topicEditId === t.id;
                  return (
                    <tr key={t.id}>
                      <td className="center-cell">{isEditing ? <input className="inline-input" type="number" style={{ width: 48 }} value={topicEditDraft.session_day ?? t.session_day} onChange={(e) => setTopicEditDraft((d) => ({ ...d, session_day: e.target.value }))} /> : t.session_day}</td>
                      <td className="center-cell">{isEditing ? <input className="inline-input" type="number" style={{ width: 48 }} value={topicEditDraft.session_order ?? t.session_order} onChange={(e) => setTopicEditDraft((d) => ({ ...d, session_order: e.target.value }))} /> : t.session_order}</td>
                      <td>{t.session_code || '—'}</td>
                      <td className="center-cell">{t.session_type}</td>
                      <td className="center-cell">
                        {isEditing ? (
                          <input
                            className="inline-input"
                            list="delivery-mode-list"
                            style={{ width: 115 }}
                            value={topicEditDraft.delivery_mode ?? t.delivery_mode}
                            onChange={(e) => setTopicEditDraft((d) => ({ ...d, delivery_mode: e.target.value }))}
                          />
                        ) : (
                          <span className={`badge ${String(t.delivery_mode || '').toUpperCase().includes('SYNC') && !String(t.delivery_mode || '').toUpperCase().includes('ASYNC') ? 'sync' : 'async'}`}>{t.delivery_mode}</span>
                        )}
                      </td>
                      <td style={{ minWidth: 200 }}>{isEditing ? <input className="inline-input" value={topicEditDraft.topic_details ?? t.topic_details} onChange={(e) => setTopicEditDraft((d) => ({ ...d, topic_details: e.target.value }))} /> : t.topic_details}</td>
                      <td className="center-cell">{isEditing ? <input className="inline-input" type="number" step="0.5" style={{ width: 54 }} value={topicEditDraft.duration_hours ?? t.duration_hours} onChange={(e) => setTopicEditDraft((d) => ({ ...d, duration_hours: e.target.value }))} /> : t.duration_hours}</td>
                      <td className="center-cell">{isEditing ? <input className="inline-input" value={topicEditDraft.faculty_role ?? (t.faculty_role || '')} onChange={(e) => setTopicEditDraft((d) => ({ ...d, faculty_role: e.target.value }))} /> : (t.faculty_role || '—')}</td>
                      <td>
                        <div className="row-actions">
                          {isEditing ? (
                            <>
                              <button type="button" className="btn btn-primary btn-xs" onClick={() => saveTopic(t.id)}>Save</button>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setTopicEditId(null); setTopicEditDraft({}); }}>Cancel</button>
                            </>
                          ) : (
                            <>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setTopicEditId(t.id); setTopicEditDraft({ session_day: t.session_day, session_order: t.session_order, delivery_mode: t.delivery_mode, topic_details: t.topic_details, duration_hours: t.duration_hours, faculty_role: t.faculty_role || '' }); }}>Edit</button>
                              <button type="button" className="btn btn-danger-outline btn-xs" onClick={() => deleteTopic(t.id)}>Delete</button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {!topicRows.length && <tr><td colSpan="9" className="empty-cell">No topic rows for this module.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* e) SCHEDULE MANAGEMENT */}
      {tab === 'schedules' && (
        <>
          <div className="filter-toolbar">
            <input className="filter-search" placeholder="Search cohort code, qualification, or SOC date…" value={schedSearch} onChange={(e) => setSchedSearch(e.target.value)} />
            <select value={schedStatus} onChange={(e) => setSchedStatus(e.target.value)}>
              <option value="ALL">All Statuses</option>
              <option value="SCHEDULED">Scheduled</option>
              <option value="ARCHIVED">Archived</option>
              <option value="REVIEW_REQUIRED">Needs Review</option>
              <option value="FAILED">Failed</option>
            </select>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Cohort / Module</th><th>Mode</th><th>Countries</th><th>SOC</th><th>EOC</th><th>Status</th><th style={{ width: 280 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredSchedules.map((r) => {
                  const label = formatCohortCode(r.course_name || r.module_code, r.soc_date);
                  return (
                    <tr key={r.id}>
                      <td className="cell-title">{label}</td>
                      <td>{r.mode || 'Full-Time'}</td>
                      <td>{(r.holiday_countries || []).join(', ') || '—'}</td>
                      <td>{r.soc_date}</td>
                      <td>{r.eoc_date || '—'}</td>
                      <td><span className={`badge ${r.status.toLowerCase()}`}>{r.status}</span></td>
                      <td>
                        <div className="row-actions">
                          <button type="button" className="btn btn-primary btn-xs" onClick={() => onViewSchedule(r.id)}>View</button>
                          <button type="button" className="btn btn-outline btn-xs" onClick={() => rerunSchedule(r.id)}>Re-run</button>
                          {r.status === 'ARCHIVED' ? (
                            <button type="button" className="btn btn-gold btn-xs" onClick={() => setScheduleStatus(r.id, 'SCHEDULED')}>Restore</button>
                          ) : (
                            <button type="button" className="btn btn-outline btn-xs" onClick={() => setScheduleStatus(r.id, 'ARCHIVED')}>Archive</button>
                          )}
                          <button type="button" className="btn btn-danger-outline btn-xs" onClick={() => forceDeleteSchedule(r.id, label)}>Force Delete</button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {!filteredSchedules.length && <tr><td colSpan="7" className="empty-cell">No schedules match this filter.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* f) FACULTY MANAGEMENT */}
      {tab === 'faculty' && (
        <>
          <div className="filter-toolbar" style={{ marginBottom: 12 }}>
            <button type="button" className="btn btn-outline btn-sm" onClick={() => window.open(authDownloadUrl(`${apiBase}/templates/faculty`))}>
              Download CSV Format
            </button>
            <label className="btn btn-primary btn-sm file-btn">
              Import Faculty CSV
              <input type="file" accept=".csv,.xlsx" onChange={importFacultyCsv} hidden />
            </label>
          </div>
          <form className="faculty-add-form" onSubmit={createFaculty}>
            <input required placeholder="Full Name" value={facForm.name} onChange={(e) => setFacForm((f) => ({ ...f, name: e.target.value }))} />
            <select value={facForm.role} onChange={(e) => setFacForm((f) => ({ ...f, role: e.target.value }))}>
              <option value="Lecturer">Lecturer</option>
              <option value="Mentor">Mentor</option>
              <option value="Assessor">Assessor</option>
              <option value="Lecturer & Mentor">Lecturer &amp; Mentor</option>
            </select>
            <input type="email" placeholder="Email (optional)" value={facForm.email} onChange={(e) => setFacForm((f) => ({ ...f, email: e.target.value }))} />
            <button type="submit" className="btn btn-primary btn-sm">+ Add Faculty</button>
          </form>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Name</th><th>Role</th><th>Email</th><th>Status</th><th style={{ width: 140 }}>Actions</th></tr>
              </thead>
              <tbody>
                {facultyList.map((f) => {
                  const isEditing = facEditId === f.id;
                  return (
                    <tr key={f.id}>
                      <td className="cell-title">{isEditing ? <input className="inline-input" value={facEditDraft.name ?? f.name} onChange={(e) => setFacEditDraft((d) => ({ ...d, name: e.target.value }))} /> : f.name}</td>
                      <td>{isEditing ? <select className="inline-input" value={facEditDraft.role ?? f.role} onChange={(e) => setFacEditDraft((d) => ({ ...d, role: e.target.value }))}><option value="Lecturer">Lecturer</option><option value="Mentor">Mentor</option><option value="Assessor">Assessor</option><option value="Lecturer & Mentor">Lecturer &amp; Mentor</option></select> : f.role}</td>
                      <td>{isEditing ? <input className="inline-input" type="email" value={facEditDraft.email ?? f.email} onChange={(e) => setFacEditDraft((d) => ({ ...d, email: e.target.value }))} /> : (f.email || '—')}</td>
                      <td><span className={`badge ${f.active ? 'scheduled' : 'archived'}`}>{f.active ? 'ACTIVE' : 'INACTIVE'}</span></td>
                      <td>
                        <div className="row-actions">
                          {isEditing ? (
                            <>
                              <button type="button" className="btn btn-primary btn-xs" onClick={() => saveFaculty(f.id)}>Save</button>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setFacEditId(null); setFacEditDraft({}); }}>Cancel</button>
                            </>
                          ) : (
                            <>
                              <button type="button" className="btn btn-outline btn-xs" onClick={() => { setFacEditId(f.id); setFacEditDraft({ name: f.name, role: f.role, email: f.email }); }}>Edit</button>
                              <button type="button" className="btn btn-danger-outline btn-xs" onClick={() => deleteFaculty(f.id, f.name)}>Delete</button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {!facultyList.length && <tr><td colSpan="5" className="empty-cell">No faculty members yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
