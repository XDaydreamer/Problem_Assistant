"""SQLite 数据库层 —— 题库、题目、答题记录"""

import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "quiz.db")


def get_db():
    """获取数据库连接"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """初始化数据库表"""
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS question_sets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            set_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('choice', 'true_false')),
            question_text TEXT NOT NULL,
            option_a TEXT,
            option_b TEXT,
            option_c TEXT,
            option_d TEXT,
            correct_answer TEXT NOT NULL,
            explanation TEXT,
            FOREIGN KEY (set_id) REFERENCES question_sets(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS answer_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL,
            user_answer TEXT,
            is_correct INTEGER NOT NULL CHECK(is_correct IN (0, 1)),
            answered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS quiz_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            set_id INTEGER NOT NULL,
            mode TEXT NOT NULL CHECK(mode IN ('quiz', 'wrong', 'full')),
            question_ids TEXT NOT NULL,
            current_index INTEGER DEFAULT 0,
            completed_count INTEGER DEFAULT 0,
            correct_count INTEGER DEFAULT 0,
            status TEXT DEFAULT 'in_progress' CHECK(status IN ('in_progress', 'completed', 'exited')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    conn.close()


# ─── 题库操作 ────────────────────────────────────────────

def create_set(name: str) -> int:
    """创建题库，返回 id"""
    conn = get_db()
    cur = conn.execute("INSERT INTO question_sets (name) VALUES (?)", (name,))
    conn.commit()
    set_id = cur.lastrowid
    conn.close()
    return set_id


def get_all_sets():
    """获取所有题库，含题目数量"""
    conn = get_db()
    rows = conn.execute("""
        SELECT s.*, COUNT(q.id) AS question_count
        FROM question_sets s
        LEFT JOIN questions q ON q.set_id = s.id
        GROUP BY s.id
        ORDER BY s.created_at DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_set(set_id: int):
    """删除题库及其题目"""
    conn = get_db()
    conn.execute("DELETE FROM question_sets WHERE id = ?", (set_id,))
    conn.commit()
    conn.close()


# ─── 题目操作 ────────────────────────────────────────────

