"""SQLite persistence (stdlib sqlite3): projects, analysis runs, synthesized test cases, rule logs."""
import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.environ.get('WB_DB', os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'workbench.db'))
SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, lang TEXT NOT NULL,
  source TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, created TEXT NOT NULL,
  debt_before REAL, debt_after REAL, passed INTEGER, total INTEGER, coverage REAL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS testcases(id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE, stdin TEXT, stdout TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS rule_log(id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE, rule TEXT, func TEXT, line INTEGER, detail TEXT);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript(SCHEMA)
    return c


def list_projects():
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT p.id,p.name,p.lang,p.updated,(SELECT debt_after FROM runs r WHERE r.project_id=p.id "
            "ORDER BY r.id DESC LIMIT 1) AS debt_after FROM projects p ORDER BY p.updated DESC")]


def save_project(name, lang, source, pid=None):
    with conn() as c:
        if pid:
            c.execute("UPDATE projects SET name=?,lang=?,source=?,updated=? WHERE id=?", (name, lang, source, now(), pid))
            return pid
        return c.execute("INSERT INTO projects(name,lang,source,created,updated) VALUES(?,?,?,?,?)",
                         (name, lang, source, now(), now())).lastrowid


def get_project(pid):
    with conn() as c:
        p = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not p:
            return None
        r = c.execute("SELECT result FROM runs WHERE project_id=? ORDER BY id DESC LIMIT 1", (pid,)).fetchone()
        return {**dict(p), 'result': json.loads(r['result']) if r else None}


def delete_project(pid):
    with conn() as c:
        c.execute("DELETE FROM projects WHERE id=?", (pid,))


def save_run(pid, res):
    v = res['verify']
    with conn() as c:
        rid = c.execute("INSERT INTO runs(project_id,created,debt_before,debt_after,passed,total,coverage,result) "
                        "VALUES(?,?,?,?,?,?,?,?)",
                        (pid, now(), res['before']['metrics']['debt_score'], res['after']['metrics']['debt_score'],
                         v['passed']['python'], v['total'], res['coverage']['coverage_pct'], json.dumps(res))).lastrowid
        c.executemany("INSERT INTO testcases(run_id,stdin,stdout,reason) VALUES(?,?,?,?)",
                      [(rid, t['stdin'], t['stdout'], t['reason']) for t in res['vectors']])
        c.executemany("INSERT INTO rule_log(run_id,rule,func,line,detail) VALUES(?,?,?,?,?)",
                      [(rid, l['rule'], l['func'], l['line'], l['detail']) for l in res['log']])
        c.execute("UPDATE projects SET updated=? WHERE id=?", (now(), pid))
    return rid


def history(pid):
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT id,created,debt_before,debt_after,passed,total,coverage FROM runs WHERE project_id=? ORDER BY id DESC LIMIT 30", (pid,))]
