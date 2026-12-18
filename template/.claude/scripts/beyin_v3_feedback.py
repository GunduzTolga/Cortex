# -*- coding: utf-8 -*-
"""Local wrong/stale marks on notes, bound to the exact version that was judged.

`beyin.py feedback NOTE wrong|stale|ok` records the verdict in the runtime state, never in the
vault. A mark holds only for the note's current bytes: once the note is edited its digest changes
and the mark no longer applies, so a fixed note is not flagged forever. `ok` clears the mark.
Search results then carry `local_feedback: "wrong"` or `"stale"`, so an agent reading them knows
to check the note before relying on it. Nothing here changes ranking or admission.

Adapted from AvenoxBeyin 3.26.0 (beyin_v3_usage.py version feedback), MIT License,
Copyright (c) 2026 Avenox. Cortex keeps only the verdicts: no usage counters, no session binding.
"""
from contextlib import closing
import hashlib
import json
import re
import sqlite3
import time

from beyin_v3 import effective_visibility, sensitive_source

DATABASE = "note-feedback.sqlite3"
MAX_ENTRIES = 2000
VERDICTS = ("ok", "wrong", "stale")
FLAGS = ("wrong", "stale")
FIELD = "local_feedback"


def _trackable(record):
    """Only what the default internal audience already sees, never a secret-looking source."""
    return (isinstance(record, dict) and isinstance(record.get("id"), str) and record["id"].strip()
            and isinstance(record.get("source"), str) and record["source"].strip()
            and effective_visibility(record) in ("public", "internal")
            and not sensitive_source(record["source"].replace("\\", "/")))


def version_key(record):
    """The note's identity and its exact bytes; None when the index has no digest for it."""
    digest = record.get("source_sha256")
    if not (isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)):
        return None
    identity = [record["id"], record["source"].replace("\\", "/"), digest]
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()


def _connect(state, mode="rwc"):
    path = state / DATABASE
    if path.is_symlink():
        raise ValueError("feedback database must not be a symlink")
    uri = path.absolute().as_uri() + "?mode=" + mode
    return closing(sqlite3.connect(uri, uri=True, timeout=1))


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS version_feedback (
        version TEXT PRIMARY KEY, id TEXT NOT NULL, source TEXT NOT NULL,
        verdict TEXT NOT NULL, at REAL NOT NULL)""")


def find_target(records, target):
    """The one record whose id or vault-relative path is target."""
    target = target.strip() if isinstance(target, str) else ""
    if not target:
        raise ValueError("Geri bildirim için bir not kimliği veya yolu belirtin.")
    normalized = target.replace("\\", "/")
    matches = [r for r in records if isinstance(r, dict) and (
        r.get("id") == target or str(r.get("source", "")).replace("\\", "/") == normalized)]
    if len(matches) != 1:
        raise ValueError("Geri bildirim hedefi tek bir notla eşleşmeli; not kimliğini veya kasadaki yolunu verin.")
    return matches[0]


def record_feedback(state, records, target, verdict):
    if verdict not in VERDICTS:
        raise ValueError("Geri bildirim değeri ok, wrong veya stale olmalı.")
    record = find_target(records, target)
    if not _trackable(record):
        raise ValueError("Bu not özel ya da gizli görünüyor; geri bildirim kaydedilmez.")
    key = version_key(record)
    if key is None:
        raise ValueError("Notun sürümü okunamadı; önce sync çalıştırın.")
    state.mkdir(parents=True, exist_ok=True)
    with _connect(state) as db, db:
        _schema(db)
        if verdict == "ok":
            db.execute("DELETE FROM version_feedback WHERE id=? OR version=?", (record["id"], key))
        else:
            db.execute("INSERT OR REPLACE INTO version_feedback VALUES (?, ?, ?, ?, ?)",
                       (key, record["id"], record["source"].replace("\\", "/"), verdict, time.time()))
            db.execute("DELETE FROM version_feedback WHERE rowid IN (SELECT rowid FROM version_feedback "
                       "ORDER BY at DESC, rowid DESC LIMIT -1 OFFSET ?)", (MAX_ENTRIES,))
    return {"success": True, "target": record["id"], "source": record["source"], "verdict": verdict}


def flagged(state, records=None):
    """[{id, source, verdict, current}] of every stored mark; current is False once the note changed."""
    if not (state / DATABASE).is_file():
        return []
    try:
        with _connect(state, "ro") as db:
            rows = db.execute("SELECT version, id, source, verdict FROM version_feedback ORDER BY at DESC").fetchall()
    except sqlite3.Error:
        return []
    live = {version_key(r) for r in records or () if _trackable(r)} if records is not None else None
    return [{"id": rid, "source": source, "verdict": verdict,
             **({} if live is None else {"current": version in live})}
            for version, rid, source, verdict in rows if verdict in FLAGS]


def _flagged_versions(state, records):
    """{version key: verdict} for the given records' exact versions marked wrong or stale."""
    if not records or not (state / DATABASE).is_file():
        return {}
    keys = {key for record in records if _trackable(record) and (key := version_key(record))}
    if not keys:
        return {}
    try:
        with _connect(state, "ro") as db:
            rows = db.execute("SELECT version, verdict FROM version_feedback WHERE version IN (SELECT value FROM json_each(?))",
                              (json.dumps(sorted(keys)),)).fetchall()
    except sqlite3.Error:
        return {}  # damaged or busy marks never block retrieval
    return {key: verdict for key, verdict in rows if key in keys and verdict in FLAGS}


def version_warnings(state, records):
    """{id: verdict} for records whose exact current version is marked wrong or stale."""
    marks = _flagged_versions(state, records)
    return {r["id"]: marks[key] for r in records or () if _trackable(r) and (key := version_key(r)) in marks}


def annotate(state, context):
    """Mark delivered records in place; a note can never supply the field itself."""
    if not isinstance(context, dict):
        return context
    records = context.get("records")
    if not isinstance(records, list):
        return context
    sources = getattr(context, "sources", None)
    pool = [r for r in records if isinstance(r, dict)] + [r for r in sources or () if isinstance(r, dict)]
    try:
        marks = _flagged_versions(state, pool)
    except Exception:
        marks = {}

    def mark(record):
        if not isinstance(record, dict):
            return record
        record = {k: v for k, v in record.items() if k != FIELD}
        key = version_key(record) if marks and _trackable(record) else None
        if key in marks:
            record[FIELD] = marks[key]
        return record

    context["records"] = [mark(r) for r in records]
    if sources:
        context.sources = tuple(mark(r) for r in sources)
    return context
