"""
Database layer for Puriyum Kural (SQLite, local only, stored in ./data).
Profiles, contacts, recordings (the learned examples) and recognition history.
"""
import math
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path("data/puriyum_kural.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, language TEXT NOT NULL,
        emergency_contact TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS contacts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id INTEGER NOT NULL, contact_type TEXT NOT NULL,
        contact_name TEXT NOT NULL, contact_phone TEXT, created_at TEXT NOT NULL,
        FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS recordings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id INTEGER NOT NULL, phrase_label TEXT NOT NULL,
        file_path TEXT NOT NULL, duration_ms INTEGER, created_at TEXT NOT NULL, weight REAL DEFAULT 1.0,
        FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS recognition_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id INTEGER NOT NULL, predicted_label TEXT NOT NULL,
        confidence REAL NOT NULL, confirmed BOOLEAN, corrected_label TEXT, baseline_result TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE)""")
    conn.commit()
    conn.close()


# ---------- profiles ----------
def create_profile(name: str, language: str, emergency_contact: Optional[str] = None) -> int:
    conn = get_connection()
    now = datetime.utcnow().isoformat()
    cur = conn.execute(
        "INSERT INTO profiles (name, language, emergency_contact, created_at, updated_at) VALUES (?,?,?,?,?)",
        (name, language, emergency_contact, now, now))
    conn.commit()
    pid = cur.lastrowid
    conn.close()
    return pid


def get_profile(profile_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def find_profile(name: str, language: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM profiles WHERE name = ? AND language = ? ORDER BY id LIMIT 1",
                       (name, language)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_profiles() -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM profiles ORDER BY updated_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_profile(profile_id: int, emergency_contact: Optional[str] = None) -> bool:
    conn = get_connection()
    cur = conn.execute("UPDATE profiles SET emergency_contact = ?, updated_at = ? WHERE id = ?",
                       (emergency_contact, datetime.utcnow().isoformat(), profile_id))
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok


def delete_profile(profile_id: int) -> bool:
    conn = get_connection()
    cur = conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok


# ---------- recordings (learned examples) ----------
def save_recording(profile_id: int, phrase_label: str, file_path: str, duration_ms: int) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO recordings (profile_id, phrase_label, file_path, duration_ms, created_at) VALUES (?,?,?,?,?)",
        (profile_id, phrase_label, file_path, duration_ms, datetime.utcnow().isoformat()))
    conn.commit()
    rid = cur.lastrowid
    conn.close()
    return rid


def get_recordings_for_profile(profile_id: int, phrase_label: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Recordings newest first. 'weight' is a gentle recency weight computed PER SENTENCE
    (the newest example of a sentence has weight 1.0, older ones decay slowly down to 0.5),
    so older sentences are never penalised just because other sentences were taught later.
    """
    conn = get_connection()
    if phrase_label:
        rows = conn.execute("SELECT * FROM recordings WHERE profile_id = ? AND phrase_label = ? "
                            "ORDER BY created_at DESC, id DESC", (profile_id, phrase_label)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM recordings WHERE profile_id = ? ORDER BY created_at DESC, id DESC",
                            (profile_id,)).fetchall()
    conn.close()
    rank: Dict[str, int] = {}
    out = []
    for row in rows:
        rec = dict(row)
        r = rank.get(rec["phrase_label"], 0)
        rank[rec["phrase_label"]] = r + 1
        rec["weight"] = max(0.5, math.pow(0.92, r))
        out.append(rec)
    return out


def count_recordings_per_phrase(profile_id: int) -> Dict[str, int]:
    conn = get_connection()
    rows = conn.execute("SELECT phrase_label, COUNT(*) AS count FROM recordings WHERE profile_id = ? "
                        "GROUP BY phrase_label", (profile_id,)).fetchall()
    conn.close()
    return {r["phrase_label"]: r["count"] for r in rows}


# ---------- recognition history ----------
def save_recognition(profile_id: int, predicted_label: str, confidence: float,
                     confirmed: Optional[bool] = None, corrected_label: Optional[str] = None,
                     baseline_result: Optional[str] = None) -> int:
    conn = get_connection()
    cur = conn.execute(
        """INSERT INTO recognition_history
           (profile_id, predicted_label, confidence, confirmed, corrected_label, baseline_result, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (profile_id, predicted_label, confidence, confirmed, corrected_label, baseline_result,
         datetime.utcnow().isoformat()))
    conn.commit()
    hid = cur.lastrowid
    conn.close()
    return hid


def get_recognition(history_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM recognition_history WHERE id = ?", (history_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_recognition_feedback(history_id: int, confirmed: bool, corrected_label: Optional[str] = None) -> bool:
    conn = get_connection()
    cur = conn.execute("UPDATE recognition_history SET confirmed = ?, corrected_label = ? WHERE id = ?",
                       (confirmed, corrected_label, history_id))
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok


def get_recognition_stats(profile_id: int) -> Dict[str, Any]:
    conn = get_connection()
    row = conn.execute("""SELECT COUNT(*) AS total,
                          SUM(CASE WHEN confirmed = 1 THEN 1 ELSE 0 END) AS successes
                          FROM recognition_history WHERE profile_id = ? AND confirmed IS NOT NULL""",
                       (profile_id,)).fetchone()
    total = row["total"] or 0
    successes = row["successes"] or 0
    row2 = conn.execute("SELECT AVG(confidence) AS avg_conf FROM recognition_history "
                        "WHERE profile_id = ? AND confirmed = 1", (profile_id,)).fetchone()
    conn.close()
    return {
        "success_rate": round(successes / total * 100, 1) if total else 0,
        "clarity_score": round((row2["avg_conf"] or 0) * 100, 1),
        "total_attempts": total,
    }


# ---------- contacts ----------
def save_contact(profile_id: int, contact_type: str, contact_name: str, contact_phone: Optional[str] = None) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO contacts (profile_id, contact_type, contact_name, contact_phone, created_at) VALUES (?,?,?,?,?)",
        (profile_id, contact_type, contact_name, contact_phone, datetime.utcnow().isoformat()))
    conn.commit()
    cid = cur.lastrowid
    conn.close()
    return cid


def get_contacts(profile_id: int) -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM contacts WHERE profile_id = ? ORDER BY contact_type, contact_name",
                        (profile_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_contact(contact_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_contact(contact_id: int, contact_name: Optional[str] = None, contact_phone: Optional[str] = None) -> bool:
    conn = get_connection()
    if contact_name and contact_phone:
        cur = conn.execute("UPDATE contacts SET contact_name = ?, contact_phone = ? WHERE id = ?",
                           (contact_name, contact_phone, contact_id))
    elif contact_name:
        cur = conn.execute("UPDATE contacts SET contact_name = ? WHERE id = ?", (contact_name, contact_id))
    elif contact_phone:
        cur = conn.execute("UPDATE contacts SET contact_phone = ? WHERE id = ?", (contact_phone, contact_id))
    else:
        conn.close()
        return False
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok


def delete_contact(contact_id: int) -> bool:
    conn = get_connection()
    cur = conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok
