# backend/routes/lab_forms.py
from __future__ import annotations

import os
import json
import uuid
import time
from typing import Any, Dict, List

import pyodbc
from flask import Blueprint, current_app, jsonify, request, send_file, g
from docx import Document
import re
from docx.shared import Pt, RGBColor

import shutil
import tempfile
import zipfile
from docx.oxml.ns import qn
from path_config import UPLOADS_DIR

# 配合 Nginx 的轉發邏輯，這裡不需要重複 /ai/api
bp = Blueprint("lab_forms_bp", __name__, url_prefix="/api/lab")
# ---------------------------
# helpers
# ---------------------------
def get_db_conn():
    # ✅ 走你專案統一的 GET_DB_CONN
    if "GET_DB_CONN" in current_app.config:
        cn = current_app.config["GET_DB_CONN"]()
        # ✅ 關鍵：避免 INSERT 後沒 commit 就被 rollback
        try:
            cn.autocommit = True
        except Exception:
            pass
        return cn

    driver = os.getenv("DB_DRIVER", "{ODBC Driver 17 for SQL Server}")
    server = os.getenv("DB_SERVER")
    db = os.getenv("DB_DATABASE")
    uid = os.getenv("DB_UID")
    pwd = os.getenv("DB_PWD")
    trusted = (os.getenv("DB_TRUSTED", "no") or "no").lower() in ("1", "true", "yes", "y")

    if trusted:
        cs = (
            f"DRIVER={driver};SERVER={server};DATABASE={db};"
            "Trusted_Connection=yes;TrustServerCertificate=yes;Encrypt=no"
        )
    else:
        cs = (
            f"DRIVER={driver};SERVER={server};DATABASE={db};UID={uid};PWD={pwd};"
            "TrustServerCertificate=yes;Encrypt=no"
        )

    # ✅ 這條本來就有 autocommit=True
    return pyodbc.connect(cs, autocommit=True)

def _json_err(e: Exception, status: int = 500):
    try:
        current_app.logger.exception("[lab] error")
    except Exception:
        pass
    return jsonify({"ok": False, "msg": str(e)}), status

def _obj_id(cur, name: str):
    cur.execute("SELECT OBJECT_ID(?, 'U')", (name,))
    r = cur.fetchone()
    return r[0] if r else None

def _obj_exists(cur, name: str) -> bool:
    return bool(_obj_id(cur, name))

def _has_col(cur, table: str, col: str) -> bool:
    # table 允許 'dbo.myInstance' 或 'myInstance'
    cur.execute(
        """
        SELECT COUNT(1)
        FROM syscolumns
        WHERE id = OBJECT_ID(?)
          AND name = ?
        """,
        (table, col),
    )
    return (cur.fetchone()[0] or 0) > 0


@bp.before_request
def _lab_dbg_before():
    g._lab_tag = uuid.uuid4().hex[:8]
    current_app.logger.info("[lab %s] %s %s", g._lab_tag, request.method, request.path)

def _lab_log_sql(sql: str, params=None):
    tag = getattr(g, "_lab_tag", "--------")
    current_app.logger.info("[lab %s] SQL: %s | %s", tag, " ".join(sql.split()), params)

@bp.get("/_probe_myInstance")
def probe_myInstance():
    cn = None
    cur = None
    try:
        cn = get_db_conn()
        cur = cn.cursor()

        out = {"ok": True, "tests": {}}

        # 1) dbo.myInstance
        try:
            cur.execute("SELECT TOP 1 form_id FROM dbo.myInstance")
            out["tests"]["dbo_select_top1"] = True
        except Exception as e:
            out["tests"]["dbo_select_top1"] = False
            out["tests"]["dbo_select_top1_err"] = str(e)

        # 2) bare myInstance
        try:
            cur.execute("SELECT TOP 1 form_id FROM myInstance")
            out["tests"]["bare_select_top1"] = True
        except Exception as e:
            out["tests"]["bare_select_top1"] = False
            out["tests"]["bare_select_top1_err"] = str(e)

        return jsonify(out)
    except Exception as e:
        return _json_err(e, 500)
    finally:
        try:
            if cur: cur.close()
        except Exception:
            pass
        try:
            if cn: cn.close()
        except Exception:
            pass

@bp.get("/_dbinfo")
def _dbinfo():
    cn = get_db_conn()
    cur = cn.cursor()

    cur.execute("SELECT DB_NAME() AS dbname, USER_NAME() AS db_user, SYSTEM_USER AS login_name")
    r = cur.fetchone()

    def oid(name: str):
        cur.execute("SELECT OBJECT_ID(?, 'U')", (name,))
        return cur.fetchone()[0]

    out = {
        "ok": True,
        "conn": {"db": r[0], "db_user": r[1], "system_user": r[2]},
        "object_ids": {
            "dbo.myTemplate": oid("dbo.myTemplate"),
            "dbo.myInstance": oid("dbo.myInstance"),
            "dbo.myExport": oid("dbo.myExport"),
            "bare myTemplate": oid("myTemplate"),
            "bare myInstance": oid("myInstance"),
            "bare myExport": oid("myExport"),
        }
    }

    cur.close()
    cn.close()
    return jsonify(out)

@bp.get("/_probe_template/<template_id>")
def probe_template(template_id: str):
    ensure_tables()
    cn = get_db_conn()
    cur = cn.cursor()
    try:
        cur.execute("SELECT COUNT(1) FROM dbo.myTemplate WHERE template_id=?", (template_id,))
        cnt = int(cur.fetchone()[0] or 0)
        return jsonify({"ok": True, "template_id": template_id, "exists_in_myTemplate": cnt})
    finally:
        cur.close(); cn.close()
        
@bp.get("/_dbcheck")
def dbcheck():
    cn = None
    cur = None
    try:
        cn = get_db_conn()
        cur = cn.cursor()

        # ✅ SQL2000-safe：不要 alias、不要用 system_user 當欄位別名
        cur.execute("SELECT DB_NAME(), USER_NAME(), SYSTEM_USER")
        row = cur.fetchone()

        out = {
            "ok": True,
            "conn": {"db": row[0], "db_user": row[1], "system_user": row[2]},
            "exists": {
                "dbo.myTemplate": _obj_exists(cur, "dbo.myTemplate"),
                "dbo.myInstance": _obj_exists(cur, "dbo.myInstance"),
                "dbo.myExport": _obj_exists(cur, "dbo.myExport"),
                "bare myTemplate": _obj_exists(cur, "myTemplate"),
                "bare myInstance": _obj_exists(cur, "myInstance"),
                "bare myExport": _obj_exists(cur, "myExport"),
            },
        }
        return jsonify(out)
    except Exception as e:
        return _json_err(e, 500)
    finally:
        try:
            if cur:
                cur.close()
        except Exception:
            pass
        try:
            if cn:
                cn.close()
        except Exception:
            pass

