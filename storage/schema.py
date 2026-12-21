SCHEMA = """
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
"""
