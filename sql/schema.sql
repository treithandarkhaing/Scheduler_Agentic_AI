CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Qualifications / Programs catalog (e.g. PDDS-FT, PFSWD, PDAA-PT, 2-day workshops)
CREATE TABLE IF NOT EXISTS qualifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(60) NOT NULL UNIQUE,
    name VARCHAR(250) NOT NULL,
    mode VARCHAR(30) NOT NULL DEFAULT 'Full-Time',
    default_duration_months INTEGER,
    default_duration_days INTEGER,
    description TEXT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- Qualification Modules & Learning Design hours breakdown
CREATE TABLE IF NOT EXISTS qualification_modules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    qualification_id UUID NOT NULL REFERENCES qualifications(id) ON DELETE CASCADE,
    module_order INTEGER NOT NULL,
    module_code VARCHAR(80) NOT NULL,
    module_name VARCHAR(250) NOT NULL,
    duration_days INTEGER,
    el_hours NUMERIC(6,2) NOT NULL DEFAULT 0,
    fc_hours NUMERIC(6,2) NOT NULL DEFAULT 0,
    as_hours NUMERIC(6,2) NOT NULL DEFAULT 0,
    pp_hours NUMERIC(6,2) NOT NULL DEFAULT 0,
    pi_hours NUMERIC(6,2) NOT NULL DEFAULT 0,
    ap_hours NUMERIC(6,2) NOT NULL DEFAULT 0,
    sa_hours NUMERIC(6,2) NOT NULL DEFAULT 0,
    total_hours NUMERIC(7,2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (qualification_id, module_code)
);
CREATE INDEX IF NOT EXISTS ix_qual_modules_qual ON qualification_modules(qualification_id);
CREATE INDEX IF NOT EXISTS ix_qual_modules_module_code ON qualification_modules(module_code);

-- Topics Master (session templates per module)
CREATE TABLE IF NOT EXISTS topic_templates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    module_code VARCHAR(80) NOT NULL,
    session_order INTEGER NOT NULL,
    session_day INTEGER NOT NULL,
    session_code VARCHAR(80),
    session_type VARCHAR(10) NOT NULL,          -- EL, FC, AS, PP, PI, AP, SA
    delivery_mode VARCHAR(40) NOT NULL,         -- e.g. KN-Async, KN-Sync, MS-Sync (M), SYNC, ASYNC
    topic_details TEXT NOT NULL,
    duration_hours NUMERIC(5,2) NOT NULL,
    faculty_role VARCHAR(80),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_topic_templates_module ON topic_templates(module_code);

-- Scheduling Requests (supports 2-day, 5-month, and 1-year schedules)
CREATE TABLE IF NOT EXISTS scheduling_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_type VARCHAR(20) NOT NULL CHECK (request_type IN ('COURSE','MODULE','QUALIFICATION')),
    qualification_id UUID REFERENCES qualifications(id) ON DELETE SET NULL,
    course_name VARCHAR(150),
    module_code VARCHAR(100),
    mode VARCHAR(30) DEFAULT 'Full-Time',
    soc_date DATE NOT NULL,
    eoc_date DATE,
    duration_months INTEGER CHECK (duration_months IS NULL OR duration_months >= 1),
    duration_days INTEGER CHECK (duration_days IS NULL OR duration_days >= 1),
    schedule_type VARCHAR(20) DEFAULT 'CUSTOM',
    sync_session_days JSONB NOT NULL DEFAULT '[]'::jsonb,
    async_session_days JSONB NOT NULL DEFAULT '[]'::jsonb,
    holiday_countries JSONB NOT NULL DEFAULT '[]'::jsonb,
    weekday_timing VARCHAR(100),
    weekend_timing VARCHAR(100),
    instructor_observation INTEGER,
    mentor_observation INTEGER,
    assessor_observation INTEGER,
    observer_1 VARCHAR(120),
    observer_email_1 VARCHAR(180),
    observer_2 VARCHAR(120),
    observer_email_2 VARCHAR(180),
    status VARCHAR(30) NOT NULL DEFAULT 'RECEIVED',
    source_system VARCHAR(100),
    external_reference_id VARCHAR(150),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_scheduling_requests_qualification_id ON scheduling_requests(qualification_id);
CREATE INDEX IF NOT EXISTS ix_scheduling_requests_status ON scheduling_requests(status);

CREATE TABLE IF NOT EXISTS holidays (
    id BIGSERIAL PRIMARY KEY,
    holiday_date DATE NOT NULL,
    holiday_name VARCHAR(200),
    country_code VARCHAR(10) NOT NULL DEFAULT 'SG',
    CONSTRAINT uq_holiday_date_country UNIQUE (holiday_date, country_code)
);
CREATE INDEX IF NOT EXISTS ix_holidays_country_code ON holidays(country_code);

CREATE TABLE IF NOT EXISTS scheduled_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES scheduling_requests(id) ON DELETE CASCADE,
    module_code VARCHAR(80),
    module_name VARCHAR(250),
    session_code VARCHAR(80),
    session_type VARCHAR(10),
    session_details TEXT,
    duration_hours NUMERIC(5,2),
    faculty_name VARCHAR(120),
    session_date DATE NOT NULL,
    day_name VARCHAR(12) NOT NULL,
    session_mode VARCHAR(40) NOT NULL,
    start_time VARCHAR(5) NOT NULL,
    end_time VARCHAR(5) NOT NULL,
    session_number INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_scheduled_sessions_request ON scheduled_sessions(request_id);
CREATE INDEX IF NOT EXISTS ix_scheduled_sessions_date ON scheduled_sessions(session_date);

-- Generated output files (Excel, PDF, SMS Import)
CREATE TABLE IF NOT EXISTS schedule_outputs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES scheduling_requests(id) ON DELETE CASCADE,
    output_format VARCHAR(20) NOT NULL CHECK (output_format IN ('EXCEL','PDF','SMS_IMPORT')),
    file_path TEXT NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_schedule_outputs_request ON schedule_outputs(request_id);

CREATE TABLE IF NOT EXISTS agent_execution_logs (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID,
    agent_name VARCHAR(80) NOT NULL,
    action VARCHAR(120) NOT NULL,
    outcome VARCHAR(30) NOT NULL,
    details TEXT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_agent_execution_logs_request_id ON agent_execution_logs(request_id);

-- Faculty Directory for bulk assignment & clash detection
CREATE TABLE IF NOT EXISTS faculty_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(150) NOT NULL UNIQUE,
    role VARCHAR(60) NOT NULL DEFAULT 'Lecturer',
    email VARCHAR(160),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Users & Role-Based Access Control (ADMIN, PM, LA)
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username VARCHAR(80) NOT NULL UNIQUE,
    display_name VARCHAR(150) NOT NULL,
    email VARCHAR(160),
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('ADMIN','PM','LA')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