@bp.get("/_columns")
def db_columns():
    cn = get_db_conn()
    cur = cn.cursor()
    cur.execute("""
        SELECT o.name AS table_name, c.name AS col_name
        FROM sysobjects o
        JOIN syscolumns c ON c.id=o.id
        WHERE o.xtype='U' AND o.name IN ('myTemplate','myInstance','myExport')
        ORDER BY o.name, c.colid
    """)
    rows = cur.fetchall()
    cur.close(); cn.close()
    return jsonify({"ok": True, "columns": [{"table": r[0], "col": r[1]} for r in rows]})

def uploads_dir() -> str:
    base = UPLOADS_DIR
    os.makedirs(base, exist_ok=True)
    for sub in ("templates", "instances", "exports"):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    return base


def _rows_to_dicts(cursor) -> List[Dict[str, Any]]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]

def ensure_tables():
    """
    ✅ Production safe:
    - 絕對不做 CREATE / ALTER / CREATE INDEX（避免 262 權限錯）
    - 只檢查三張表是否存在
    - 缺表就丟出明確訊息（讓上層回 500/403）
    """
    cn = None
    cur = None
    try:
        cn = get_db_conn()
        cur = cn.cursor()

        # 你現在 DB 已改名：myTemplate / myInstance / myExport
        required = [
            "dbo.myTemplate",
            "dbo.myInstance",
            "dbo.myExport",
        ]

        missing = []
        for t in required:
            cur.execute("SELECT OBJECT_ID(?, 'U')", (t,))
            oid = cur.fetchone()[0]
            if not oid:
                missing.append(t)

        if missing:
            raise RuntimeError(
                "Missing tables: "
                + ", ".join(missing)
                + ". Please ask DBA to CREATE them in DB 'itac'."
            )

    finally:
        try:
            if cur:
                cur.close()
        except Exception:
            pass
        try:
            if cn:
                cn.close()
        except Exception:
            pass        
# ---------------------------
# 1) Debug docx structure (tables/cells)
# ---------------------------
@bp.get("/templates/debug-structure")
def debug_structure():
    docx_name = request.args.get("docx") or ""
    base = uploads_dir()
    path = os.path.join(base, "templates", docx_name)
    if not os.path.exists(path):
        return jsonify({"ok": False, "msg": f"docx not found: {path}"}), 404

    doc = Document(path)
    out = []
    for ti, t in enumerate(doc.tables):
        rows = []
        for ri, row in enumerate(t.rows):
            cols = []
            for ci, cell in enumerate(row.cells):
                txt = (cell.text or "").replace("\n", " ").strip()
                if len(txt) > 80:
                    txt = txt[:80] + "..."
                cols.append({"c": ci, "text": txt})
            rows.append({"r": ri, "cells": cols})
        out.append({"table": ti, "rows": rows})
    return jsonify({"ok": True, "docx": docx_name, "tables": out})


# ---------------------------
# 2) Register template (docx on disk) + schema/bindings
# ---------------------------
def _default_schema_and_bindings() -> tuple[Dict[str, Any], Dict[str, Any]]:
    schema = {
        "title": "實驗室管理｜委託測試接收單 (LQP-08-01)",
        "sections": [
            {
                "key": "basic",
                "title": "基本資訊",
                "fields": [
                    {"key": "filled_date", "label": "填表日期", "type": "date"},
                    {"key": "lab_no", "label": "委託編號", "type": "text"},
                ],
            },
            {
                "key": "customer",
                "title": "委託顧客資訊",
                "fields": [
                    {"key": "customer_name", "label": "委託顧客名稱", "type": "text"},
                    {"key": "dept", "label": "部門單位", "type": "text"},
                    {"key": "contact_name", "label": "聯絡人", "type": "text"},
                    {"key": "contact_tel", "label": "聯絡電話", "type": "text"},
                    {"key": "contact_fax", "label": "傳真", "type": "text"},
                    {"key": "contact_email", "label": "E-mail", "type": "text"},
                    {"key": "tax_id", "label": "統一編號", "type": "text"},
                    {"key": "address", "label": "聯絡地址", "type": "text"},
                    {"key": "discussion", "label": "顧客討論紀錄", "type": "textarea"},
                ],
            },
            {
                "key": "sample",
                "title": "送驗樣品資訊",
                "fields": [
                    {"key": "order_no", "label": "訂單號碼", "type": "text"},
                    {"key": "material_no", "label": "材質編號", "type": "text"},
                    {"key": "heat_no", "label": "爐號", "type": "text"},
                    {"key": "lot_no", "label": "製造批號", "type": "text"},
                    {"key": "production_qty", "label": "產品產量", "type": "number"},
                    {"key": "sample_qty", "label": "送驗數量", "type": "number"},
                    {"key": "sample_spec", "label": "測試件規格", "type": "text"},
                    {"key": "part_no", "label": "Part No.", "type": "text"},
                    {"key": "sample_desc", "label": "測試件品名", "type": "text"},
                    {
                        "key": "receive_method",
                        "label": "收樣方式",
                        "type": "radio_other",
                        "options": ["自行郵寄貨運", "到貴公司收樣", "其他"],
                    },
                    {"key": "receive_method_other", "label": "收樣方式(其他)", "type": "text"},
                ],
            },
            {
                "key": "tests",
                "title": "試驗項目",
                "fields": [
                    {"key": "tests.dimension", "label": "尺寸精度", "type": "checkbox_group"},
                    {"key": "tests.mechanical", "label": "機械性能", "type": "checkbox_group"},
                    {"key": "tests.functional", "label": "功能測試", "type": "checkbox_group"},
                    {"key": "tests.surface", "label": "表面處理", "type": "checkbox_group"},
                    {"key": "tests.other", "label": "其他", "type": "textarea"},
                    {"key": "test_methods.dimension", "label": "尺寸精度試驗方法", "type": "textarea"},
                    {"key": "test_methods.mechanical", "label": "機械性能試驗方法", "type": "textarea"},
                    {"key": "test_methods.functional", "label": "功能測試試驗方法", "type": "textarea"},
                    {"key": "test_methods.surface", "label": "表面處理試驗方法", "type": "textarea"},
                    {"key": "test_methods.other", "label": "其他試驗方法", "type": "textarea"},
                    {"key": "salt_spray_hours", "label": "鹽水噴霧小時", "type": "text"},
                    {"key": "salt_spray_type", "label": "鹽水噴霧類型", "type": "text"},
                    {"key": "salt_spray_other", "label": "鹽水噴霧其他說明", "type": "text"},
                ],
            },
            {
                "key": "report",
                "title": "報告需求資訊",
                "fields": [
                    {"key": "report.needs", "label": "報告需求", "type": "checkbox_group"},
                    {"key": "report.needs_other", "label": "報告需求其他", "type": "text"},
                    {"key": "report.conformity", "label": "符合性聲明", "type": "radio"},
                    {"key": "report.rule_type", "label": "判定規則類型", "type": "radio"},
                    {"key": "report.rule_has_drawing", "label": "附圖", "type": "boolean"},
                    {"key": "report.rule_drawing", "label": "圖號", "type": "text"},
                    {"key": "report.rule_spec", "label": "法規標準/規範", "type": "text"},
                ],
            },
            {
                "key": "outsource",
                "title": "外包需求",
                "fields": [
                    {"key": "outsource.has", "label": "外包需求", "type": "radio"},
                    {"key": "outsource.items", "label": "外包項目", "type": "text"},
                    {"key": "outsource.vendor_info", "label": "外包單位資訊", "type": "text"},
                ],
            },
            {
                "key": "other",
                "title": "其他需求與樣品處理",
                "fields": [
                    {"key": "other_requirements", "label": "其它需求", "type": "textarea"},
                    {"key": "sample_return", "label": "測試後樣品處理", "type": "radio"},
                ],
            },
        ],
    }

    bindings = {
        "strategy": "vars",
        "checkbox_style": {"checked": "☑", "unchecked": "□"},
        "rules": []
    }

    return schema, bindings

