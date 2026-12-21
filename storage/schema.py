SCHEMA = """
CREATE TABLE IF NOT EXISTS scan_state (
    source_file TEXT PRIMARY KEY,
    file_size INTEGER NOT NULL DEFAULT 0,
    mtime REAL NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    adapter_name TEXT NOT NULL DEFAULT '',
    parser_version TEXT NOT NULL DEFAULT '',
    last_scanned_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unparsed',
    error_message TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    source_agent TEXT NOT NULL,
    title TEXT DEFAULT '',
    project_name TEXT DEFAULT '',
    project_path TEXT DEFAULT '',
    source_file TEXT NOT NULL,
    created_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT '',
    model TEXT DEFAULT 'Unknown',
    parser_version TEXT NOT NULL DEFAULT '2.0.0',
    parse_status TEXT NOT NULL DEFAULT 'parsed',
    parse_error TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    metadata TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    message_id TEXT DEFAULT '',
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    timestamp TEXT DEFAULT '',
    model TEXT DEFAULT '',
    UNIQUE(session_id, sequence)
);

CREATE TABLE IF NOT EXISTS usages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    message_id TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cached_input_tokens INTEGER NOT NULL DEFAULT 0,
    cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    accuracy_level TEXT NOT NULL DEFAULT 'estimated',
    UNIQUE(session_id, message_id)
);

CREATE TABLE IF NOT EXISTS tool_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    sequence INTEGER NOT NULL DEFAULT 0,
    timestamp TEXT DEFAULT '',
    tool_name TEXT NOT NULL,
    input_summary TEXT DEFAULT '',
    output_summary TEXT DEFAULT '',
    success INTEGER,
    UNIQUE(session_id, sequence)
);

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_agent TEXT NOT NULL,
    source_file TEXT NOT NULL,
    conversation_id TEXT NOT NULL UNIQUE,
    title TEXT,
    created_at TEXT,
    updated_at TEXT,
    model TEXT,
    message_count INTEGER DEFAULT 0,
    user_message_count INTEGER DEFAULT 0,
    assistant_message_count INTEGER DEFAULT 0,
    input_text TEXT,
    output_text TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    token_is_exact INTEGER DEFAULT 0,
    project_name TEXT,
    tool_calls INTEGER DEFAULT 0,
    code_blocks INTEGER DEFAULT 0,
    attachment_count INTEGER DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    metadata TEXT
);

CREATE TABLE IF NOT EXISTS scan_index (
    source_file TEXT PRIMARY KEY,
    mtime REAL NOT NULL,
    size INTEGER NOT NULL,
    status TEXT,
    error TEXT,
    scanned_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_agent ON sessions(source_agent);
CREATE INDEX IF NOT EXISTS idx_sessions_source_file ON sessions(source_file);
CREATE INDEX IF NOT EXISTS idx_sessions_created_at ON sessions(created_at);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);
CREATE INDEX IF NOT EXISTS idx_usages_session ON usages(session_id);
CREATE INDEX IF NOT EXISTS idx_tool_calls_session ON tool_calls(session_id);
CREATE INDEX IF NOT EXISTS idx_scan_state_status ON scan_state(status);
"""
