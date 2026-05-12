# backend/routes/lab_mech.py
from __future__ import annotations

import os
import json
import uuid
import time
import shutil
import tempfile
import zipfile
import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

import pyodbc
from flask import Blueprint, current_app, jsonify, request, send_file, g
from docx import Document
from docx.shared import RGBColor
from docx.oxml.ns import qn
from utils.sqlclient_bridge import query_all as sc_query_all, query_one as sc_query_one, execute as sc_execute

from services.lab_mech_rules import (
    judge_hardness,
    judge_numeric,
    judge_ok_ng,
    judge_decarb,
    calc_summary,
    calc_salt_end,
    judge_salt_spray,
)
from path_config import UPLOADS_DIR
from routes import realtime as rt_realtime

bp = Blueprint("lab_mech_api", __name__, url_prefix="/lab/mech")
# =========================================================
# helpers
# =========================================================
def get_db_conn():
    # ✅ 對齊 lab_forms.py
    if "GET_DB_CONN" in current_app.config:
        cn = current_app.config["GET_DB_CONN"]()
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

    return pyodbc.connect(cs, autocommit=True)


def _json_err(e: Exception, status: int = 500):
    try:
        current_app.logger.exception("[lab_mech] error")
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


def _sc_obj_exists(name: str) -> bool:
    row = sc_query_one("SELECT OBJECT_ID(?, 'U') AS obj_id", [name])
    return bool((row or {}).get("obj_id"))


def _sc_has_col(table: str, col: str) -> bool:
    row = sc_query_one(
        """
        SELECT 1 AS ok
        FROM syscolumns
        WHERE id = OBJECT_ID(?)
          AND name = ?
        """,
        [table, col],
    )
    return bool(row)


def _json_safe_value(value: Any):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return value


def _json_safe_data(value: Any):
    if isinstance(value, dict):
        return {k: _json_safe_data(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe_data(v) for v in value]
    return _json_safe_value(value)


def _rows_to_dicts(cursor) -> List[Dict[str, Any]]:
    cols = [c[0] for c in cursor.description]
    rows: List[Dict[str, Any]] = []
    for raw_row in cursor.fetchall():
        row: Dict[str, Any] = {}
        for idx, col in enumerate(cols):
            row[col] = _json_safe_value(raw_row[idx])
        rows.append(row)
    return rows


def _safe_json_loads(text: str):
    try:
        return json.loads(text or "{}")
    except Exception:
        return {}


def _request_actor() -> str:
    sid = str(request.headers.get("X-RT-SID") or "").strip()
    if sid:
        try:
            with rt_realtime._LOCK:
                session = rt_realtime.sessions.get(sid) or {}
                user = session.get("user") or {}
            actor = str(user.get("name") or user.get("account") or "").strip()
            if actor:
                return actor
        except Exception:
            pass
    for key in ("X-User-Name", "X-User-Account"):
        actor = str(request.headers.get(key) or "").strip()
        if actor:
            return actor
    return ""


def _blank_to_none(value: Any):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _decimal_or_none(value: Any):
    value = _blank_to_none(value)
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(Decimal(text))
    except Exception:
        return None


def _int_or_none(value: Any):
    raw = _blank_to_none(value)
    if raw is None:
        return None
    try:
        return int(Decimal(str(raw).replace(",", "")))
    except Exception:
        return None


def _int_or_zero(value: Any) -> int:
    parsed = _int_or_none(value)
    return parsed if parsed is not None else 0


def _has_any_value(*values: Any) -> bool:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str):
            if value.strip():
                return True
            continue
        return True
    return False


def _date_text_or_none(value: Any):
    value = _blank_to_none(value)
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("T", " ")
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S") if "H" in fmt else dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _next_report_no_sc() -> str:
    prefix = f"MEC{datetime.now():%Y%m%d}-"
    row = sc_query_one(
        """
        SELECT MAX(TRY_CAST(RIGHT(report_no, 3) AS int)) AS max_no
        FROM dbo.labMechRptMain
        WHERE report_no LIKE ?
        """,
        [f"{prefix}%"],
    )
    next_no = _int_or_zero((row or {}).get("max_no")) + 1
    return f"{prefix}{next_no:03d}"


def _safe_json_loads(text: str):
    try:
        return json.loads(text or "{}")
    except Exception:
        return {}


def uploads_dir() -> str:
    base = UPLOADS_DIR
    os.makedirs(base, exist_ok=True)
    for sub in ("templates", "instances", "exports"):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    return base


def _format_date_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text[:19] if text else ""


def _format_day_text(value: Any) -> str:
    text = _format_date_text(value)
    return text[:10] if text else ""


def _sanitize_filename(name: str) -> str:
    text = str(name or "").strip()
    text = os.path.basename(text)
    text = re.sub(r"[^\w\u4e00-\u9fff\-. ]+", "_", text)
    return text[:180].strip(" ._") or f"image_{uuid.uuid4().hex[:8]}.png"


def _mech_image_dir(report_id: int) -> str:
    folder = os.path.join(uploads_dir(), "instances", f"mech_{int(report_id)}", "images")
    os.makedirs(folder, exist_ok=True)
    return folder


def _mech_temp_image_dir() -> str:
    folder = os.path.join(uploads_dir(), "instances", "lab_mech_images")
    os.makedirs(folder, exist_ok=True)
    return folder


def _safe_mech_temp_file_path(rel_path: str) -> str:
    rel_norm = str(rel_path or "").replace("\\", "/").lstrip("/")
    root = os.path.abspath(_mech_temp_image_dir())
    target = os.path.abspath(os.path.join(root, rel_norm))
    if os.path.commonpath([root, target]) != root:
        raise RuntimeError("invalid file path")
    return target


def _list_mech_images(report_id: int) -> List[Dict[str, Any]]:
    folder = _mech_image_dir(report_id)
    rows: List[Dict[str, Any]] = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        if not name.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp")):
            continue
        rows.append(
            {
                "name": name,
                "path": path,
                "size": os.path.getsize(path),
                "url": f"/ai/api/lab/mech/reports/{int(report_id)}/images/{name}",
            }
        )
    return rows