@bp.post("/st-init/")
def register_template():
    """
    POST /api/lab/templates/register
    body:
      {
        "name": "LQP-08-01",
        "docx": "LQP-08-01.docx",
        "strategy": "label_scan" | "vars"
      }
    """
    try:
        current_app.logger.info("[st-init] path=%s", request.path)

        try:
            ensure_tables()
        except Exception:
            pass

        data = request.get_json(silent=True)
        if data is None:
            raw = request.data.decode("utf-8", errors="ignore") if request.data else ""
            return jsonify({"ok": False, "msg": "invalid json", "raw": raw}), 400

        name = (data.get("name") or "").strip() or "LQP-08-01"
        docx_name = (data.get("docx") or "").strip()

        if not docx_name:
            return jsonify({"ok": False, "msg": "docx required"}), 400
        if not docx_name.lower().endswith(".docx"):
            return jsonify({"ok": False, "msg": "docx must end with .docx"}), 400

        # 固定從 uploads/templates 找模板
        base = uploads_dir()
        temp_dir = os.path.join(base, "templates")
        os.makedirs(temp_dir, exist_ok=True)

        fs_docx_path = os.path.join(temp_dir, docx_name)
        if not os.path.exists(fs_docx_path):
            return jsonify({
                "ok": False,
                "msg": "docx not found",
                "expected_path": fs_docx_path,
                "uploads_dir": base,
                "docx": docx_name,
            }), 404

        # ✅ 防呆：避免 0 bytes / 異常小檔被註冊
        try:
            size = os.path.getsize(fs_docx_path)
        except Exception:
            size = -1

        if size < 1024:
            return jsonify({
                "ok": False,
                "msg": "docx file is invalid or empty",
                "expected_path": fs_docx_path,
                "size": size,
                "docx": docx_name,
            }), 400

        # ✅ schema：補上 sample 區塊與 sample_desc
        schema, bindings = _default_schema_and_bindings()
        # 可由前端覆蓋 strategy
        req_strategy = (data.get("strategy") or "").strip().lower()
        if req_strategy in ("vars", "label_scan"):
            bindings["strategy"] = req_strategy

        template_id = None
        persisted = False

        cn = get_db_conn()
        try:
            try:
                cn.autocommit = True
            except Exception:
                pass

            cur = cn.cursor()
            try:
                # DB 只存檔名
                cur.execute(
                    "SELECT template_id FROM dbo.myTemplate WHERE name=? AND docx_path=?",
                    (name, docx_name),
                )
                r = cur.fetchone()

                if r:
                    template_id = r[0]

                    # ✅ 若已存在，同步更新 schema/bindings
                    cur.execute(
                        """
                        UPDATE dbo.myTemplate
                        SET schema_json=?, bindings_json=?
                        WHERE template_id=?
                        """,
                        (
                            json.dumps(schema, ensure_ascii=False),
                            json.dumps(bindings, ensure_ascii=False),
                            template_id,
                        ),
                    )
                    try:
                        cn.commit()
                    except Exception:
                        pass

                    return jsonify({
                        "ok": True,
                        "template_id": template_id,
                        "name": name,
                        "docx": docx_name,
                        "reused": True,
                        "updated": True,
                        "persisted": True,
                        "uploads_dir": base,
                        "strategy": bindings["strategy"],
                    })

                template_id = uuid.uuid4().hex
                cur.execute(
                    """
                    INSERT INTO dbo.myTemplate(template_id, name, docx_path, schema_json, bindings_json)
                    VALUES (?,?,?,?,?)
                    """,
                    (
                        template_id,
                        name,
                        docx_name,
                        json.dumps(schema, ensure_ascii=False),
                        json.dumps(bindings, ensure_ascii=False),
                    ),
                )
                try:
                    cn.commit()
                except Exception:
                    pass

            finally:
                try:
                    cur.close()
                except Exception:
                    pass
        finally:
            try:
                cn.close()
            except Exception:
                pass

        vcn = get_db_conn()
        try:
            try:
                vcn.autocommit = True
            except Exception:
                pass
            vcur = vcn.cursor()
            try:
                vcur.execute("SELECT COUNT(1) FROM dbo.myTemplate WHERE template_id=?", (template_id,))
                persisted = int(vcur.fetchone()[0] or 0) == 1
            finally:
                try:
                    vcur.close()
                except Exception:
                    pass
        finally:
            try:
                vcn.close()
            except Exception:
                pass

        if not persisted:
            return jsonify({
                "ok": False,
                "msg": "template_id returned but NOT persisted in dbo.myTemplate",
                "template_id": template_id,
                "name": name,
                "docx": docx_name,
            }), 500

        return jsonify({
            "ok": True,
            "template_id": template_id,
            "name": name,
            "docx": docx_name,
            "reused": False,
            "updated": False,
            "persisted": True,
            "uploads_dir": base,
            "strategy": bindings["strategy"],
        })

    except Exception as e:
        current_app.logger.exception("register_template failed")
        return jsonify({
            "ok": False,
            "msg": str(e),
            "args": [str(x) for x in getattr(e, "args", [])],
            "which": {"file": __file__, "mtime": os.path.getmtime(__file__), "pid": os.getpid()},
        }), 500            
# ---------------------------
# 3) Get template schema
# ---------------------------
@bp.get("/st-data/")
def get_template_by_query():
    ensure_tables()
    tid = request.args.get("template_id")
    if not tid:
        return jsonify({"ok": False, "msg": "id required"}), 400
    
    cn = get_db_conn()
    cur = cn.cursor()
    try:
        cur.execute("SELECT template_id, name, docx_path, schema_json, bindings_json FROM dbo.myTemplate WHERE template_id=?", (tid,))
        r = cur.fetchone()
        if not r: return jsonify({"ok": False, "msg": "not found"}), 404
        return jsonify({
            "ok": True,
            "template": {
                "template_id": r[0], "name": r[1], "docx_path": r[2],
                "schema": json.loads(r[3]), "bindings": json.loads(r[4])
            }
        })
    finally:
        cur.close(); cn.close()

