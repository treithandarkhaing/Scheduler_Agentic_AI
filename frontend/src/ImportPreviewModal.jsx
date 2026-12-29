/**
 * Modal preview shown before committing any CSV/Excel import (Modules, Topics, Holidays, Faculty).
 * Displays parsed rows, highlights in-file duplicates and DB conflicts, and lets the user
 * pick Replace / Upsert / Skip Duplicates or swap in another file.
 */
import React, { useState } from 'react';

const TYPE_LABELS = {
  modules: 'Qualification Modules',
  topics: 'Topics Master',
  holidays: 'Public Holidays',
  faculty: 'Faculty Directory',
};

const MODE_LABELS = {
  replace: 'Replace Existing (Overwrite with this file)',
  upsert: 'Update Existing & Add New (Upsert)',
  skip_duplicates: 'Skip Duplicates (Add New Rows Only)',
};

export default function ImportPreviewModal({
  preview,
  file,
  importMode,
  onChangeMode,
  onPickAnotherFile,
  onCancel,
  onConfirm,
  busy,
}) {
  const [showDups, setShowDups] = useState(false);
  if (!preview) return null;

  const dupList = preview.in_file_duplicates || [];
  const columns = preview.columns || [];
  const rows = preview.rows || [];
  const title = TYPE_LABELS[preview.import_type] || preview.import_type;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={`Preview ${title} Import`}>
      <div className="modal-card wide">
        <div className="modal-head">
          <div>
            <h3>Preview {title} Import</h3>
            <p className="modal-sub">
              File: <b>{preview.filename || file?.name}</b> — Review rows &amp; duplicates below before saving to database.
            </p>
          </div>
          <button type="button" className="btn btn-outline btn-xs" onClick={onCancel} disabled={busy}>
            ✕
          </button>
        </div>

        <div className="modal-body">
          <div className="preview-summary-bar">
            <span className="db-pill" style={{ marginLeft: 0 }}>
              Total: <b>{preview.total_rows}</b>
            </span>
            <span className="badge scheduled">
              New: {preview.new_count}
            </span>
            <span className={`badge ${preview.existing_db_count > 0 ? 'review_required' : 'scheduled'}`}>
              Already in DB: {preview.existing_db_count}
            </span>
            <span className={`badge ${dupList.length > 0 ? 'failed' : 'scheduled'}`}>
              In-File Duplicates: {dupList.length}
            </span>
            {preview.modules_affected?.length > 0 && (
              <span className="db-pill" style={{ marginLeft: 0 }}>
                Modules: {preview.modules_affected.join(', ')}
              </span>
            )}
          </div>

          {dupList.length > 0 && (
            <div className="dup-warning-box">
              <div className="dup-warning-head">
                <strong>⚠ {dupList.length} duplicate row(s) detected inside this file (deduplicated automatically if you confirm)</strong>
                <button
                  type="button"
                  className="btn btn-outline btn-xs"
                  onClick={() => setShowDups((v) => !v)}
                >
                  {showDups ? 'Hide Details' : 'Show Details'}
                </button>
              </div>
              {showDups && (
                <ul>
                  {dupList.slice(0, 20).map((d, i) => (
                    <li key={i}>
                      Row {d.row_index}: <b>{d.key}</b> — {d.reason}
                    </li>
                  ))}
                  {dupList.length > 20 && <li>…and {dupList.length - 20} more duplicate row(s).</li>}
                </ul>
              )}
            </div>
          )}

          {preview.existing_db_count > 0 && (
            <div className="readiness-box warn" style={{ marginBottom: 10 }}>
              <b>{preview.existing_db_count}</b> row(s) already exist in the database. Choose how to proceed below:
            </div>
          )}

          <div className="preview-mode-row">
            <strong>Save Strategy:</strong>
            <div className="preview-mode-options">
              {Object.entries(MODE_LABELS).map(([key, label]) => (
                <label key={key} className={`preview-mode-pill ${importMode === key ? 'active' : ''}`}>
                  <input
                    type="radio"
                    name="import_mode"
                    value={key}
                    checked={importMode === key}
                    onChange={() => onChangeMode(key)}
                    disabled={busy}
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="table-wrap preview-table-scroll">
            <table>
              <thead>
                <tr>
                  <th style={{ width: 92 }}>Status</th>
                  {columns.map((c) => (
                    <th key={c}>{c.replace(/_/g, ' ')}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r, idx) => {
                  const status = r._status || 'NEW';
                  const isDup = Boolean(r._duplicate);
                  return (
                    <tr key={idx} className={isDup ? 'dup-row' : ''}>
                      <td className="center-cell">
                        {isDup ? (
                          <span className="badge failed">DUP</span>
                        ) : status === 'EXISTS_IN_DB' ? (
                          <span className="badge review_required">IN DB</span>
                        ) : (
                          <span className="badge scheduled">NEW</span>
                        )}
                      </td>
                      {columns.map((c) => (
                        <td key={c} style={c === 'topic_details' ? { minWidth: 220, whiteSpace: 'normal' } : undefined}>
                          {r[c] === null || r[c] === undefined || r[c] === '' ? '—' : String(r[c])}
                        </td>
                      ))}
                    </tr>
                  );
                })}
                {!rows.length && (
                  <tr>
                    <td colSpan={columns.length + 1} className="empty-cell">
                      No valid rows parsed from this file.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="modal-footer">
          <div className="export-group">
            <label className={`btn btn-outline btn-sm file-btn ${busy ? 'disabled' : ''}`}>
              Replace File (Choose Another CSV)
              <input
                type="file"
                accept=".csv,.xlsx"
                disabled={busy}
                hidden
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  e.target.value = '';
                  if (f) onPickAnotherFile(f);
                }}
              />
            </label>
          </div>
          <div className="export-group">
            <button type="button" className="btn btn-outline btn-sm" onClick={onCancel} disabled={busy}>
              Cancel (Do Not Save)
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy || rows.length === 0}
              onClick={onConfirm}
            >
              {busy ? 'Saving…' : 'Confirm & Save to Database'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
