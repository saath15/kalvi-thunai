"""SQLite state for family profiles and sessions (stdlib sqlite3, no ORM).

Migrations are plain SQL scripts in MIGRATIONS, applied in order at startup. The schema version
lives in PRAGMA user_version, so a migration runs exactly once per database file. Never edit a
migration that has shipped: append a new one.

The database file holds only what the family typed in (no seeded students). Its default path is
data/state/app.db, which is git-ignored and kept out of the Docker image; DB_PATH overrides it.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Iterator

MIGRATIONS: list[str] = [
    # 1: family, profiles, sessions, login attempts, parent tokens
    """
    CREATE TABLE family (
        id              INTEGER PRIMARY KEY,
        parent_pin_hash TEXT NOT NULL,
        created_at      TEXT NOT NULL
    );

    CREATE TABLE profiles (
        id              INTEGER PRIMARY KEY,
        family_id       INTEGER NOT NULL REFERENCES family(id) ON DELETE CASCADE,
        display_name    TEXT NOT NULL,
        username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
        credential_type TEXT NOT NULL CHECK (credential_type IN ('pin', 'password')),
        password_hash   TEXT NOT NULL,
        class           INTEGER NOT NULL CHECK (class BETWEEN 6 AND 10),
        school          TEXT NOT NULL,
        board           TEXT NOT NULL CHECK (board IN ('TN_STATE_BOARD')),
        medium          TEXT NOT NULL CHECK (medium IN ('tamil', 'english')),
        talk_language   TEXT NOT NULL CHECK (talk_language IN ('tamil', 'tanglish', 'english')),
        avatar          TEXT NOT NULL,
        voice_speed     REAL NOT NULL DEFAULT 1.0 CHECK (voice_speed BETWEEN 0.5 AND 2.0),
        parent_consent  INTEGER NOT NULL CHECK (parent_consent = 1),
        consent_at      TEXT NOT NULL,
        created_at      TEXT NOT NULL,
        updated_at      TEXT NOT NULL
    );

    -- Only the SHA-256 of a session token is stored; the token itself lives in the cookie.
    CREATE TABLE sessions (
        token_hash  TEXT PRIMARY KEY,
        profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        expires_at  INTEGER NOT NULL,
        created_at  TEXT NOT NULL
    );
    CREATE INDEX sessions_profile ON sessions(profile_id);

    -- Short-lived parent tokens from /api/family/verify-pin (same hashing as sessions).
    CREATE TABLE parent_sessions (
        token_hash  TEXT PRIMARY KEY,
        family_id   INTEGER NOT NULL REFERENCES family(id) ON DELETE CASCADE,
        expires_at  INTEGER NOT NULL,
        created_at  TEXT NOT NULL
    );

    -- Failed secret checks per scope ('user', 'ip', 'parent') and key, for growing lockouts.
    CREATE TABLE login_attempts (
        scope           TEXT NOT NULL,
        key             TEXT NOT NULL,
        failures        INTEGER NOT NULL DEFAULT 0,
        locked_until    REAL NOT NULL DEFAULT 0,
        last_failure_at REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (scope, key)
    );
    """,
    # 2: admin identity (textbooks are owner-managed). Created only by `python -m app.auth
    # create-admin`; no endpoint inserts here. Admin sessions live in their own table so a student
    # token can never match an admin one.
    """
    CREATE TABLE admins (
        id            INTEGER PRIMARY KEY,
        username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );

    CREATE TABLE admin_sessions (
        token_hash  TEXT PRIMARY KEY,
        admin_id    INTEGER NOT NULL REFERENCES admins(id) ON DELETE CASCADE,
        expires_at  INTEGER NOT NULL,
        created_at  TEXT NOT NULL
    );
    """,
    # 3: audit log of parent PIN and admin sign-in attempts, for the parent's Settings screen.
    # Never holds an attempted secret or a raw IP: ip_hash is HMAC-SHA256(install salt, ip)[:8].
    # A run of identical events within a minute is one row with a count.
    """
    CREATE TABLE install_secrets (
        name  TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    INSERT INTO install_secrets (name, value) VALUES ('audit_ip_salt', lower(hex(randomblob(32))));

    CREATE TABLE audit_log (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        ts         REAL NOT NULL,
        last_ts    REAL NOT NULL,
        kind       TEXT NOT NULL CHECK (kind IN ('parent_pin_failed', 'parent_pin_locked',
                       'parent_pin_ok', 'admin_login_failed', 'admin_login_locked',
                       'admin_login_ok')),
        subject    TEXT,
        ip_hash    TEXT NOT NULL,
        profile_id INTEGER REFERENCES profiles(id) ON DELETE SET NULL,
        count      INTEGER NOT NULL DEFAULT 1
    );
    CREATE INDEX audit_log_last_ts ON audit_log(last_ts);
    """,
    # 4: learning progress. Lesson sessions, what each student explained per key idea (the transcript
    # quote that proved it, never audio), a per-idea mastery score, the 3/7/21-day revisit schedule
    # and the early-class gaps found and fixed. Everything cascades with the profile, so deleting a
    # student deletes their progress.
    """
    CREATE TABLE lesson_sessions (
        id          INTEGER PRIMARY KEY,
        profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        topic_id    TEXT NOT NULL,
        kind        TEXT NOT NULL CHECK (kind IN ('lesson', 'revisit', 'doubt', 'revision',
                        'prerequisite', 'exam_answer', 'exercise')),
        started_at  REAL NOT NULL,
        ended_at    REAL,
        seconds     REAL NOT NULL DEFAULT 0
    );
    CREATE INDEX lesson_sessions_profile ON lesson_sessions(profile_id, started_at);

    CREATE TABLE idea_results (
        id             INTEGER PRIMARY KEY,
        session_id     INTEGER REFERENCES lesson_sessions(id) ON DELETE CASCADE,
        profile_id     INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        topic_id       TEXT NOT NULL,
        idea_id        TEXT NOT NULL,
        status         TEXT NOT NULL CHECK (status IN ('covered', 'partly', 'missing')),
        evidence       TEXT,
        probe_attempts INTEGER NOT NULL DEFAULT 0,
        ts             REAL NOT NULL
    );
    CREATE INDEX idea_results_profile ON idea_results(profile_id, ts);

    CREATE TABLE mastery (
        profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        idea_id     TEXT NOT NULL,
        topic_id    TEXT NOT NULL,
        score       REAL NOT NULL CHECK (score BETWEEN 0 AND 1),
        last_status TEXT NOT NULL,
        attempts    INTEGER NOT NULL DEFAULT 0,
        updated_at  REAL NOT NULL,
        PRIMARY KEY (profile_id, idea_id)
    );

    CREATE TABLE revisits (
        id            INTEGER PRIMARY KEY,
        profile_id    INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        topic_id      TEXT NOT NULL,
        interval_days INTEGER NOT NULL,
        due_at        REAL NOT NULL,
        done_at       REAL
    );
    CREATE INDEX revisits_due ON revisits(profile_id, due_at);

    CREATE TABLE gaps (
        id                  INTEGER PRIMARY KEY,
        profile_id          INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        topic_id            TEXT NOT NULL,
        idea_id             TEXT NOT NULL,
        prerequisite_topic  TEXT NOT NULL,
        found_at            REAL NOT NULL,
        fixed_at            REAL
    );
    CREATE INDEX gaps_profile ON gaps(profile_id, found_at);
    """,
    # 5: which explanation-ladder level finally worked (1 book, 2 everyday, 3 child, 4 break down),
    # per idea or doubt, so later explanations can start where this student understands best.
    """
    CREATE TABLE ladder_levels (
        id          INTEGER PRIMARY KEY,
        profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        idea_id     TEXT NOT NULL,
        level       INTEGER NOT NULL CHECK (level BETWEEN 1 AND 4),
        understood  INTEGER NOT NULL CHECK (understood IN (0, 1)),
        ts          REAL NOT NULL
    );
    CREATE INDEX ladder_levels_profile ON ladder_levels(profile_id, ts);
    """,
    # 6: daily counters behind the per-student caps on paid calls (app/security/limits.py).
    # key is "p<profile id>" or "anonymous"; no addresses are stored.
    """
    CREATE TABLE usage_daily (
        day   TEXT NOT NULL,
        scope TEXT NOT NULL,
        key   TEXT NOT NULL,
        used  REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (day, scope, key)
    );
    """,
    # 7: per-student history (lesson, doubt, talk, revision): turn text only (personal details
    # redacted before storage, never audio), a one-line summary and follow-ups per session, and a
    # trigram full-text index (works for Tamil and English). Everything cascades with the profile.
    """
    CREATE TABLE history_sessions (
        id          INTEGER PRIMARY KEY,
        profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        kind        TEXT NOT NULL CHECK (kind IN ('lesson', 'doubt', 'talk', 'revision')),
        topic_id    TEXT,
        title       TEXT,
        started_at  REAL NOT NULL,
        ended_at    REAL,
        summary     TEXT,
        followups   TEXT NOT NULL DEFAULT '[]'
    );
    CREATE INDEX history_sessions_profile ON history_sessions(profile_id, started_at);

    CREATE TABLE history_turns (
        id          INTEGER PRIMARY KEY,
        session_id  INTEGER NOT NULL REFERENCES history_sessions(id) ON DELETE CASCADE,
        profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        role        TEXT NOT NULL CHECK (role IN ('student', 'thunai')),
        text        TEXT NOT NULL,
        ts          REAL NOT NULL
    );
    CREATE INDEX history_turns_session ON history_turns(session_id, ts);

    CREATE VIRTUAL TABLE history_fts USING fts5(
        text, profile_id UNINDEXED, session_id UNINDEXED, turn_id UNINDEXED, tokenize = 'trigram');

    CREATE TRIGGER history_turns_ai AFTER INSERT ON history_turns BEGIN
        INSERT INTO history_fts (text, profile_id, session_id, turn_id)
        VALUES (new.text, new.profile_id, new.session_id, new.id);
    END;
    CREATE TRIGGER history_turns_ad AFTER DELETE ON history_turns BEGIN
        DELETE FROM history_fts WHERE turn_id = old.id;
    END;
    CREATE TRIGGER history_sessions_au AFTER UPDATE OF summary ON history_sessions
        WHEN new.summary IS NOT NULL BEGIN
        DELETE FROM history_fts WHERE session_id = new.id AND turn_id IS NULL;
        INSERT INTO history_fts (text, profile_id, session_id, turn_id)
        VALUES (new.summary, new.profile_id, new.id, NULL);
    END;
    CREATE TRIGGER history_sessions_ad AFTER DELETE ON history_sessions BEGIN
        DELETE FROM history_fts WHERE session_id = old.id;
    END;
    """,
    # 8: per-turn details as JSON (redacted): the answer card shown and the book node used
    # ({"card": {...}, "book": [{"topic_id", "unit_no", "page"}]}).
    """
    ALTER TABLE history_turns ADD COLUMN meta TEXT;
    """,
    # 9: the To-dos, Study Coach and Notes pages, the student's display settings and the
    # parent's controls. Text is stored redacted (strip_pii); everything cascades with the profile.
    """
    CREATE TABLE todos (
        id          INTEGER PRIMARY KEY,
        profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        kind        TEXT NOT NULL CHECK (kind IN ('homework', 'revision', 'exam', 'own')),
        title       TEXT NOT NULL,
        topic_id    TEXT,
        due         TEXT,
        time        TEXT,
        done        INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
        done_at     REAL,
        source      TEXT NOT NULL DEFAULT 'student' CHECK (source IN ('student', 'parent')),
        created_at  REAL NOT NULL
    );
    CREATE INDEX todos_profile ON todos(profile_id, due);

    CREATE TABLE notes (
        id                  INTEGER PRIMARY KEY,
        profile_id          INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        title               TEXT NOT NULL,
        card                TEXT,
        text                TEXT,
        topic_id            TEXT,
        page                INTEGER,
        source              TEXT NOT NULL CHECK (source IN ('doubt', 'lesson', 'own')),
        history_session_id  INTEGER,
        created_at          REAL NOT NULL
    );
    CREATE INDEX notes_profile ON notes(profile_id, created_at);

    ALTER TABLE profiles ADD COLUMN talk_style TEXT NOT NULL DEFAULT 'friend'
        CHECK (talk_style IN ('friend', 'teacher'));
    ALTER TABLE profiles ADD COLUMN start_language TEXT NOT NULL DEFAULT 'auto'
        CHECK (start_language IN ('auto', 'tamil', 'english'));
    ALTER TABLE profiles ADD COLUMN captions INTEGER NOT NULL DEFAULT 1 CHECK (captions IN (0, 1));
    ALTER TABLE profiles ADD COLUMN text_size TEXT NOT NULL DEFAULT 'normal'
        CHECK (text_size IN ('normal', 'large', 'larger'));

    ALTER TABLE family ADD COLUMN daily_minutes INTEGER CHECK (daily_minutes BETWEEN 15 AND 240);
    ALTER TABLE family ADD COLUMN weekly_report INTEGER NOT NULL DEFAULT 1 CHECK (weekly_report IN (0, 1));
    """,
    # 10: which browser belongs to which family (kt_family cookie, stored as SHA-256 only), and
    # demo families (KT_DEMO_FAMILIES=1): created empty on a first visit, deleted after 7 unused
    # days. An empty parent_pin_hash means the family's first sign-up has not set the PIN yet.
    """
    CREATE TABLE family_cookies (
        token_hash  TEXT PRIMARY KEY,
        family_id   INTEGER NOT NULL REFERENCES family(id) ON DELETE CASCADE,
        created_at  REAL NOT NULL,
        last_seen   REAL NOT NULL
    );
    CREATE INDEX family_cookies_family ON family_cookies(family_id);
    ALTER TABLE family ADD COLUMN demo INTEGER NOT NULL DEFAULT 0 CHECK (demo IN (0, 1));
    ALTER TABLE family ADD COLUMN last_seen REAL;
    """,
    # 11: evaluation prototype (KT_EVALUATION=1). An adult confirmation is only a hashed cookie
    # token and the time it was given (no birth date, nothing else). Sample students of the
    # "Try the demo family" button are flagged so every screen can label them as sample data.
    """
    CREATE TABLE adult_confirmations (
        token_hash    TEXT PRIMARY KEY,
        confirmed_at  REAL NOT NULL
    );
    ALTER TABLE profiles ADD COLUMN sample INTEGER NOT NULL DEFAULT 0 CHECK (sample IN (0, 1));
    """,
    # 12: what the student calls the study friend (empty means Thunai).
    """
    ALTER TABLE profiles ADD COLUMN assistant_nickname TEXT NOT NULL DEFAULT '';
    """,
    # 13: sessions. history shown as chats (docs/api-sessions.md). Session title, subject, unit chips,
    # pin and last activity; whether a turn was typed or spoken; Thunai's reply audio (never the
    # child's voice), kept 30 days and deleted with its turn; and what the next talk connection
    # should do (continue a session, or start a new one).
    """
    ALTER TABLE history_sessions ADD COLUMN subject TEXT NOT NULL DEFAULT 'science';
    ALTER TABLE history_sessions ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1));
    ALTER TABLE history_sessions ADD COLUMN units TEXT NOT NULL DEFAULT '[]';
    ALTER TABLE history_sessions ADD COLUMN last_activity REAL;
    ALTER TABLE history_sessions ADD COLUMN title_by_student INTEGER NOT NULL DEFAULT 0
        CHECK (title_by_student IN (0, 1));
    UPDATE history_sessions SET last_activity = COALESCE(ended_at, started_at);
    CREATE INDEX history_sessions_activity ON history_sessions(profile_id, last_activity);
    ALTER TABLE history_turns ADD COLUMN via TEXT CHECK (via IN ('voice', 'typed'));

    CREATE TABLE history_audio (
        turn_id      INTEGER PRIMARY KEY REFERENCES history_turns(id) ON DELETE CASCADE,
        profile_id   INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
        mime         TEXT NOT NULL CHECK (mime IN ('audio/ogg', 'audio/wav')),
        data         BLOB NOT NULL,
        duration_ms  INTEGER NOT NULL,
        created_at   REAL NOT NULL
    );
    CREATE INDEX history_audio_created ON history_audio(created_at);

    CREATE TABLE history_next (
        profile_id    INTEGER PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
        mode          TEXT NOT NULL CHECK (mode IN ('new', 'resume')),
        session_id    INTEGER REFERENCES history_sessions(id) ON DELETE CASCADE,
        requested_at  REAL NOT NULL
    );
    """,
    # 14: four more talk languages (the three-value column keeps its CHECK; the extra lives here,
    # and a profile's talk_language is the extra when it is set).
    """
    ALTER TABLE profiles ADD COLUMN talk_extra TEXT NOT NULL DEFAULT ''
        CHECK (talk_extra IN ('', 'hindi', 'telugu', 'malayalam', 'kannada'));
    """,
    # 15: light, dark or the device's own choice, per student.
    """
    ALTER TABLE profiles ADD COLUMN theme TEXT NOT NULL DEFAULT 'system'
        CHECK (theme IN ('light', 'dark', 'system'));
    """,
    # 16: the speaking voice each student chose.
    """
    ALTER TABLE profiles ADD COLUMN voice_name TEXT NOT NULL DEFAULT 'Charon'
        CHECK (voice_name IN ('Charon', 'Aoede'));
    """,
    # 17: the subject a to-do belongs to (empty when it has none).
    """
    ALTER TABLE todos ADD COLUMN subject TEXT NOT NULL DEFAULT ''
        CHECK (subject IN ('', 'science', 'maths', 'social', 'english', 'tamil'));
    """,
]

SCHEMA_VERSION = len(MIGRATIONS)

_migrated: set[str] = set()
_lock = threading.Lock()


def connect(path: Path) -> sqlite3.Connection:
    """Open a connection with foreign keys on and rows addressable by column name."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def migrate(path: Path) -> int:
    """Apply every pending migration to the database at `path`. Returns the schema version."""
    path = Path(path)
    with _lock:
        conn = connect(path)
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(MIGRATIONS, start=1):
                if number <= version:
                    continue
                # executescript commits first; wrap each migration in its own transaction.
                conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")
                version = number
        finally:
            conn.close()
        _migrated.add(str(path.resolve()))
        return version


def ensure_migrated(path: Path) -> None:
    if str(Path(path).resolve()) not in _migrated:
        migrate(path)


def session(path: Path) -> Iterator[sqlite3.Connection]:
    """One connection per request: commit on success, roll back on any error."""
    ensure_migrated(path)
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