def _get_next_lab_no(cur):
    cur.execute("DECLARE @x varchar(30); EXEC dbo.sp_lab_next_no @x OUTPUT; SELECT @x;")
    row = cur.fetchone()
    return row[0] if row else None


def _find_instance_by_lab_no(cur, lab_no: str):
    lab_no = (lab_no or "").strip()
    if not lab_no:
        return None

    has_lab_no = _has_col(cur, "dbo.myInstance", "lab_no")
    has_updated = _has_col(cur, "dbo.myInstance", "updated_at")

    if has_lab_no and has_updated:
        cur.execute(
            """
            SELECT TOP 1 form_id, template_id, values_json, created_at, updated_at
            FROM dbo.myInstance
            WHERE lab_no=?
            ORDER BY updated_at DESC, created_at DESC
            """,
            (lab_no,),
        )
        return cur.fetchone()

    if has_lab_no:
        cur.execute(
            """
            SELECT TOP 1 form_id, template_id, values_json, created_at
            FROM dbo.myInstance
            WHERE lab_no=?
            ORDER BY created_at DESC
            """,
            (lab_no,),
        )
        return cur.fetchone()

    cur.execute(
        """
        SELECT form_id, template_id, values_json, created_at
        FROM dbo.myInstance
        ORDER BY created_at DESC
        """
    )
    rows = cur.fetchall()
    for row in rows:
        try:
            values = json.loads(row[2] or "{}")
        except Exception:
            values = {}
        if (values.get("lab_no") or "").strip() == lab_no:
            return row

    return None


def _norm_text(value: Any) -> str:
    return str(value or "").strip().lower()


def _search_instance_match(values: Dict[str, Any], part_no: str, drawing_no: str, sample_spec: str) -> bool:
    if part_no and part_no not in _norm_text(values.get("part_no")):
        return False

    if drawing_no and drawing_no not in _norm_text((values.get("report") or {}).get("rule_drawing")):
        return False

    if sample_spec and sample_spec not in _norm_text(values.get("sample_spec")):
        return False

    return True


# ---------------------------
# 4) Save / Load instance
# ---------------------------
@bp.post("/instances/")
def create_instance():
    ensure_tables()

    # 1) 先取 JSON
    data = request.get_json(silent=True)
    if data is None:
        raw_data = request.data.decode("utf-8", errors="ignore") if request.data else "Empty"
        current_app.logger.error(f"❌ JSON 解析失敗，原始內容: {raw_data}")
        return jsonify({"ok": False, "msg": "無效的 JSON 格式"}), 400

    template_id = (data.get("template_id") or "").strip()
    values = data.get("values") or {}

    if not template_id:
        return jsonify({"ok": False, "msg": "template_id required"}), 400

    form_id = uuid.uuid4().hex
    cn = get_db_conn()
    cur = cn.cursor()

    try:
        # 2) 若 lab_no 沒帶，就由後端自動產生
        lab_no = (values.get("lab_no") or "").strip()
        if not lab_no:
            lab_no = _get_next_lab_no(cur)
            if not lab_no:
                raise RuntimeError("無法產生委託編號")
            values["lab_no"] = lab_no

        json_str = json.dumps(values, ensure_ascii=False)

        has_updated_at = _has_col(cur, "dbo.myInstance", "updated_at")
        has_lab_no = _has_col(cur, "dbo.myInstance", "lab_no")

        if has_updated_at and has_lab_no:
            cur.execute(
                """
                INSERT INTO dbo.myInstance(form_id, template_id, values_json, lab_no, updated_at)
                VALUES (?, ?, ?, ?, GETDATE())
                """,
                (form_id, template_id, json_str, lab_no),
            )
        elif has_lab_no:
            cur.execute(
                """
                INSERT INTO dbo.myInstance(form_id, template_id, values_json, lab_no)
                VALUES (?, ?, ?, ?)
                """,
                (form_id, template_id, json_str, lab_no),
            )
        elif has_updated_at:
            cur.execute(
                """
                INSERT INTO dbo.myInstance(form_id, template_id, values_json, updated_at)
                VALUES (?, ?, ?, GETDATE())
                """,
                (form_id, template_id, json_str),
            )
        else:
            cur.execute(
                """
                INSERT INTO dbo.myInstance(form_id, template_id, values_json)
                VALUES (?, ?, ?)
                """,
                (form_id, template_id, json_str),
            )

        cn.commit()

    except Exception as e:
        try:
            cn.rollback()
        except Exception:
            pass
        current_app.logger.error(f"SQL Error: {str(e)}")
        return jsonify({"ok": False, "msg": str(e)}), 500

    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            cn.close()
        except Exception:
            pass

    return jsonify({
        "ok": True,
        "form_id": form_id,
        "lab_no": values.get("lab_no", "")
    })

@bp.get("/instances/<form_id>")
def get_instance(form_id: str):
    ensure_tables()
    cn = get_db_conn()
    cur = cn.cursor()
    try:
        has_updated = _has_col(cur, "dbo.myInstance", "updated_at")
        if has_updated:
            cur.execute(
                "SELECT form_id, template_id, values_json, created_at, updated_at FROM dbo.myInstance WHERE form_id=?",
                (form_id,),
            )
        else:
            cur.execute(
                "SELECT form_id, template_id, values_json, created_at FROM dbo.myInstance WHERE form_id=?",
                (form_id,),
            )
        row = cur.fetchone()
    finally:
        cur.close()
        cn.close()

    if not row:
        return jsonify({"ok": False, "msg": "form instance not found"}), 404

    created_at = str(row[3])
    updated_at = str(row[4]) if (len(row) > 4 and row[4] is not None) else None

    return jsonify(
        {
            "ok": True,
            "form": {
                "form_id": row[0],
                "template_id": row[1],
                "values": json.loads(row[2]),
                "created_at": created_at,
                "updated_at": updated_at,
            },
        }
    )


@bp.get("/instances/by-lab-no/<lab_no>")
def get_instance_by_lab_no(lab_no: str):
    ensure_tables()
    cn = get_db_conn()
    cur = cn.cursor()
    try:
        row = _find_instance_by_lab_no(cur, lab_no)
    finally:
        cur.close()
        cn.close()

    if not row:
        return jsonify({"ok": False, "msg": "lab form not found"}), 404

    values = json.loads(row[2]) if row[2] else {}
    created_at = str(row[3]) if len(row) > 3 and row[3] is not None else None
    updated_at = str(row[4]) if len(row) > 4 and row[4] is not None else None

    return jsonify(
        {
            "ok": True,
            "form": {
                "form_id": row[0],
                "template_id": row[1],
                "values": values,
                "created_at": created_at,
                "updated_at": updated_at,
            },
        }
    )