def insert_question(set_id: int, q_type: str, question_text: str,
                    option_a: str, option_b: str, option_c: str, option_d: str,
                    correct_answer: str, explanation: str) -> int:
    """插入单道题目，返回 id"""
    conn = get_db()
    cur = conn.execute("""
        INSERT INTO questions (set_id, type, question_text,
            option_a, option_b, option_c, option_d,
            correct_answer, explanation)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (set_id, q_type, question_text,
          option_a, option_b, option_c, option_d,
          correct_answer, explanation))
    conn.commit()
    qid = cur.lastrowid
    conn.close()
    return qid


def get_random_question(set_id: int = None):
    """随机获取一道题目"""
    conn = get_db()
    if set_id:
        row = conn.execute("""
            SELECT q.*, s.name AS set_name
            FROM questions q
            JOIN question_sets s ON q.set_id = s.id
            WHERE q.set_id = ?
            ORDER BY RANDOM()
            LIMIT 1
        """, (set_id,)).fetchone()
    else:
        row = conn.execute("""
            SELECT q.*, s.name AS set_name
            FROM questions q
            JOIN question_sets s ON q.set_id = s.id
            ORDER BY RANDOM()
            LIMIT 1
        """).fetchone()
    conn.close()
    return dict(row) if row else None


def get_question_by_id(question_id: int):
    """按 id 获取题目"""
    conn = get_db()
    row = conn.execute("""
        SELECT q.*, s.name AS set_name
        FROM questions q
        JOIN question_sets s ON q.set_id = s.id
        WHERE q.id = ?
    """, (question_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_wrong_questions(set_id: int = None):
    """获取错题列表（答错过的题目，去重）"""
    conn = get_db()
    if set_id:
        rows = conn.execute("""
            SELECT DISTINCT q.*, s.name AS set_name
            FROM questions q
            JOIN question_sets s ON q.set_id = s.id
            JOIN answer_records a ON a.question_id = q.id
            WHERE a.is_correct = 0 AND q.set_id = ?
            ORDER BY q.id
        """, (set_id,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT DISTINCT q.*, s.name AS set_name
            FROM questions q
            JOIN question_sets s ON q.set_id = s.id
            JOIN answer_records a ON a.question_id = q.id
            WHERE a.is_correct = 0
            ORDER BY q.id
        """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── 答题记录 ────────────────────────────────────────────

def record_answer(question_id: int, user_answer: str, is_correct: bool):
    """记录一次答题"""
    conn = get_db()
    conn.execute("""
        INSERT INTO answer_records (question_id, user_answer, is_correct)
        VALUES (?, ?, ?)
    """, (question_id, user_answer, 1 if is_correct else 0))
    conn.commit()
    conn.close()


def get_stats(set_id: int = None):
    """获取答题统计"""
    conn = get_db()
    if set_id:
        total = conn.execute("""
            SELECT COUNT(*) AS n FROM answer_records a
            JOIN questions q ON a.question_id = q.id
            WHERE q.set_id = ?
        """, (set_id,)).fetchone()["n"]
        correct = conn.execute("""
            SELECT COUNT(*) AS n FROM answer_records a
            JOIN questions q ON a.question_id = q.id
            WHERE q.set_id = ? AND a.is_correct = 1
        """, (set_id,)).fetchone()["n"]
    else:
        total = conn.execute(
            "SELECT COUNT(*) AS n FROM answer_records").fetchone()["n"]
        correct = conn.execute(
            "SELECT COUNT(*) AS n FROM answer_records WHERE is_correct = 1"
        ).fetchone()["n"]

    total_questions = conn.execute(
        "SELECT COUNT(*) AS n FROM questions").fetchone()["n"]
    wrong_count = conn.execute("""
        SELECT COUNT(DISTINCT a.question_id) AS n
        FROM answer_records a
        WHERE a.is_correct = 0
    """).fetchone()["n"]

    conn.close()
    return {
        "total_answers": total,
        "correct_answers": correct,
        "accuracy": round(correct / total * 100, 1) if total > 0 else 0,
        "total_questions": total_questions,
        "wrong_question_count": wrong_count,
    }


# ─── Session 操作 ───────────────────────────────────────

def create_session(set_id: int, mode: str, question_ids: list[int]) -> int:
    """创建刷题会话，返回 session_id"""
    import json
    conn = get_db()
    cur = conn.execute("""
        INSERT INTO quiz_sessions (set_id, mode, question_ids)
        VALUES (?, ?, ?)
    """, (set_id, mode, json.dumps(question_ids)))
    conn.commit()
    sid = cur.lastrowid
    conn.close()
    return sid


def get_session(session_id: int):
    """获取会话信息"""
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM quiz_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def update_session_progress(session_id: int, current_index: int,
                            completed_count: int, correct_count: int):
    """更新会话进度"""
    conn = get_db()
    conn.execute("""
        UPDATE quiz_sessions
        SET current_index = ?, completed_count = ?, correct_count = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (current_index, completed_count, correct_count, session_id))
    conn.commit()
    conn.close()


def complete_session(session_id: int, status: str = 'completed'):
    """标记会话结束"""
    conn = get_db()
    conn.execute("""
        UPDATE quiz_sessions
        SET status = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (status, session_id))
    conn.commit()
    conn.close()


def get_pending_session(set_id: int, mode: str):
    """查询未完成的会话（全面测试续刷用）"""
    conn = get_db()
    row = conn.execute("""
        SELECT * FROM quiz_sessions
        WHERE set_id = ? AND mode = ? AND status = 'in_progress'
        ORDER BY updated_at DESC
        LIMIT 1
    """, (set_id, mode)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_wrong_question_ids(set_id: int = None) -> list[int]:
    """获取所有答错过的题目 ID 列表（用于错题测试）"""
    conn = get_db()
    if set_id:
        rows = conn.execute("""
            SELECT DISTINCT a.question_id
            FROM answer_records a
            JOIN questions q ON a.question_id = q.id
            WHERE a.is_correct = 0 AND q.set_id = ?
        """, (set_id,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT DISTINCT a.question_id
            FROM answer_records a
            WHERE a.is_correct = 0
        """).fetchall()
    conn.close()
    return [r['question_id'] for r in rows]


def get_all_question_ids(set_id: int) -> list[int]:
    """获取题库所有题目 ID（用于全面测试/小测）"""
    conn = get_db()
    rows = conn.execute(
        "SELECT id FROM questions WHERE set_id = ?", (set_id,)
    ).fetchall()
    conn.close()
    return [r['id'] for r in rows]