def ensure_mech_tables():
    """
    ✅ 對齊 lab_forms.py：
    - 不做 CREATE / ALTER / INDEX
    - 只檢查必要 table 是否存在
    """
    cn = None
    cur = None
    try:
        cn = get_db_conn()
        cur = cn.cursor()

        required = [
            "dbo.labMechRptMain",
            "dbo.labMechSpec",
            "dbo.labMechRptItem",
            "dbo.labMechTestValues",
            "dbo.labMechTestStatus",
            "dbo.labMechTestDecarb",
            "dbo.labMechSaltSpray",
            "dbo.labMechHydrogen",
            "dbo.labMechHydrogenData",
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
                + ". Please ask DBA to CREATE them first."
            )

        if not _has_col(cur, "dbo.labMechRptMain", "final_result"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD final_result nvarchar(20) NULL")
        if not _has_col(cur, "dbo.labMechRptMain", "judge_date"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD judge_date datetime NULL")
        if not _has_col(cur, "dbo.labMechRptMain", "judge_reviewer"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD judge_reviewer nvarchar(100) NULL")
        if not _has_col(cur, "dbo.labMechRptMain", "is_deleted"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD is_deleted bit NOT NULL CONSTRAINT DF_labMechRptMain_is_deleted DEFAULT(0)")
        if not _has_col(cur, "dbo.labMechRptMain", "deleted_at"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD deleted_at datetime NULL")
        if not _has_col(cur, "dbo.labMechRptMain", "deleted_by"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD deleted_by nvarchar(100) NULL")
        if not _has_col(cur, "dbo.labMechRptMain", "created_by"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD created_by nvarchar(100) NULL")
        if not _has_col(cur, "dbo.labMechRptMain", "updated_by"):
            cur.execute("ALTER TABLE dbo.labMechRptMain ADD updated_by nvarchar(100) NULL")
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


def _ensure_mech_tables_sc():
    required = [
        "dbo.labMechRptMain",
        "dbo.labMechSpec",
        "dbo.labMechRptItem",
        "dbo.labMechTestValues",
        "dbo.labMechTestStatus",
        "dbo.labMechTestDecarb",
        "dbo.labMechSaltSpray",
        "dbo.labMechHydrogen",
        "dbo.labMechHydrogenData",
    ]
    missing = [table for table in required if not _sc_obj_exists(table)]
    if missing:
        raise RuntimeError("Missing tables: " + ", ".join(missing) + ". Please ask DBA to CREATE them first.")

    alters = [
        ("final_result", "ALTER TABLE dbo.labMechRptMain ADD final_result nvarchar(20) NULL"),
        ("judge_date", "ALTER TABLE dbo.labMechRptMain ADD judge_date datetime NULL"),
        ("judge_reviewer", "ALTER TABLE dbo.labMechRptMain ADD judge_reviewer nvarchar(100) NULL"),
        ("is_deleted", "ALTER TABLE dbo.labMechRptMain ADD is_deleted bit NOT NULL CONSTRAINT DF_labMechRptMain_is_deleted DEFAULT(0)"),
        ("deleted_at", "ALTER TABLE dbo.labMechRptMain ADD deleted_at datetime NULL"),
        ("deleted_by", "ALTER TABLE dbo.labMechRptMain ADD deleted_by nvarchar(100) NULL"),
        ("created_by", "ALTER TABLE dbo.labMechRptMain ADD created_by nvarchar(100) NULL"),
        ("updated_by", "ALTER TABLE dbo.labMechRptMain ADD updated_by nvarchar(100) NULL"),
    ]
    for col_name, sql in alters:
        if not _sc_has_col("dbo.labMechRptMain", col_name):
            sc_execute(sql)


LAB_MECH_SHARED_OPTION_CFG = {
    "method_code": {
        "table": "dbo.lab_mech_method_option",
        "col": "method_code",
        "label": "試驗方法",
        "ensure_sql": """
IF OBJECT_ID(N'dbo.lab_mech_method_option', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.lab_mech_method_option (
        id int IDENTITY(1,1) NOT NULL PRIMARY KEY,
        method_code nvarchar(255) NOT NULL,
        created_at datetime NOT NULL DEFAULT GETDATE()
    )
END
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'UX_lab_mech_method_option_method_code'
      AND object_id = OBJECT_ID(N'dbo.lab_mech_method_option')
)
BEGIN
    CREATE UNIQUE INDEX UX_lab_mech_method_option_method_code
    ON dbo.lab_mech_method_option(method_code)
END
""".strip(),
    },
    "instrument_no": {
        "table": "dbo.lab_mech_instrument_option",
        "col": "instrument_no",
        "label": "儀器編號",
        "ensure_sql": """
IF OBJECT_ID(N'dbo.lab_mech_instrument_option', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.lab_mech_instrument_option (
        id int IDENTITY(1,1) NOT NULL PRIMARY KEY,
        instrument_no nvarchar(255) NOT NULL,
        created_at datetime NOT NULL DEFAULT GETDATE()
    )
END
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'UX_lab_mech_instrument_option_instrument_no'
      AND object_id = OBJECT_ID(N'dbo.lab_mech_instrument_option')
)
BEGIN
    CREATE UNIQUE INDEX UX_lab_mech_instrument_option_instrument_no
    ON dbo.lab_mech_instrument_option(instrument_no)
END
""".strip(),
    },
}


def _lab_mech_shared_cfg(key: str):
    return LAB_MECH_SHARED_OPTION_CFG.get((key or "").strip())


def _ensure_lab_mech_shared_table_sc(cfg: Optional[Dict[str, Any]]):
    sql = str((cfg or {}).get("ensure_sql") or "").strip()
    if sql:
        sc_execute(sql)


def _fetch_mech_customer_map_sc(entrust_nos: List[str]) -> Dict[str, Dict[str, Any]]:
    cleaned = []
    seen = set()
    for value in entrust_nos:
        key = str(value or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        cleaned.append(key)
    if not cleaned or not _sc_obj_exists("dbo.myInstance") or not _sc_has_col("dbo.myInstance", "lab_no"):
        return {}
    result: Dict[str, Dict[str, Any]] = {}
    chunk_size = 900
    for idx in range(0, len(cleaned), chunk_size):
        chunk = cleaned[idx: idx + chunk_size]
        placeholders = ",".join("?" for _ in chunk)
        rows = sc_query_all(
            f"""
            SELECT lab_no, values_json
            FROM dbo.myInstance
            WHERE lab_no IN ({placeholders})
            """,
            chunk,
        )
        for row in rows:
            lab_no = str(row.get("lab_no") or "").strip()
            if not lab_no or lab_no in result:
                continue
            values = _safe_json_loads(row.get("values_json") or "")
            result[lab_no] = {
                "customer_name": str(values.get("customer_name") or "").strip(),
            }
    return result


def _fetch_report_full_sc(report_id: int) -> Dict[str, Any]:
    _ensure_mech_tables_sc()
    report = sc_query_one(
        "SELECT * FROM dbo.labMechRptMain WHERE id=? AND ISNULL(is_deleted, 0)=0",
        [report_id],
    )
    if not report:
        raise RuntimeError("report not found")

    items = sc_query_all(
        """
        SELECT *
        FROM dbo.labMechRptItem
        WHERE report_id=?
        ORDER BY sort_no, id
        """,
        [report_id],
    )

    for item in items:
        item_id = item["id"]
        judge_mode = str(item.get("judge_mode") or "").strip().lower()
        item["rows"] = []
        item["data"] = None

        if judge_mode == "numeric_range":
            raw_rows = sc_query_all(
                """
                SELECT *
                FROM dbo.labMechTestValues
                WHERE report_test_id=?
                ORDER BY sample_no, reading_no, id
                """,
                [item_id],
            )
            if item.get("test_code") in ("core_hardness", "surface_hardness"):
                grouped: Dict[int, Dict[str, Any]] = {}
                for row in raw_rows:
                    sample_no = int(row["sample_no"])
                    if sample_no not in grouped:
                        grouped[sample_no] = {
                            "sample_no": sample_no,
                            "values": [],
                            "avg_value": row.get("avg_value"),
                            "judge_value": row.get("judge_value"),
                            "result": row.get("result"),
                            "is_out_of_spec": bool(row.get("is_out_of_spec") or 0),
                        }
                    grouped[sample_no]["values"].append(row.get("value_num"))
                    grouped[sample_no]["avg_value"] = row.get("avg_value")
                    grouped[sample_no]["judge_value"] = row.get("judge_value")
                    grouped[sample_no]["result"] = row.get("result")
                    grouped[sample_no]["is_out_of_spec"] = bool(row.get("is_out_of_spec") or 0)
                item["rows"] = sorted(grouped.values(), key=lambda value: value["sample_no"])
            else:
                item["rows"] = [
                    {
                        "sample_no": row.get("sample_no"),
                        "reading_no": row.get("reading_no"),
                        "value": row.get("value_num"),
                        "avg_value": row.get("avg_value"),
                        "judge_value": row.get("judge_value"),
                        "result": row.get("result"),
                        "is_out_of_spec": bool(row.get("is_out_of_spec") or 0),
                        "remark": row.get("remark"),
                    }
                    for row in raw_rows
                ]
        elif judge_mode == "ok_ng":
            item["rows"] = [
                {
                    "sample_no": row.get("sample_no"),
                    "status": row.get("result_status"),
                    "result": "PASS" if str(row.get("result_status") or "").upper() == "OK" else "FAIL",
                    "is_out_of_spec": bool(row.get("is_out_of_spec") or 0),
                    "remark": row.get("remark"),
                }
                for row in sc_query_all(
                    """
                    SELECT *
                    FROM dbo.labMechTestStatus
                    WHERE report_test_id=?
                    ORDER BY sample_no, id
                    """,
                    [item_id],
                )
            ]
        elif judge_mode == "decarb":
            item["rows"] = [
                {
                    "sample_no": row.get("sample_no"),
                    "hv1": row.get("hv1"),
                    "hv2": row.get("hv2"),
                    "hv3": row.get("hv3"),
                    "result": row.get("result"),
                    "hv2_ok": bool(row.get("hv2_ok") or 0),
                    "hv3_ok": bool(row.get("hv3_ok") or 0),
                }
                for row in sc_query_all(
                    """
                    SELECT *
                    FROM dbo.labMechTestDecarb
                    WHERE report_test_id=?
                    ORDER BY sample_no, id
                    """,
                    [item_id],
                )
            ]
        elif judge_mode == "salt_spray":
            item["data"] = sc_query_one(
                """
                SELECT *
                FROM dbo.labMechSaltSpray
                WHERE report_test_id=?
                ORDER BY id
                """,
                [item_id],
            )
        elif judge_mode == "hydrogen":
            item["data"] = sc_query_one(
                """
                SELECT *
                FROM dbo.labMechHydrogen
                WHERE report_test_id=?
                ORDER BY id
                """,
                [item_id],
            )
            hydrogen_id = (item["data"] or {}).get("id")
            if hydrogen_id:
                item["rows"] = [
                    {
                        "sample_no": row.get("sample_no"),
                        "tighten_at": row.get("tighten_at"),
                        "remove_at": row.get("remove_at"),
                        "status": row.get("result_status"),
                        "result": "PASS" if str(row.get("result_status") or "").upper() == "OK" else "FAIL",
                    }
                    for row in sc_query_all(
                        """
                        SELECT *
                        FROM dbo.labMechHydrogenData
                        WHERE hydrogen_id=?
                        ORDER BY sample_no, id
                        """,
                        [hydrogen_id],
                    )
                ]

    report["items"] = items
    return report


def _insert_report_items_sc(report_id: int, items: List[Dict[str, Any]]):
    for item in items or []:
        judge_mode = str(item.get("judge_mode") or "").strip().lower()
        item_row = sc_query_one(
            """
            INSERT INTO dbo.labMechRptItem
            (
                report_id,
                test_code,
                test_name,
                method_code,
                unit,
                sample_count,
                spec_min,
                spec_max,
                spec_text,
                judge_mode,
                instrument_no,
                pass_count,
                fail_count,
                result,
                sort_no
            )
            OUTPUT INSERTED.id AS item_id
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                report_id,
                item.get("test_code"),
                item.get("test_name"),
                item.get("method_code"),
                item.get("unit"),
                _int_or_none(item.get("sample_count")),
                _decimal_or_none(item.get("spec_min")),
                _decimal_or_none(item.get("spec_max")),
                item.get("spec_text"),
                item.get("judge_mode"),
                item.get("instrument_no"),
                _int_or_zero(item.get("pass_count")),
                _int_or_zero(item.get("fail_count")),
                item.get("result"),
                _int_or_zero(item.get("sort_no")),
            ],
        )
        item_id = int((item_row or {}).get("item_id") or 0)
        if not item_id:
            raise RuntimeError("insert report item failed")

        rows = item.get("rows") or []
        if judge_mode == "numeric_range":
            if item.get("test_code") in ("core_hardness", "surface_hardness"):
                for row in rows:
                    sample_no = row.get("sample_no")
                    values = row.get("values") or [None]
                    if not _has_any_value(sample_no, *values, row.get("avg_value"), row.get("judge_value"), row.get("remark")):
                        continue
                    for idx, value in enumerate(values, start=1):
                        if not _has_any_value(value, row.get("avg_value"), row.get("judge_value"), row.get("remark")):
                            continue
                        sc_execute(
                            """
                            INSERT INTO dbo.labMechTestValues
                            (
                                report_test_id,
                                sample_no,
                                reading_no,
                                value_num,
                                avg_value,
                                judge_value,
                                result,
                                is_out_of_spec,
                                remark
                            )
                            VALUES (?,?,?,?,?,?,?,?,?)
                            """,
                            [
                                item_id,
                                _int_or_none(sample_no),
                                idx,
                                _decimal_or_none(value),
                                _decimal_or_none(row.get("avg_value")),
                                _decimal_or_none(row.get("judge_value")),
                                row.get("result"),
                                1 if row.get("is_out_of_spec") else 0,
                                row.get("remark"),
                            ],
                        )
            else:
                for row in rows:
                    if not _has_any_value(
                        row.get("sample_no"),
                        row.get("reading_no"),
                        row.get("value"),
                        row.get("avg_value"),
                        row.get("judge_value"),
                        row.get("remark"),
                    ):
                        continue
                    sc_execute(
                        """
                        INSERT INTO dbo.labMechTestValues
                        (
                            report_test_id,
                            sample_no,
                            reading_no,
                            value_num,
                            avg_value,
                            judge_value,
                            result,
                            is_out_of_spec,
                            remark
                        )
                        VALUES (?,?,?,?,?,?,?,?,?)
                        """,
                        [
                            item_id,
                            _int_or_none(row.get("sample_no")),
                            _int_or_none(row.get("reading_no")) or 1,
                            _decimal_or_none(row.get("value")),
                            _decimal_or_none(row.get("avg_value")),
                            _decimal_or_none(row.get("judge_value")),
                            row.get("result"),
                            1 if row.get("is_out_of_spec") else 0,
                            row.get("remark"),
                        ],
                    )
        elif judge_mode == "ok_ng":
            for row in rows:
                if not _has_any_value(row.get("sample_no"), row.get("status"), row.get("remark")):
                    continue
                sc_execute(
                    """
                    INSERT INTO dbo.labMechTestStatus
                    (
                        report_test_id,
                        sample_no,
                        result_status,
                        is_out_of_spec,
                        remark
                    )
                    VALUES (?,?,?,?,?)
                    """,
                    [
                        item_id,
                        _int_or_none(row.get("sample_no")),
                        row.get("status"),
                        1 if row.get("is_out_of_spec") else 0,
                        row.get("remark"),
                    ],
                )
        elif judge_mode == "decarb":
            for row in rows:
                if not _has_any_value(row.get("hv1"), row.get("hv2"), row.get("hv3")):
                    continue
                sc_execute(
                    """
                    INSERT INTO dbo.labMechTestDecarb
                    (
                        report_test_id,
                        sample_no,
                        hv1,
                        hv2,
                        hv3,
                        result,
                        hv2_ok,
                        hv3_ok
                    )
                    VALUES (?,?,?,?,?,?,?,?)
                    """,
                    [
                        item_id,
                        _int_or_none(row.get("sample_no")),
                        _decimal_or_none(row.get("hv1")),
                        _decimal_or_none(row.get("hv2")),
                        _decimal_or_none(row.get("hv3")),
                        row.get("result"),
                        1 if row.get("hv2_ok") else 0,
                        1 if row.get("hv3_ok") else 0,
                    ],
                )
        elif judge_mode == "salt_spray":
            data = item.get("data") or {}
            has_salt_input = any(
                [
                    _blank_to_none(data.get("spec_rust_type")),
                    _blank_to_none(data.get("spec_hours")),
                    _blank_to_none(data.get("start_at")),
                    _blank_to_none(data.get("end_at")),
                    _blank_to_none(data.get("actual_hours")),
                    _int_or_zero(data.get("no_rust_pcs")) > 0,
                    _int_or_zero(data.get("white_rust_pcs")) > 0,
                    _int_or_zero(data.get("red_rust_pcs")) > 0,
                ]
            )
            if not has_salt_input:
                continue
            sc_execute(
                """
                INSERT INTO dbo.labMechSaltSpray
                (
                    report_test_id,
                    spec_rust_type,
                    spec_hours,
                    start_at,
                    end_at,
                    actual_hours,
                    no_rust_pcs,
                    white_rust_pcs,
                    red_rust_pcs,
                    result,
                    angle_ok
                )
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                [
                    item_id,
                    data.get("spec_rust_type"),
                    _decimal_or_none(data.get("spec_hours")) or 0,
                    _date_text_or_none(data.get("start_at")),
                    _date_text_or_none(data.get("end_at")),
                    _decimal_or_none(data.get("actual_hours")),
                    _int_or_zero(data.get("no_rust_pcs")),
                    _int_or_zero(data.get("white_rust_pcs")),
                    _int_or_zero(data.get("red_rust_pcs")),
                    data.get("result"),
                    1 if data.get("angle_ok", True) else 0,
                ],
            )
        elif judge_mode == "hydrogen":
            data = item.get("data") or {}
            hydrogen_row = sc_query_one(
                """
                INSERT INTO dbo.labMechHydrogen
                (
                    report_test_id,
                    plate_thickness,
                    hole_diameter,
                    plate_hardness,
                    tighter_torque,
                    no_failures_after_hours,
                    sample_count,
                    pass_count,
                    fail_count,
                    result
                )
                OUTPUT INSERTED.id AS hydrogen_id
                VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                [
                    item_id,
                    _decimal_or_none(data.get("plate_thickness")),
                    _decimal_or_none(data.get("hole_diameter")),
                    _decimal_or_none(data.get("plate_hardness")),
                    _decimal_or_none(data.get("tighter_torque")),
                    _decimal_or_none(data.get("no_failures_after_hours")),
                    _int_or_none(data.get("sample_count")) or len(rows),
                    _int_or_zero(item.get("pass_count")),
                    _int_or_zero(item.get("fail_count")),
                    item.get("result"),
                ],
            )
            hydrogen_id = int((hydrogen_row or {}).get("hydrogen_id") or 0)
            if not hydrogen_id:
                raise RuntimeError("insert hydrogen data failed")
            for row in rows:
                if not _has_any_value(row.get("sample_no"), row.get("tighten_at"), row.get("remove_at"), row.get("status")):
                    continue
                sc_execute(
                    """
                    INSERT INTO dbo.labMechHydrogenData
                    (
                        hydrogen_id,
                        sample_no,
                        tighten_at,
                        remove_at,
                        result_status
                    )
                    VALUES (?,?,?,?,?)
                    """,
                    [
                        hydrogen_id,
                        _int_or_none(row.get("sample_no")),
                        _date_text_or_none(row.get("tighten_at")),
                        _date_text_or_none(row.get("remove_at")),
                        row.get("status"),
                    ],
                )


def _purge_report_items_sc(report_id: int):
    item_rows = sc_query_all("SELECT id FROM dbo.labMechRptItem WHERE report_id=?", [report_id])
    item_ids = [int(row.get("id") or 0) for row in item_rows if int(row.get("id") or 0) > 0]
    if not item_ids:
        return
    placeholders = ",".join("?" for _ in item_ids)
    hydrogen_rows = sc_query_all(
        f"SELECT id FROM dbo.labMechHydrogen WHERE report_test_id IN ({placeholders})",
        item_ids,
    )
    hydrogen_ids = [int(row.get("id") or 0) for row in hydrogen_rows if int(row.get("id") or 0) > 0]
    if hydrogen_ids:
        hydrogen_placeholders = ",".join("?" for _ in hydrogen_ids)
        sc_execute(f"DELETE FROM dbo.labMechHydrogenData WHERE hydrogen_id IN ({hydrogen_placeholders})", hydrogen_ids)
        sc_execute(f"DELETE FROM dbo.labMechHydrogen WHERE id IN ({hydrogen_placeholders})", hydrogen_ids)
    sc_execute(f"DELETE FROM dbo.labMechSaltSpray WHERE report_test_id IN ({placeholders})", item_ids)
    sc_execute(f"DELETE FROM dbo.labMechTestDecarb WHERE report_test_id IN ({placeholders})", item_ids)
    sc_execute(f"DELETE FROM dbo.labMechTestStatus WHERE report_test_id IN ({placeholders})", item_ids)
    sc_execute(f"DELETE FROM dbo.labMechTestValues WHERE report_test_id IN ({placeholders})", item_ids)
    sc_execute("DELETE FROM dbo.labMechRptItem WHERE report_id=?", [report_id])


def _normalize_report_no(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text in {"0", "0.0", "None", "null", "NULL"}:
        return ""
    return text


def _create_report_sc(header: Dict[str, Any], items: List[Dict[str, Any]], actor: str) -> int:
    _ensure_mech_tables_sc()
    report_no = _normalize_report_no(header.get("report_no")) or _next_report_no_sc()
    report_row = sc_query_one(
        """
        INSERT INTO dbo.labMechRptMain
        (
            report_no,
            entrust_no,
            product_name,
            spec_desc,
            lot_no,
            lot_qty,
            plating,
            material,
            manufacturer,
            standard_type,
            standard_desc,
            env_temp,
            env_humidity,
            test_date,
            complete_date,
            tester,
            reviewer,
            remarks,
            final_result,
            created_by,
            updated_by
        )
        OUTPUT INSERTED.id AS report_id
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        [
            report_no,
            header.get("entrust_no"),
            header.get("product_name"),
            header.get("spec_desc"),
            header.get("lot_no"),
            _decimal_or_none(header.get("lot_qty")),
            header.get("plating"),
            header.get("material"),
            header.get("manufacturer"),
            header.get("standard_type"),
            header.get("standard_desc"),
            _decimal_or_none(header.get("env_temp")),
            _decimal_or_none(header.get("env_humidity")),
            _date_text_or_none(header.get("test_date")),
            _date_text_or_none(header.get("complete_date")),
            header.get("tester"),
            header.get("reviewer"),
            header.get("remarks"),
            "PENDING",
            actor or None,
            actor or None,
        ],
    )
    report_id = int((report_row or {}).get("report_id") or 0)
    if not report_id:
        raise RuntimeError("create report failed")
    _insert_report_items_sc(report_id, items)
    return report_id


def _update_report_sc(report_id: int, header: Dict[str, Any], items: List[Dict[str, Any]], actor: str) -> bool:
    _ensure_mech_tables_sc()
    row = sc_query_one(
        "SELECT COUNT(1) AS cnt, MAX(report_no) AS report_no FROM dbo.labMechRptMain WHERE id=? AND ISNULL(is_deleted, 0)=0",
        [report_id],
    )
    if int((row or {}).get("cnt") or 0) <= 0:
        return False
    report_no = (
        _normalize_report_no(header.get("report_no"))
        or _normalize_report_no((row or {}).get("report_no"))
        or _next_report_no_sc()
    )
    sc_execute(
        """
        UPDATE dbo.labMechRptMain
        SET
            report_no=?,
            entrust_no=?,
            product_name=?,
            spec_desc=?,
            lot_no=?,
            lot_qty=?,
            plating=?,
            material=?,
            manufacturer=?,
            standard_type=?,
            standard_desc=?,
            env_temp=?,
            env_humidity=?,
            test_date=?,
            complete_date=?,
            tester=?,
            reviewer=?,
            remarks=?,
            updated_by=?,
            updated_at=GETDATE()
        WHERE id=?
        """,
        [
            report_no,
            header.get("entrust_no"),
            header.get("product_name"),
            header.get("spec_desc"),
            header.get("lot_no"),
            _decimal_or_none(header.get("lot_qty")),
            header.get("plating"),
            header.get("material"),
            header.get("manufacturer"),
            header.get("standard_type"),
            header.get("standard_desc"),
            _decimal_or_none(header.get("env_temp")),
            _decimal_or_none(header.get("env_humidity")),
            _date_text_or_none(header.get("test_date")),
            _date_text_or_none(header.get("complete_date")),
            header.get("tester"),
            header.get("reviewer"),
            header.get("remarks"),
            actor or None,
            report_id,
        ],
    )
    _purge_report_items_sc(report_id)
    _insert_report_items_sc(report_id, items)
    return True


def _safe_open_docx(path: str) -> Document:
    """
    對齊 lab_forms.py 的安全開檔邏輯：
    - 檢查 exists / size
    - 驗證 zip
    - copy 到 temp 避開鎖檔
    """
    if not os.path.exists(path):
        raise FileNotFoundError(path)

    size = os.path.getsize(path)
    if size < 1024:
        raise RuntimeError(f"docx file too small ({size} bytes): {path}")

    try:
        with zipfile.ZipFile(path, "r") as z:
            _ = z.namelist()
    except Exception as e:
        raise RuntimeError(f"docx is not a valid zip/package: {path} err={e}")

    tmp_dir = tempfile.mkdtemp(prefix="labmech_docx_")
    tmp_path = os.path.join(tmp_dir, os.path.basename(path))
    shutil.copy2(path, tmp_path)

    return Document(tmp_path)


def _resolve_mech_template_path(docx_name: str) -> Dict[str, Any]:
    # ✅ 預設模板：QET-01-01.docx
    if not docx_name:
        docx_name = "QET-01-01.docx"
        
    docx_name = os.path.basename(docx_name.strip())
    base = uploads_dir()
    docx_path = os.path.join(base, "templates", docx_name)
    return {
        "docx_name": docx_name,
        "base": base,
        "docx_path": docx_path,
    }


def _apply_default_run_font(run):
    """
    預設字型可依你現場格式再調。
    先對齊中文文件穩定輸出。
    """
    font_name = "DFKai-SB"
    run.font.name = font_name
    try:
        run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)
        run._element.rPr.rFonts.set(qn("w:ascii"), font_name)
        run._element.rPr.rFonts.set(qn("w:hAnsi"), font_name)
    except Exception:
        pass


def _set_cell_text(cell, text: Any, red: bool = False):
    cell.text = ""
    p = cell.paragraphs[0]
    run = p.add_run("" if text is None else str(text))
    _apply_default_run_font(run)
    if red:
        run.font.color.rgb = RGBColor(255, 0, 0)


def _replace_text_everywhere(doc: Document, mapping: Dict[str, Any]):
    """
    先做最基礎 placeholder 文字替換：
    ${report_no}, ${product_name}...
    """
    def replace_in_paragraph(p):
        full = p.text or ""
        changed = False
        for k, v in mapping.items():
            if k in full:
                full = full.replace(k, "" if v is None else str(v))
                changed = True
        if changed:
            p.clear()
            run = p.add_run(full)
            _apply_default_run_font(run)

    for p in doc.paragraphs:
        replace_in_paragraph(p)

    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    replace_in_paragraph(p)


def _fill_header_placeholders(doc: Document, report: Dict[str, Any]):
    mapping = {
        "${report_no}": report.get("report_no"),
        "${entrust_no}": report.get("entrust_no"),
        "${product_name}": report.get("product_name"),
        "${spec_desc}": report.get("spec_desc"),
        "${lot_no}": report.get("lot_no"),
        "${lot_qty}": report.get("lot_qty"),
        "${plating}": report.get("plating"),
        "${material}": report.get("material"),
        "${manufacturer}": report.get("manufacturer"),
        "${standard_type}": report.get("standard_type"),
        "${standard_desc}": report.get("standard_desc"),
        "${env_temp}": report.get("env_temp"),
        "${env_humidity}": report.get("env_humidity"),
        "${test_date}": report.get("test_date"),
        "${complete_date}": report.get("complete_date"),
        "${tester}": report.get("tester"),
        "${reviewer}": report.get("reviewer"),
        "${remarks}": report.get("remarks"),
    }
    _replace_text_everywhere(doc, mapping)


def _fetch_report_full(report_id: int) -> Dict[str, Any]:
    """
    從 DB 讀完整報告結構，供查詢 API 與匯出使用。
    """
    ensure_mech_tables()

    cn = get_db_conn()
    cur = cn.cursor()
    try:
        # 主表
        cur.execute("SELECT * FROM dbo.labMechRptMain WHERE id=? AND ISNULL(is_deleted, 0)=0", (report_id,))
        main_rows = _rows_to_dicts(cur)
        if not main_rows:
            raise RuntimeError("report not found")
        report = main_rows[0]

        # 測試項
        cur.execute(
            """
            SELECT *
            FROM dbo.labMechRptItem
            WHERE report_id=?
            ORDER BY sort_no, id
            """,
            (report_id,),
        )
        items = _rows_to_dicts(cur)

        for item in items:
            item_id = item["id"]
            judge_mode = (item.get("judge_mode") or "").strip().lower()

            item["rows"] = []
            item["data"] = None

            if judge_mode == "numeric_range":
                cur.execute(
                    """
                    SELECT *
                    FROM dbo.labMechTestValues
                    WHERE report_test_id=?
                    ORDER BY sample_no, reading_no, id
                    """,
                    (item_id,),
                )
                raw_rows = _rows_to_dicts(cur)

                # 若是硬度類（同一 sample 多筆 reading）就組成 values[]
                if item.get("test_code") in ("core_hardness", "surface_hardness"):
                    grouped: Dict[int, Dict[str, Any]] = {}
                    for r in raw_rows:
                        sn = int(r["sample_no"])
                        if sn not in grouped:
                            grouped[sn] = {
                                "sample_no": sn,
                                "values": [],
                                "avg_value": r.get("avg_value"),
                                "judge_value": r.get("judge_value"),
                                "result": r.get("result"),
                                "is_out_of_spec": bool(r.get("is_out_of_spec") or 0),
                            }
                        grouped[sn]["values"].append(r.get("value_num"))
                        # 後者覆蓋，確保帶到最新欄位
                        grouped[sn]["avg_value"] = r.get("avg_value")
                        grouped[sn]["judge_value"] = r.get("judge_value")
                        grouped[sn]["result"] = r.get("result")
                        grouped[sn]["is_out_of_spec"] = bool(r.get("is_out_of_spec") or 0)

                    item["rows"] = list(grouped.values())
                    item["rows"].sort(key=lambda x: x["sample_no"])
                else:
                    item["rows"] = [
                        {
                            "sample_no": r.get("sample_no"),
                            "reading_no": r.get("reading_no"),
                            "value": r.get("value_num"),
                            "avg_value": r.get("avg_value"),
                            "judge_value": r.get("judge_value"),
                            "result": r.get("result"),
                            "is_out_of_spec": bool(r.get("is_out_of_spec") or 0),
                            "remark": r.get("remark"),
                        }
                        for r in raw_rows
                    ]

            elif judge_mode == "ok_ng":
                cur.execute(
                    """
                    SELECT *
                    FROM dbo.labMechTestStatus
                    WHERE report_test_id=?
                    ORDER BY sample_no, id
                    """,
                    (item_id,),
                )
                item["rows"] = [
                    {
                        "sample_no": r.get("sample_no"),
                        "status": r.get("result_status"),
                        "result": "PASS" if (r.get("result_status") or "").upper() == "OK" else "FAIL",
                        "is_out_of_spec": bool(r.get("is_out_of_spec") or 0),
                        "remark": r.get("remark"),
                    }
                    for r in _rows_to_dicts(cur)
                ]

            elif judge_mode == "decarb":
                cur.execute(
                    """
                    SELECT *
                    FROM dbo.labMechTestDecarb
                    WHERE report_test_id=?
                    ORDER BY sample_no, id
                    """,
                    (item_id,),
                )
                item["rows"] = [
                    {
                        "sample_no": r.get("sample_no"),
                        "hv1": r.get("hv1"),
                        "hv2": r.get("hv2"),
                        "hv3": r.get("hv3"),
                        "result": r.get("result"),
                        "hv2_ok": bool(r.get("hv2_ok") or 0),
                        "hv3_ok": bool(r.get("hv3_ok") or 0),
                    }
                    for r in _rows_to_dicts(cur)
                ]

            elif judge_mode == "salt_spray":
                cur.execute(
                    """
                    SELECT *
                    FROM dbo.labMechSaltSpray
                    WHERE report_test_id=?
                    ORDER BY id
                    """,
                    (item_id,),
                )
                rs = _rows_to_dicts(cur)
                item["data"] = rs[0] if rs else None

            elif judge_mode == "hydrogen":
                cur.execute(
                    """
                    SELECT *
                    FROM dbo.labMechHydrogen
                    WHERE report_test_id=?
                    ORDER BY id
                    """,
                    (item_id,),
                )
                parents = _rows_to_dicts(cur)
                if parents:
                    main = parents[0]
                    hydrogen_id = main["id"]

                    cur.execute(
                        """
                        SELECT *
                        FROM dbo.labMechHydrogenData
                        WHERE hydrogen_id=?
                        ORDER BY sample_no, id
                        """,
                        (hydrogen_id,),
                    )
                    rows = _rows_to_dicts(cur)
                    item["data"] = main
                    item["rows"] = [
                        {
                            "sample_no": r.get("sample_no"),
                            "tighten_at": r.get("tighten_at"),
                            "remove_at": r.get("remove_at"),
                            "status": r.get("result_status"),
                            "result": "PASS" if (r.get("result_status") or "").upper() == "OK" else "FAIL",
                        }
                        for r in rows
                    ]

        report["items"] = items
        return report

    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            cn.close()
        except Exception:
            pass


def _build_docx_for_report(report_id: int) -> Dict[str, Any]:
    """
    第一版 DOCX 匯出：
    - 對齊 lab_forms 的 build + download 風格
    - 先做 header placeholder 取代
    - 若模板內有固定表格，可再往下補 table mapping
    """
    ensure_mech_tables()

    report = _fetch_report_full(report_id)

    # 你可以改成從 DB/設定讀模板名；第一版先固定
    template_name = os.getenv("LAB_MECH_TEMPLATE") or "lab_mech_template.docx"
    r = _resolve_mech_template_path(template_name)

    current_app.logger.error(
        "[MECH EXPORT BUILD] report_id=%s template=%r resolved_path=%r exists=%s",
        report_id,
        template_name,
        r["docx_path"],
        os.path.exists(r["docx_path"]),
    )

    if not r["docx_name"]:
        return {"ok": False, "status": 500, "msg": "template docx_name empty"}

    if not os.path.exists(r["docx_path"]):
        return {
            "ok": False,
            "status": 500,
            "msg": "template docx missing",
            "docx_name": r["docx_name"],
            "uploads_dir": r["base"],
            "expected_path": r["docx_path"],
        }

    doc = _safe_open_docx(r["docx_path"])

    # 1) header placeholder 先替換
    _fill_header_placeholders(doc, report)

    # 2) 可選：若模板有預留簡單文字區塊，也能補 summary placeholder
    items_by_code = {x.get("test_code"): x for x in report.get("items", [])}

    core = items_by_code.get("core_hardness") or {}
    decarb = items_by_code.get("decarb") or {}
    salt = items_by_code.get("salt_spray") or {}
    hydrogen = items_by_code.get("hydrogen") or {}

    extra_mapping = {
        "${core_pass_count}": core.get("pass_count"),
        "${core_fail_count}": core.get("fail_count"),
        "${core_result}": core.get("result"),
        "${decarb_pass_count}": decarb.get("pass_count"),
        "${decarb_fail_count}": decarb.get("fail_count"),
        "${decarb_result}": decarb.get("result"),
        "${salt_result}": (salt.get("data") or {}).get("result") if salt else "",
        "${hydrogen_pass_count}": hydrogen.get("pass_count"),
        "${hydrogen_fail_count}": hydrogen.get("fail_count"),
        "${hydrogen_result}": hydrogen.get("result"),
    }
    _replace_text_everywhere(doc, extra_mapping)

    # ✅ 後續第二版可在這裡補固定表格填值
    # 例如：
    # _fill_core_hardness_table(doc.tables[0], core.get("rows", []))
    # _fill_decarb_table(doc.tables[1], decarb.get("rows", []))
    # _fill_hydrogen_table(doc.tables[2], hydrogen.get("rows", []))
    #
    # 這一版先確保匯出流程、下載、記錄都穩定。

    export_id = uuid.uuid4().hex
    out_dir = os.path.join(r["base"], "exports")
    os.makedirs(out_dir, exist_ok=True)

    out_path = os.path.join(out_dir, f"{export_id}.docx")
    doc.save(out_path)

    cn = get_db_conn()
    cur = cn.cursor()
    try:
        # ✅ 對齊 lab_forms 的 myExport 紀錄方式
        if _obj_exists(cur, "dbo.myExport"):
            cur.execute(
                "INSERT INTO dbo.myExport(export_id,form_id,fmt,file_path) VALUES (?,?,?,?)",
                (export_id, f"MECH-{report_id}", "docx", out_path),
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
        try:
            cn.close()
        except Exception:
            pass

    return {
        "ok": True,
        "export_id": export_id,
        "out_path": out_path,
        "download_url": f"/ai/api/lab/mech/exports/{export_id}.docx",
    }


# =========================================================
# debug / before_request
# =========================================================
@bp.before_request
def _lab_mech_dbg_before():
    g._lab_mech_tag = uuid.uuid4().hex[:8]
    current_app.logger.info("[lab_mech %s] %s %s", g._lab_mech_tag, request.method, request.path)


@bp.get("/_dbcheck")
def dbcheck():
    cn = None
    cur = None
    try:
        cn = get_db_conn()
        cur = cn.cursor()

        cur.execute("SELECT DB_NAME(), USER_NAME(), SYSTEM_USER")
        row = cur.fetchone()

        out = {
            "ok": True,
            "conn": {"db": row[0], "db_user": row[1], "system_user": row[2]},
            "exists": {
                "dbo.labMechRptMain": _obj_exists(cur, "dbo.labMechRptMain"),
                "dbo.labMechSpec": _obj_exists(cur, "dbo.labMechSpec"),
                "dbo.labMechRptItem": _obj_exists(cur, "dbo.labMechRptItem"),
                "dbo.labMechTestValues": _obj_exists(cur, "dbo.labMechTestValues"),
                "dbo.labMechTestStatus": _obj_exists(cur, "dbo.labMechTestStatus"),
                "dbo.labMechTestDecarb": _obj_exists(cur, "dbo.labMechTestDecarb"),
                "dbo.labMechSaltSpray": _obj_exists(cur, "dbo.labMechSaltSpray"),
                "dbo.labMechHydrogen": _obj_exists(cur, "dbo.labMechHydrogen"),
                "dbo.labMechHydrogenData": _obj_exists(cur, "dbo.labMechHydrogenData"),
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


# =========================================================
# template / judge
# =========================================================
@bp.get("/template")
def get_template():
    ensure_mech_tables()
    return jsonify({
        "ok": True,
        "template": {
            "header": {
                "report_no": "",
                "entrust_no": "",
                "product_name": "",
                "spec_desc": "",
                "lot_no": "",
                "lot_qty": None,
                "plating": "",
                "material": "",
                "manufacturer": "",
                "standard_type": "",
                "standard_desc": "",
                "env_temp": None,
                "env_humidity": None,
                "test_date": "",
                "complete_date": "",
                "tester": "",
                "reviewer": "",
                "remarks": "",
            },
            "items": []
        }
    })


@bp.get("/shared-options/<key>")
def list_shared_options(key: str):
    cfg = _lab_mech_shared_cfg(key)
    if not cfg:
        return jsonify({"ok": False, "msg": "unknown key"}), 400
    try:
        _ensure_lab_mech_shared_table_sc(cfg)
        rows = sc_query_all(
            f"""
            SELECT {cfg['col']} AS value
            FROM {cfg['table']}
            WHERE NULLIF(LTRIM(RTRIM({cfg['col']})), '') IS NOT NULL
            ORDER BY {cfg['col']}
            """
        )
        data = [{"label": str(row.get("value") or "").strip(), "value": str(row.get("value") or "").strip()} for row in rows]
        data = [row for row in data if row["value"]]
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/shared-options/<key>")
def create_shared_option(key: str):
    cfg = _lab_mech_shared_cfg(key)
    if not cfg:
        return jsonify({"ok": False, "msg": "unknown key"}), 400
    payload = request.get_json(force=True) or {}
    value = str(payload.get("value") or "").strip()
    if not value:
        return jsonify({"ok": False, "msg": f"{cfg['label']}不可空白"}), 400
    try:
        _ensure_lab_mech_shared_table_sc(cfg)
        exists = sc_query_one(
            f"SELECT TOP 1 {cfg['col']} AS value FROM {cfg['table']} WHERE {cfg['col']}=?",
            [value],
        )
        if not exists:
            sc_execute(
                f"INSERT INTO {cfg['table']} ({cfg['col']}) VALUES (?)",
                [value],
            )
        return jsonify({"ok": True, "value": value})
    except Exception as e:
        return _json_err(e, 500)


@bp.put("/shared-options/<key>")
def update_shared_option(key: str):
    cfg = _lab_mech_shared_cfg(key)
    if not cfg:
        return jsonify({"ok": False, "msg": "unknown key"}), 400
    payload = request.get_json(force=True) or {}
    old_value = str(payload.get("old_value") or "").strip()
    value = str(payload.get("value") or "").strip()
    if not old_value:
        return jsonify({"ok": False, "msg": "缺少舊值"}), 400
    if not value:
        return jsonify({"ok": False, "msg": f"{cfg['label']}不可空白"}), 400
    try:
        _ensure_lab_mech_shared_table_sc(cfg)
        if old_value != value:
            duplicate = sc_query_one(
                f"SELECT TOP 1 {cfg['col']} AS value FROM {cfg['table']} WHERE {cfg['col']}=?",
                [value],
            )
            if duplicate:
                return jsonify({"ok": False, "msg": f"{cfg['label']}已存在"}), 400
        sc_execute(
            f"UPDATE {cfg['table']} SET {cfg['col']}=? WHERE {cfg['col']}=?",
            [value, old_value],
        )
        return jsonify({"ok": True, "value": value})
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/judge")
def judge_test():
    ensure_mech_tables()
    payload = request.get_json(force=True) or {}
    test_code = (payload.get("test_code") or "").strip()

    try:
        if test_code in ("core_hardness", "surface_hardness"):
            rows = []
            results = []
            for row in payload.get("rows", []):
                judged = judge_hardness(
                    row.get("values", []),
                    payload.get("spec_min"),
                    payload.get("spec_max"),
                )
                rows.append({**row, **judged})
                if judged.get("result"):
                    results.append(judged["result"])

            return jsonify(_json_safe_data({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            }))

        if test_code in ("drilling_speed", "torque", "coating_thickness", "drive_torque", "carburized_layer"):
            rows = []
            results = []
            for row in payload.get("rows", []):
                judged = judge_numeric(
                    row.get("value"),
                    payload.get("spec_min"),
                    payload.get("spec_max"),
                )
                rows.append({**row, **judged})
                if judged.get("result"):
                    results.append(judged["result"])

            return jsonify(_json_safe_data({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            }))

        if test_code in ("ductility", "drive_performance", "hydrogen"):
            rows = []
            results = []
            for row in payload.get("rows", []):
                judged = judge_ok_ng(row.get("status"))
                rows.append({**row, **judged})
                if judged.get("result"):
                    results.append(judged["result"])

            return jsonify(_json_safe_data({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            }))

        if test_code == "decarb":
            rows = []
            results = []
            for row in payload.get("rows", []):
                judged = judge_decarb(
                    row.get("hv1"),
                    row.get("hv2"),
                    row.get("hv3"),
                )
                rows.append({**row, **judged})
                if judged.get("result"):
                    results.append(judged["result"])

            return jsonify(_json_safe_data({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            }))

        if test_code == "salt_spray":
            end_at = calc_salt_end(payload.get("start_at"), payload.get("spec_hours"))
            judged = judge_salt_spray(payload.get("actual_hours"), payload.get("spec_hours"))
            return jsonify(_json_safe_data({
                "ok": True,
                "data": {
                    **payload,
                    "end_at": end_at.strftime("%Y-%m-%d %H:%M:%S") if end_at else None,
                    **judged,
                }
            }))

        return jsonify({"ok": False, "msg": f"unsupported test_code: {test_code}"}), 400

    except Exception as e:
        return _json_err(e, 500)


# =========================================================
# create / read / update reports
# =========================================================
@bp.post("/reports")
def create_report():
    data = request.get_json(force=True) or {}
    header = data.get("header") or {}
    items = data.get("items") or []
    actor = _request_actor()
    try:
        report_id = _create_report_sc(header, items, actor)
        return jsonify({"ok": True, "report_id": report_id})
    except Exception as e:
        return _json_err(e, 500)


@bp.get("/reports/<int:report_id>")
def get_report(report_id: int):
    try:
        report = _fetch_report_full_sc(report_id)
        return jsonify(_json_safe_data({"ok": True, "report": report}))
    except RuntimeError as e:
        if str(e) == "report not found":
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return _json_err(e, 500)
    except Exception as e:
        return _json_err(e, 500)


@bp.get("/reports/<int:report_id>/images")
def list_report_images(report_id: int):
    try:
        _fetch_report_full_sc(report_id)
        return jsonify({"ok": True, "images": _list_mech_images(report_id)})
    except RuntimeError as e:
        if str(e) == "report not found":
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return _json_err(e, 500)
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/reports/<int:report_id>/images")
def upload_report_images(report_id: int):
    try:
        _fetch_report_full_sc(report_id)
        files = request.files.getlist("files")
        if not files:
            return jsonify({"ok": False, "msg": "files required"}), 400
        folder = _mech_image_dir(report_id)
        saved = []
        for file in files:
            if not file:
                continue
            original = str(getattr(file, "filename", "") or "").strip()
            if not original:
                continue
            safe_name = _sanitize_filename(original)
            stem, ext = os.path.splitext(safe_name)
            final_name = safe_name
            target = os.path.join(folder, final_name)
            index = 1
            while os.path.exists(target):
                final_name = f"{stem}_{index}{ext}"
                target = os.path.join(folder, final_name)
                index += 1
            file.save(target)
            saved.append(final_name)
        return jsonify({"ok": True, "saved": saved, "images": _list_mech_images(report_id)})
    except RuntimeError as e:
        if str(e) == "report not found":
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return _json_err(e, 500)
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/reports/<int:report_id>/images/delete")
def delete_report_image(report_id: int):
    try:
        _fetch_report_full_sc(report_id)
        payload = request.get_json(force=True) or {}
        name = _sanitize_filename(payload.get("name") or "")
        if not name:
            return jsonify({"ok": False, "msg": "name required"}), 400
        path = os.path.join(_mech_image_dir(report_id), name)
        if os.path.exists(path) and os.path.isfile(path):
            os.remove(path)
        return jsonify({"ok": True, "images": _list_mech_images(report_id)})
    except RuntimeError as e:
        if str(e) == "report not found":
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return _json_err(e, 500)
    except Exception as e:
        return _json_err(e, 500)


@bp.get("/reports/<int:report_id>/images/<path:name>")
def download_report_image(report_id: int, name: str):
    try:
        _fetch_report_full_sc(report_id)
        safe_name = _sanitize_filename(name)
        path = os.path.join(_mech_image_dir(report_id), safe_name)
        if not os.path.exists(path) or not os.path.isfile(path):
            return jsonify({"ok": False, "msg": "image not found"}), 404
        return send_file(path)
    except RuntimeError as e:
        if str(e) == "report not found":
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return _json_err(e, 500)
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/upload-image")
def upload_image():
    try:
        file = request.files.get("file")
        if not file or not getattr(file, "filename", ""):
            return jsonify({"ok": False, "msg": "file missing"}), 400

        ext = os.path.splitext(str(file.filename))[1].lower()
        if ext not in {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}:
            return jsonify({"ok": False, "msg": "unsupported image type"}), 400

        stem = _sanitize_filename(os.path.splitext(str(file.filename))[0])
        final_name = f"{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}_{stem}{ext}"
        target = _safe_mech_temp_file_path(final_name)
        file.save(target)

        rel_path = final_name.replace("\\", "/")
        return jsonify(
            {
                "ok": True,
                "image": {
                    "name": file.filename,
                    "path": rel_path,
                    "url": f"/ai/api/lab/mech/files/{rel_path}",
                    "size": os.path.getsize(target),
                },
            }
        )
    except Exception as e:
        return _json_err(e, 500)


@bp.get("/files/<path:rel_path>")
def get_uploaded_image(rel_path: str):
    try:
        file_path = _safe_mech_temp_file_path(rel_path)
        if not os.path.exists(file_path) or not os.path.isfile(file_path):
            return jsonify({"ok": False, "msg": "file not found"}), 404
        return send_file(file_path)
    except Exception as e:
        return _json_err(e, 500)


@bp.get("/reports/search")
def search_reports():
    report_no = str(request.args.get("report_no") or "").strip()
    entrust_no = str(request.args.get("entrust_no") or "").strip()
    customer = str(request.args.get("customer") or "").strip().lower()
    limit = max(1, min(int(request.args.get("limit") or 100), 300))
    try:
        _ensure_mech_tables_sc()
        where = ["ISNULL(is_deleted, 0)=0"]
        params = []
        if report_no:
            where.append("report_no LIKE ?")
            params.append(f"%{report_no}%")
        if entrust_no:
            where.append("entrust_no LIKE ?")
            params.append(f"%{entrust_no}%")
        rows = sc_query_all(
            f"""
            SELECT TOP {limit}
                id,
                report_no,
                entrust_no,
                product_name,
                test_date,
                complete_date,
                final_result,
                created_by,
                updated_by
            FROM dbo.labMechRptMain
            WHERE {' AND '.join(where)}
            ORDER BY
                ISNULL(test_date, complete_date) DESC,
                id DESC
            """,
            params,
        )
        entrust_nos = sorted({
            str(row.get("entrust_no") or "").strip()
            for row in rows
            if str(row.get("entrust_no") or "").strip()
        })
        customer_map = _fetch_mech_customer_map_sc(entrust_nos)
        data = []
        for row in rows:
            entrust_no_text = str(row.get("entrust_no") or "").strip()
            item = {
                "report_id": row.get("id"),
                "report_no": str(row.get("report_no") or "").strip(),
                "entrust_no": entrust_no_text,
                "customer_name": str((customer_map.get(entrust_no_text) or {}).get("customer_name") or "").strip(),
                "product_name": str(row.get("product_name") or "").strip(),
                "test_date": _format_day_text(row.get("test_date") or row.get("complete_date")),
                "final_result": str(row.get("final_result") or "PENDING").strip() or "PENDING",
                "created_by": str(row.get("created_by") or "").strip(),
                "updated_by": str(row.get("updated_by") or "").strip(),
            }
            if customer and customer not in item["customer_name"].lower():
                continue
            data.append(item)
        return jsonify(_json_safe_data({"ok": True, "rows": data, "count": len(data)}))
    except Exception as e:
        return _json_err(e, 500)


def _fetch_mech_customer_map(cur, entrust_nos: List[str]) -> Dict[str, Dict[str, Any]]:
    cleaned = [str(x or "").strip() for x in entrust_nos if str(x or "").strip()]
    if not cleaned or not _obj_exists(cur, "dbo.myInstance") or not _has_col(cur, "dbo.myInstance", "lab_no"):
        return {}
    placeholders = ",".join("?" for _ in cleaned)
    cur.execute(
        f"""
        SELECT lab_no, values_json
        FROM dbo.myInstance
        WHERE lab_no IN ({placeholders})
        """,
        tuple(cleaned),
    )
    result: Dict[str, Dict[str, Any]] = {}
    for row in _rows_to_dicts(cur):
        lab_no = str(row.get("lab_no") or "").strip()
        values = _safe_json_loads(row.get("values_json") or "")
        result[lab_no] = {
            "customer_name": str(values.get("customer_name") or "").strip(),
        }
    return result


@bp.get("/reports/judgment/list")
def judgment_list():
    try:
        _ensure_mech_tables_sc()
        rows = sc_query_all(
            """
            SELECT
                id,
                report_no,
                entrust_no,
                product_name,
                test_date,
                final_result,
                judge_date,
                judge_reviewer
            FROM dbo.labMechRptMain
            WHERE ISNULL(is_deleted, 0)=0
            ORDER BY ISNULL(test_date, complete_date) DESC, id DESC
            """
        )
        customer_map = _fetch_mech_customer_map_sc([row.get("entrust_no") for row in rows])
        data = []
        for row in rows:
            entrust_no = str(row.get("entrust_no") or "").strip()
            meta = customer_map.get(entrust_no, {})
            data.append({
                "report_id": row.get("id"),
                "report_no": str(row.get("report_no") or "").strip(),
                "entrust_no": entrust_no,
                "customer_name": str(meta.get("customer_name") or "").strip(),
                "product_name": str(row.get("product_name") or "").strip(),
                "test_date": _format_day_text(row.get("test_date") or row.get("complete_date")),
                "final_result": str(row.get("final_result") or "PENDING").strip() or "PENDING",
                "judge_date": _format_date_text(row.get("judge_date")),
                "judge_reviewer": str(row.get("judge_reviewer") or row.get("reviewer") or "").strip(),
            })
        return jsonify(_json_safe_data({"ok": True, "rows": data, "count": len(data)}))
    except Exception as e:
        return _json_err(e, 500)


@bp.get("/reports/judgment/results")
def judgment_results():
    try:
        _ensure_mech_tables_sc()
        rows = sc_query_all(
            """
            SELECT
                id,
                report_no,
                entrust_no,
                product_name,
                test_date,
                final_result,
                judge_date,
                judge_reviewer
            FROM dbo.labMechRptMain
            WHERE ISNULL(is_deleted, 0)=0
              AND ISNULL(NULLIF(LTRIM(RTRIM(final_result)), ''), 'PENDING') <> 'PENDING'
            ORDER BY ISNULL(judge_date, test_date, complete_date) DESC, id DESC
            """
        )
        customer_map = _fetch_mech_customer_map_sc([row.get("entrust_no") for row in rows])
        data = []
        for row in rows:
            entrust_no = str(row.get("entrust_no") or "").strip()
            meta = customer_map.get(entrust_no, {})
            data.append({
                "report_id": row.get("id"),
                "report_no": str(row.get("report_no") or "").strip(),
                "entrust_no": entrust_no,
                "customer_name": str(meta.get("customer_name") or "").strip(),
                "product_name": str(row.get("product_name") or "").strip(),
                "test_date": _format_day_text(row.get("test_date") or row.get("complete_date")),
                "final_result": str(row.get("final_result") or "").strip(),
                "judge_date": _format_date_text(row.get("judge_date")),
                "judge_reviewer": str(row.get("judge_reviewer") or "").strip(),
            })
        return jsonify(_json_safe_data({"ok": True, "rows": data, "count": len(data)}))
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/reports/<int:report_id>/judgment")
def confirm_judgment(report_id: int):
    payload = request.get_json(silent=True) or {}
    final_result = str(payload.get("final_result") or "").strip().upper()
    reviewer = str(payload.get("judge_reviewer") or "").strip() or _request_actor()
    if final_result not in {"PASS", "FAIL"}:
        return jsonify({"ok": False, "msg": "final_result must be PASS or FAIL"}), 400
    try:
        _ensure_mech_tables_sc()
        updated = sc_execute(
            """
            UPDATE dbo.labMechRptMain
            SET
                final_result=?,
                judge_date=GETDATE(),
                judge_reviewer=?,
                reviewer=?,
                updated_by=?,
                updated_at=GETDATE()
            WHERE id=?
              AND ISNULL(is_deleted, 0)=0
            """,
            [final_result, reviewer, reviewer, reviewer or None, report_id],
        )
        if int(updated or 0) <= 0:
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return jsonify({"ok": True, "report_id": report_id, "final_result": final_result})
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/reports/<int:report_id>/judgment/cancel")
def cancel_judgment(report_id: int):
    actor = _request_actor()
    try:
        _ensure_mech_tables_sc()
        updated = sc_execute(
            """
            UPDATE dbo.labMechRptMain
            SET
                final_result='PENDING',
                judge_date=NULL,
                judge_reviewer=NULL,
                updated_by=?,
                updated_at=GETDATE()
            WHERE id=?
              AND ISNULL(is_deleted, 0)=0
            """,
            [actor or None, report_id],
        )
        if int(updated or 0) <= 0:
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return jsonify({"ok": True, "report_id": report_id})
    except Exception as e:
        return _json_err(e, 500)


@bp.put("/reports/<int:report_id>")
def update_report(report_id: int):
    """
    第一版更新策略：刪掉舊明細後重建。
    好處是最穩定，先跑通。
    未來若需要保留 row id 再做差異更新。
    """
    data = request.get_json(force=True) or {}
    header = data.get("header") or {}
    items = data.get("items") or []
    actor = _request_actor()
    try:
        ok = _update_report_sc(report_id, header, items, actor)
        if not ok:
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return jsonify({"ok": True, "report_id": report_id})
    except Exception as e:
        return _json_err(e, 500)


@bp.delete("/reports/<int:report_id>")
def delete_report(report_id: int):
    actor = _request_actor()
    try:
        _ensure_mech_tables_sc()
        updated = sc_execute(
            """
            UPDATE dbo.labMechRptMain
            SET
                is_deleted=1,
                deleted_at=GETDATE(),
                deleted_by=?,
                updated_by=?,
                updated_at=GETDATE()
            WHERE id=?
              AND ISNULL(is_deleted, 0)=0
            """,
            [actor or None, actor or None, report_id],
        )
        if int(updated or 0) <= 0:
            return jsonify({"ok": False, "msg": "report not found"}), 404
        return jsonify({"ok": True, "report_id": report_id})
    except Exception as e:
        return _json_err(e, 500)


@bp.post("/reports/delete")
def delete_reports():
    payload = request.get_json(silent=True) or {}
    report_ids = [
        int(x) for x in (payload.get("report_ids") or [])
        if str(x or "").strip().isdigit()
    ]
    actor = _request_actor()
    if not report_ids:
        return jsonify({"ok": False, "msg": "report_ids required"}), 400
    try:
        _ensure_mech_tables_sc()
        placeholders = ",".join("?" for _ in report_ids)
        updated = sc_execute(
            f"""
            UPDATE dbo.labMechRptMain
            SET
                is_deleted=1,
                deleted_at=GETDATE(),
                deleted_by=?,
                updated_by=?,
                updated_at=GETDATE()
            WHERE id IN ({placeholders})
              AND ISNULL(is_deleted, 0)=0
            """,
            [actor or None, actor or None, *report_ids],
        )
        return jsonify({"ok": True, "deleted": int(updated or 0)})
    except Exception as e:
        return _json_err(e, 500)


# =========================================================
# export build + download
# =========================================================
@bp.post("/reports/<int:report_id>/export-docx")
@bp.post("/reports/<int:report_id>/export-docx/")
def export_docx_build(report_id: int):
    """
    POST：產檔 + 回傳 download_url
    對齊 lab_forms.py 的作法
    """
    try:
        res = _build_docx_for_report(report_id)
        if not res.get("ok"):
            return jsonify({"ok": False, "msg": res.get("msg"), "detail": res}), int(res.get("status", 500))
        return jsonify({
            "ok": True,
            "export_id": res["export_id"],
            "download_url": res["download_url"],
        })
    except Exception as e:
        return _json_err(e, 500)


@bp.get("/exports/<export_id>.docx")
def export_docx_download(export_id: str):
    """
    GET：下載檔案
    對齊 lab_forms.py
    """
    cn = None
    cur = None
    try:
        cn = get_db_conn()
        cur = cn.cursor()

        # 先用 myExport 找
        if _obj_exists(cur, "dbo.myExport"):
            cur.execute("SELECT file_path FROM dbo.myExport WHERE export_id=?", (export_id,))
            r = cur.fetchone()
            if r:
                file_path = (r[0] or "").strip()
                if not file_path or not os.path.exists(file_path):
                    return jsonify({"ok": False, "msg": "export file missing", "file_path": file_path}), 404

                resp = send_file(file_path, as_attachment=True, download_name=f"{export_id}.docx")
                resp.headers["Cache-Control"] = "no-store"
                resp.headers["X-Content-Type-Options"] = "nosniff"
                return resp

        return jsonify({"ok": False, "msg": "export not found"}), 404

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