@bp.get("/instances/search")
def search_instances():
    ensure_tables()

    lab_no = _norm_text(request.args.get("lab_no"))
    customer = _norm_text(request.args.get("customer"))
    filled_date = str(request.args.get("filled_date") or request.args.get("date") or "").strip()
    part_no = _norm_text(request.args.get("part_no"))
    drawing_no = _norm_text(request.args.get("drawing_no"))
    sample_spec = _norm_text(request.args.get("sample_spec"))
    limit_raw = request.args.get("limit")

    try:
        limit = int(limit_raw or 50)
    except Exception:
        limit = 50
    limit = max(1, min(limit, 200))

    cn = get_db_conn()
    cur = cn.cursor()
    try:
        has_updated = _has_col(cur, "dbo.myInstance", "updated_at")
        if has_updated:
            cur.execute(
                """
                SELECT form_id, template_id, values_json, created_at, updated_at
                FROM dbo.myInstance
                ORDER BY updated_at DESC, created_at DESC
                """
            )
        else:
            cur.execute(
                """
                SELECT form_id, template_id, values_json, created_at
                FROM dbo.myInstance
                ORDER BY created_at DESC
                """
            )

        rows = cur.fetchall()
    finally:
        cur.close()
        cn.close()

    matches = []
    for row in rows:
        try:
            values = json.loads(row[2] or "{}")
        except Exception:
            values = {}

        row_lab_no = _norm_text(values.get("lab_no"))
        row_customer = _norm_text(values.get("customer_name"))
        row_filled_date = str(values.get("filled_date") or "").strip()

        if lab_no and lab_no not in row_lab_no:
            continue
        if customer and customer not in row_customer:
            continue
        if filled_date and filled_date != row_filled_date:
            continue
        if not _search_instance_match(values, part_no, drawing_no, sample_spec):
            continue

        matches.append(
            {
                "form_id": row[0],
                "template_id": row[1],
                "lab_no": values.get("lab_no") or "",
                "customer_name": values.get("customer_name") or "",
                "contact_name": values.get("contact_name") or "",
                "contact_tel": values.get("contact_tel") or "",
                "contact_email": values.get("contact_email") or "",
                "filled_date": values.get("filled_date") or "",
                "part_no": values.get("part_no") or "",
                "drawing_no": ((values.get("report") or {}).get("rule_drawing") or ""),
                "sample_spec": values.get("sample_spec") or "",
                "sample_desc": values.get("sample_desc") or "",
                "material_no": values.get("material_no") or "",
                "lot_no": values.get("lot_no") or "",
                "production_qty": values.get("production_qty"),
                "created_at": str(row[3]) if len(row) > 3 and row[3] is not None else None,
                "updated_at": str(row[4]) if len(row) > 4 and row[4] is not None else None,
                "values": values,
            }
        )

        if len(matches) >= limit:
            break

    return jsonify({"ok": True, "rows": matches, "count": len(matches)})

@bp.put("/instances/<form_id>")
def update_instance(form_id: str):
    ensure_tables()
    data = request.get_json(force=True) or {}
    template_id = (data.get("template_id") or "").strip()
    values = data.get("values") or {}

    if not template_id:
        return jsonify({"ok": False, "msg": "template_id required"}), 400

    cn = get_db_conn()
    cur = cn.cursor()
    try:
        lab_no = (values.get("lab_no") or "").strip()
        if _has_col(cur, "dbo.myInstance", "updated_at"):
            if _has_col(cur, "dbo.myInstance", "lab_no"):
                cur.execute(
                    """
                    UPDATE dbo.myInstance
                    SET template_id=?, values_json=?, lab_no=?, updated_at=GETDATE()
                    WHERE form_id=?
                    """,
                    (template_id, json.dumps(values, ensure_ascii=False), lab_no, form_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE dbo.myInstance
                    SET template_id=?, values_json=?, updated_at=GETDATE()
                    WHERE form_id=?
                    """,
                    (template_id, json.dumps(values, ensure_ascii=False), form_id),
                )
        else:
            if _has_col(cur, "dbo.myInstance", "lab_no"):
                cur.execute(
                    """
                    UPDATE dbo.myInstance
                    SET template_id=?, values_json=?, lab_no=?
                    WHERE form_id=?
                    """,
                    (template_id, json.dumps(values, ensure_ascii=False), lab_no, form_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE dbo.myInstance
                    SET template_id=?, values_json=?
                    WHERE form_id=?
                    """,
                    (template_id, json.dumps(values, ensure_ascii=False), form_id),
                )

        if cur.rowcount <= 0:
            return jsonify({"ok": False, "msg": "form instance not found"}), 404
    finally:
        cur.close()
        cn.close()

    return jsonify({"ok": True, "form_id": form_id})


@bp.delete("/instances/<form_id>")
def delete_instance(form_id: str):
    ensure_tables()
    form_id = (form_id or "").strip()
    if not form_id:
        return jsonify({"ok": False, "msg": "form_id required"}), 400

    cn = get_db_conn()
    cur = cn.cursor()
    try:
        cur.execute("DELETE FROM dbo.myInstance WHERE form_id=?", (form_id,))
        deleted = int(cur.rowcount or 0)
        try:
            cn.commit()
        except Exception:
            pass
    except Exception as e:
        try:
            cn.rollback()
        except Exception:
            pass
        current_app.logger.exception("delete_instance failed")
        return jsonify({"ok": False, "msg": str(e)}), 500
    finally:
        cur.close()
        cn.close()

    if deleted <= 0:
        return jsonify({"ok": False, "msg": "form instance not found"}), 404
    return jsonify({"ok": True, "form_id": form_id})


@bp.post("/instances/delete")
def bulk_delete_instances():
    ensure_tables()
    data = request.get_json(silent=True) or {}
    form_ids = data.get("form_ids") or []
    if not isinstance(form_ids, list):
        return jsonify({"ok": False, "msg": "form_ids must be a list"}), 400

    cleaned = []
    seen = set()
    for item in form_ids:
        form_id = str(item or "").strip()
        if not form_id or form_id in seen:
            continue
        seen.add(form_id)
        cleaned.append(form_id)

    if not cleaned:
        return jsonify({"ok": False, "msg": "form_ids required"}), 400

    placeholders = ",".join(["?"] * len(cleaned))
    cn = get_db_conn()
    cur = cn.cursor()
    try:
        cur.execute(f"DELETE FROM dbo.myInstance WHERE form_id IN ({placeholders})", tuple(cleaned))
        deleted = int(cur.rowcount or 0)
        try:
            cn.commit()
        except Exception:
            pass
    except Exception as e:
        try:
            cn.rollback()
        except Exception:
            pass
        current_app.logger.exception("bulk_delete_instances failed")
        return jsonify({"ok": False, "msg": str(e)}), 500
    finally:
        cur.close()
        cn.close()

    return jsonify({"ok": True, "deleted": deleted, "form_ids": cleaned})

# ---------------------------
# 5) Export docx
# ---------------------------

# ---------------------------
# 5) Export docx
# ---------------------------

import re
from docx.shared import Pt, RGBColor

# ---------------------------
# Template vars engine: {{field}} / {{field|fs=..|b=..}} / {{cb:field:option}}
# 支援 paragraph + table 全掃
# ---------------------------

VAR_PATTERN = re.compile(r"\{\{([^}]+)\}\}")

def _get_value_by_path(values: dict, key: str):
    """
    支援：
      - 普通 key：customer_name
      - 點路徑：tests.other / report.conformity / outsource.has
    """
    key = (key or "").strip()
    if not key:
        return ""
    cur = values
    for part in key.split("."):
        part = part.strip()
        if part == "":
            return ""
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return ""
    return "" if cur is None else cur

def _parse_placeholder(raw: str):
    """
    raw: 例如
      "customer_name|fs=14|b=1|ff=Verdana"
      "cb:receive_method:自行郵寄貨運"
    return: (kind, key/field, option, opts)
    """
    raw = (raw or "").strip()

    # checkbox
    if raw.startswith("cb:"):
        try:
            _, field, option = [x.strip() for x in raw.split(":", 2)]
            return ("cb", field, option, {})
        except Exception:
            return ("bad", "", "", {})

    parts = [p.strip() for p in raw.split("|")]
    key = parts[0].strip()
    opts = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            opts[k.strip()] = v.strip()
    return ("var", key, "", opts)

def _apply_run_style(run, opts: dict):
    """
    預設樣式：
    - 字型：標楷體
    - 大小：12pt
    除非 placeholder 另外指定 fs / ff / b / i / u / color
    """

    # ✅ 預設字型：標楷體（中文）
    default_font = "DFKai-SB"
    run.font.name = default_font
    try:
        run._element.rPr.rFonts.set(qn("w:eastAsia"), default_font)
        run._element.rPr.rFonts.set(qn("w:ascii"), default_font)
        run._element.rPr.rFonts.set(qn("w:hAnsi"), default_font)
    except Exception:
        pass

    # ✅ 預設大小：12pt
    run.font.size = Pt(12)

    # ---- 覆蓋設定 ----
    if "fs" in opts:
        try:
            run.font.size = Pt(int(opts["fs"]))
        except Exception:
            pass

    if opts.get("b") == "1":
        run.bold = True

    if opts.get("i") == "1":
        run.italic = True

    if opts.get("u") == "1":
        run.underline = True

    if "ff" in opts:
        try:
            ff = opts["ff"]
            run.font.name = ff
            run._element.rPr.rFonts.set(qn("w:eastAsia"), ff)
            run._element.rPr.rFonts.set(qn("w:ascii"), ff)
            run._element.rPr.rFonts.set(qn("w:hAnsi"), ff)
        except Exception:
            pass

    if "color" in opts:
        try:
            c = opts["color"].replace("#", "")
            run.font.color.rgb = RGBColor.from_string(c)
        except Exception:
            pass

VAR_PATTERN = re.compile(r"\{\{([^}]+)\}\}")

def _get_value_by_path(values: dict, key: str):
    """
    支援：
    - customer_name
    - report.conformity
    - outsource.has
    """
    key = (key or "").strip()
    if not key:
        return ""
    cur = values
    for part in key.split("."):
        part = part.strip()
        if not part:
            return ""
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return ""
    return "" if cur is None else cur

def _parse_placeholder(raw: str):
    raw = (raw or "").strip()

    # checkbox
    if raw.startswith("cb:"):
        try:
            _, field, option = [x.strip() for x in raw.split(":", 2)]
            return ("cb", field, option, {})
        except Exception:
            return ("bad", "", "", {})

    parts = [p.strip() for p in raw.split("|")]
    key = parts[0].strip()
    opts = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            opts[k.strip()] = v.strip()
    return ("var", key, "", opts)

def _replace_last_box(text: str, checked_mark="☑"):
    """
    將字串中最後一個 □ 換成 ☑
    例：
    '□自行郵寄貨運' -> '☑自行郵寄貨運'
    """
    pos = text.rfind("□")
    if pos >= 0:
        return text[:pos] + checked_mark + text[pos + 1:]
    return text

def _replace_in_paragraph(paragraph, values: dict, checked="☑", unchecked="□"):
    """
    段落級替換：
    - 支援被拆 run 的 {{...}}
    - 預設字型標楷體 12pt
    - checkbox 若 template 前面已有 □，勾選時會把前面的 □ 改成 ☑，placeholder 本身不再輸出第二個框
    """
    full = paragraph.text
    if "{{" not in full:
        return {"found": 0, "replaced": 0, "missing": []}

    found = 0
    replaced = 0
    missing = []

    segments = []
    last = 0

    for m in VAR_PATTERN.finditer(full):
        found += 1
        raw = (m.group(1) or "").strip()

        # 前面的普通文字
        if m.start() > last:
            segments.append(("text", full[last:m.start()], {}))

        kind, key_or_field, option, opts = _parse_placeholder(raw)

        if kind == "cb":
            val = _get_value_by_path(values, key_or_field)

            is_checked = False
            if isinstance(val, list):
                is_checked = option in val
            else:
                is_checked = str(val) == str(option)

            # ✅ 不再直接輸出 □ / ☑，避免雙框
            # 若勾選，就把前一段最後一個 □ 換成 ☑
            if is_checked and segments:
                seg_type, seg_text, seg_opts = segments[-1]
                if seg_type == "text":
                    segments[-1] = ("text", _replace_last_box(seg_text, checked), seg_opts)

            # placeholder 本身輸出空字串
            segments.append(("text", "", {}))
            replaced += 1

        elif kind == "var":
            val = _get_value_by_path(values, key_or_field)

            # 普通缺值記錄
            if val == "" and "." not in key_or_field and key_or_field not in values:
                missing.append(key_or_field)

            val = "" if val is None else str(val)

            # ✅ 同時支援 nl=1 與 n1=1（容錯）
            if opts.get("nl") == "1" or opts.get("n1") == "1":
                val = val.replace("\\n", "\n").replace("\r\n", "\n")

            segments.append(("var", val, opts))
            replaced += 1

        else:
            segments.append(("text", "{{" + raw + "}}", {}))

        last = m.end()

    # 尾巴文字
    if last < len(full):
        segments.append(("text", full[last:], {}))

    # 清空原 paragraph runs
    p = paragraph._p
    for r in list(paragraph.runs):
        try:
            p.remove(r._r)
        except Exception:
            pass

    # 重建
    for seg_type, seg_text, seg_opts in segments:
        if seg_text == "":
            continue

        if "\n" in seg_text:
            parts = seg_text.split("\n")
            for i, part in enumerate(parts):
                run = paragraph.add_run(part)
                _apply_run_style(run, seg_opts if seg_type == "var" else {})
                if i < len(parts) - 1:
                    run.add_break()
        else:
            run = paragraph.add_run(seg_text)
            _apply_run_style(run, seg_opts if seg_type == "var" else {})

    return {"found": found, "replaced": replaced, "missing": missing}

def _fill_docx_by_vars(doc, values):
    checked = "☑"
    unchecked = "□"

    stats = {"found": 0, "replaced": 0, "missing": []}

    # paragraphs
    for p in doc.paragraphs:
        r = _replace_in_paragraph(p, values, checked, unchecked)
        stats["found"] += r["found"]
        stats["replaced"] += r["replaced"]
        stats["missing"].extend(r["missing"])

    # tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    r = _replace_in_paragraph(p, values, checked, unchecked)
                    stats["found"] += r["found"]
                    stats["replaced"] += r["replaced"]
                    stats["missing"].extend(r["missing"])

    # ✅ 讓你在 log 直接看到到底有沒有命中 placeholder
    current_app.logger.error("[DOCX VARS] found=%s replaced=%s missing_sample=%s",
                             stats["found"], stats["replaced"],
                             stats["missing"][:20])

# ---------------------------
# Label-scan engine (XXXXXX 填入)
# ---------------------------

def _fill_docx_by_label_scan(doc: Document, bindings: Dict[str, Any], values: Dict[str, Any]):
    checked = bindings.get("checkbox_style", {}).get("checked", "☑")
    rules = bindings.get("rules", []) or []

    def _norm(s: str) -> str:
        return (s or "").replace("\n", " ").strip()

    def v2s(k: str) -> str:
        v = values.get(k)
        if v is None:
            return ""
        if isinstance(v, (list, tuple)):
            return "、".join([str(x) for x in v if x is not None])
        return str(v)

    def _is_xxxxxx_cell(cell) -> bool:
        return _norm(cell.text) == "XXXXXX"

    def _uniq_row_cells(row):
        uniq = []
        seen = set()
        for c in row.cells:
            key = id(c._tc)
            if key in seen:
                continue
            seen.add(key)
            uniq.append(c)
        return uniq

    def _find_nearest_xxxxxx(t, r_idx: int, c_idx: int):
        # same row to the right
        row_cells = _uniq_row_cells(t.rows[r_idx])
        for j in range(c_idx + 1, min(len(row_cells), c_idx + 7)):
            if _is_xxxxxx_cell(row_cells[j]):
                return row_cells[j]

        # next 1~2 rows, nearby columns +-2
        for rr in range(r_idx + 1, min(len(t.rows), r_idx + 3)):
            down_cells = _uniq_row_cells(t.rows[rr])
            for cc in range(max(0, c_idx - 2), min(len(down_cells), c_idx + 3)):
                if _is_xxxxxx_cell(down_cells[cc]):
                    return down_cells[cc]
        return None

    written = set()
    marked = set()

    for t in doc.tables:
        for r_idx, row in enumerate(t.rows):
            cells = _uniq_row_cells(row)
            for c_idx, cell in enumerate(cells):
                txt = _norm(cell.text)
                if not txt:
                    continue

                for rule in rules:
                    lab = (rule.get("label_contains") or "").strip()
                    field = (rule.get("field") or "").strip()
                    if not lab or not field:
                        continue
                    if lab not in txt:
                        continue

                    # checkbox/radio
                    if rule.get("mark_option"):
                        if field in marked and not rule.get("allow_multiple"):
                            continue
                        option = rule["mark_option"]
                        curv = values.get(field)
                        if curv == option and "□" in cell.text:
                            cell.text = cell.text.replace("□", checked, 1)
                            marked.add(field)
                        continue

                    # normal
                    if field in written and not rule.get("allow_multiple"):
                        continue

                    val = v2s(field)
                    if not val:
                        continue

                    target = _find_nearest_xxxxxx(t, r_idx, c_idx)
                    if target is not None:
                        target.text = val
                        written.add(field)
                    # 找不到就不寫，避免覆蓋任何內容


# ---------------------------
# Export build/save + download (POST build, GET download)
# ---------------------------

def _resolve_template_path(docx_in_db: str) -> Dict[str, Any]:
    """
    DB 內 docx_path 可能是：
    - 舊的絕對路徑 C:\\ai_erp\\uploads\\templates\\LQP-08-01.docx
    - 或只存檔名 LQP-08-01.docx

    這裡統一轉成： uploads_dir()/templates/<docx_name>
    """
    docx_in_db = (docx_in_db or "").strip()
    docx_name = os.path.basename(docx_in_db)
    base = uploads_dir()
    docx_path = os.path.join(base, "templates", docx_name)
    return {"docx_in_db": docx_in_db, "docx_name": docx_name, "base": base, "docx_path": docx_path}

def _safe_open_docx(path: str) -> Document:
    """
    Windows/IIS 常見狀況：
    - os.path.exists=True 但檔案仍在寫入/被鎖住 → python-docx 會噴 PackageNotFoundError
    - 檔案是 0 bytes 或不是 docx(zip) → 一樣噴
    解法：
    1) 檢查檔案大小
    2) 用 zipfile 先驗證是不是 docx
    3) 複製到 temp 再用 Document 開（避開鎖檔）
    4) 必要時重試幾次
    """
    if not os.path.exists(path):
        raise FileNotFoundError(path)

    size = os.path.getsize(path)
    if size < 1024:  # docx 幾乎不可能小於 1KB
        raise RuntimeError(f"docx file too small ({size} bytes): {path}")

    # 先驗證是否為 zip (docx 本質是 zip)
    try:
        with zipfile.ZipFile(path, "r") as z:
            _ = z.namelist()  # 觸發讀取
    except Exception as e:
        raise RuntimeError(f"docx is not a valid zip/package: {path} err={e}")

    # 複製到 temp 開啟（避免被鎖/半寫入）
    tmp_dir = tempfile.mkdtemp(prefix="labdocx_")
    tmp_path = os.path.join(tmp_dir, os.path.basename(path))
    shutil.copy2(path, tmp_path)

    return Document(tmp_path)

def _make_export_docx(form_id: str) -> Dict[str, Any]:
    ensure_tables()

    cn = get_db_conn()
    cur = cn.cursor()
    cur.execute(
        """
        SELECT i.form_id, i.template_id, i.values_json, t.docx_path, t.bindings_json
        FROM dbo.myInstance i
        JOIN dbo.myTemplate t ON t.template_id=i.template_id
        WHERE i.form_id=?
        """,
        (form_id,),
    )
    row = cur.fetchone()
    cur.close()
    cn.close()

    if not row:
        return {"ok": False, "status": 404, "msg": "form instance not found"}

    values = json.loads(row[2]) if row[2] else {}
    bindings = json.loads(row[4]) if row[4] else {}
    r = _resolve_template_path(row[3])

    # debug
    current_app.logger.error(
        "[EXPORT BUILD] form_id=%s FORMS_UPLOAD_DIR=%r uploads_dir()=%r docx_in_db=%r docx_path=%r exists=%s",
        form_id,
        os.getenv("FORMS_UPLOAD_DIR"),
        r["base"],
        r["docx_in_db"],
        r["docx_path"],
        os.path.exists(r["docx_path"]),
    )
    # 🔎 DEBUG: 檢查 docx 檔案狀態
# 🔎 DEBUG: 檢查 docx 檔案狀態（用 resolved path）
    try:
        st = os.stat(r["docx_path"])
        current_app.logger.error(
            "[EXPORT BUILD] docx_path=%r exists=%s size=%s mtime=%s",
            r["docx_path"],
            os.path.exists(r["docx_path"]),
            st.st_size,
            time.ctime(st.st_mtime),
        )
    except Exception as e:
        current_app.logger.error("[EXPORT BUILD] stat failed docx_path=%r err=%s", r["docx_path"], e)

    if not r["docx_name"]:
        return {"ok": False, "status": 500, "msg": "template docx_name empty", "docx_in_db": r["docx_in_db"]}

    if not os.path.exists(r["docx_path"]):
        return {
            "ok": False,
            "status": 500,
            "msg": "template docx missing",
            "docx_in_db": r["docx_in_db"],
            "docx_name": r["docx_name"],
            "uploads_dir": r["base"],
            "expected_path": r["docx_path"],
        }

    # open template
    doc = Document(r["docx_path"])

    # ✅ 自動偵測：只要模板內有 {{...}} 就走 vars
    has_vars = any("{{" in p.text for p in doc.paragraphs)
    if not has_vars:
        for t in doc.tables:
            for row in t.rows:
                for cell in row.cells:
                    if "{{" in cell.text:
                        has_vars = True
                        break
                if has_vars: break
            if has_vars: break

    strategy = (bindings.get("strategy") or "").strip().lower()
    if strategy == "vars" or has_vars:
        _fill_docx_by_vars(doc, values)
    else:
        _fill_docx_by_label_scan(doc, bindings, values)
    # save export
    export_id = uuid.uuid4().hex
    out_dir = os.path.join(r["base"], "exports")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{export_id}.docx")
    doc.save(out_path)

    # record
    cn = get_db_conn()
    cur = cn.cursor()
    cur.execute(
        "INSERT INTO dbo.myExport(export_id,form_id,fmt,file_path) VALUES (?,?,?,?)",
        (export_id, form_id, "docx", out_path),
    )
    try:
        cn.commit()
    except Exception:
        pass
    cur.close()
    cn.close()

    # ✅ 回傳「下載 endpoint」而不是直接 send_file，避免 iframe/權限問題
    return {
        "ok": True,
        "export_id": export_id,
        "out_path": out_path,
        "download_url": f"/ai/api/lab/exports/{export_id}.docx",
    }

@bp.post("/instances/<form_id>/export-docx")
@bp.post("/instances/<form_id>/export-docx/")
def export_docx_build(form_id: str):
    """
    POST：產檔 + 回傳 download_url
    前端用 fetch POST 取得 url，然後用 window.location.href 觸發 GET 下載（避免「需要權限」）
    """
    res = _make_export_docx(form_id)
    if not res.get("ok"):
        return jsonify({"ok": False, "msg": res.get("msg"), "detail": res}), int(res.get("status", 500))
    return jsonify({"ok": True, "export_id": res["export_id"], "download_url": res["download_url"]})


@bp.get("/exports/<export_id>.docx")
def export_docx_download(export_id: str):
    """
    GET：下載檔案
    這個 GET 請用 top window 觸發：window.location.href = download_url
    """
    ensure_tables()

    cn = get_db_conn()
    cur = cn.cursor()
    cur.execute("SELECT file_path FROM dbo.myExport WHERE export_id=?", (export_id,))
    r = cur.fetchone()
    cur.close()
    cn.close()

    if not r:
        return jsonify({"ok": False, "msg": "export not found"}), 404

    file_path = (r[0] or "").strip()
    if not file_path or not os.path.exists(file_path):
        return jsonify({"ok": False, "msg": "export file missing", "file_path": file_path}), 404

    resp = send_file(file_path, as_attachment=True, download_name=f"{export_id}.docx")
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp

@bp.route("/instances/<form_id>/export-docx", methods=["GET", "POST"])
@bp.route("/instances/<form_id>/export-docx/", methods=["GET", "POST"])
def export_docx(form_id: str):

    # ✅ 極限除錯：確認你跑的檔案/程序/環境變數
    current_app.logger.error(
        "[EXPORT DBG] file=%s mtime=%s pid=%s FORMS_UPLOAD_DIR=%r uploads_dir()=%r path=%s",
        __file__,
        time.ctime(os.path.getmtime(__file__)),
        os.getpid(),
        os.getenv("FORMS_UPLOAD_DIR"),
        uploads_dir(),
        request.path,
    )

    ensure_tables()

    # -------------------------
    # 1) 取 instance + template
    # -------------------------
    cn = get_db_conn()
    cur = cn.cursor()
    cur.execute(
        """
        SELECT i.form_id, i.template_id, i.values_json, t.docx_path, t.bindings_json
        FROM dbo.myInstance i
        JOIN dbo.myTemplate t ON t.template_id=i.template_id
        WHERE i.form_id=?
        """,
        (form_id,),
    )
    row = cur.fetchone()
    cur.close()
    cn.close()

    if not row:
        return jsonify({"ok": False, "msg": "form instance not found"}), 404

    values = json.loads(row[2]) if row[2] else {}
    docx_in_db = (row[3] or "").strip()      # DB 可能是舊絕對路徑/或新檔名
    bindings = json.loads(row[4]) if row[4] else {}

    # -------------------------
    # 2) 組出真正範本路徑（強制用 uploads_dir()/templates）
    # -------------------------
    docx_name = os.path.basename(docx_in_db)  # ✅ 統一轉檔名
    base = uploads_dir()
    docx_path = os.path.join(base, "templates", docx_name)

    current_app.logger.error(
        "[EXPORT DBG] docx_in_db=%r docx_name=%r resolved_docx_path=%r exists=%s",
        docx_in_db, docx_name, docx_path, os.path.exists(docx_path)
    )

    if not docx_name:
        return jsonify({"ok": False, "msg": "template docx_name empty", "docx_in_db": docx_in_db}), 500

    if not os.path.exists(docx_path):
        return jsonify({
            "ok": False,
            "msg": "template docx missing",
            "docx_in_db": docx_in_db,
            "docx_name": docx_name,
            "uploads_dir": base,
            "expected_path": docx_path,
        }), 500

    # -------------------------
    # 3) 開啟 docx + 套表
    # -------------------------
    doc = Document(docx_path)

    if bindings.get("strategy") == "label_scan":
        _fill_docx_by_label_scan(doc, bindings, values)

    # -------------------------
    # 4) 存檔（exports）
    # -------------------------
    export_id = uuid.uuid4().hex
    out_dir = os.path.join(base, "exports")
    os.makedirs(out_dir, exist_ok=True)

    out_path = os.path.join(out_dir, f"{export_id}.docx")
    doc.save(out_path)

    # -------------------------
    # 5) 寫入匯出紀錄
    # -------------------------
    cn = get_db_conn()
    cur = cn.cursor()
    cur.execute(
        "INSERT INTO dbo.myExport(export_id,form_id,fmt,file_path) VALUES (?,?,?,?)",
        (export_id, form_id, "docx", out_path),
    )
    try:
        cn.commit()
    except Exception:
        pass
    cur.close()
    cn.close()

    # -------------------------
    # 6) 回傳檔案
    # -------------------------
    return send_file(out_path, as_attachment=True, download_name=f"{form_id}.docx")
