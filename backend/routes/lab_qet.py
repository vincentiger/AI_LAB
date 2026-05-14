from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
import zipfile
import math
import re
from copy import deepcopy
from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, request, jsonify, current_app, send_file
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.table import _Cell
from utils.sqlclient_bridge import query_all as sc_query_all, query_one as sc_query_one, execute as sc_execute
from routes import realtime as rt_realtime

from path_config import UPLOADS_DIR

bp = Blueprint("lab_qet_api", __name__, url_prefix="/ai/api/lab/qet")


# -------------------------------------------------
# DB Connection
# -------------------------------------------------
def get_db_conn():
    return current_app.config["GET_DB_CONN"]()


def _next_qet_form_no(cur) -> str:
    try:
        cur.execute("""
            DECLARE @x varchar(30);
            EXEC dbo.sp_lab_qet_next_no @x OUTPUT;
            SELECT @x;
        """)
        row = cur.fetchone()
        form_no = str(row[0] or "").strip() if row else ""
        if form_no:
            return form_no
    except Exception:
        current_app.logger.warning("[lab_qet] sp_lab_qet_next_no unavailable; using fallback numbering", exc_info=True)

    ymd = datetime.now().strftime("%Y%m%d")
    prefix = f"QET{ymd}-"

    try:
        cur.execute("SELECT OBJECT_ID(N'dbo.lab_running_no', N'U')")
        exists_row = cur.fetchone()
        if exists_row and exists_row[0]:
            cur.execute(
                """
                UPDATE dbo.lab_running_no
                   SET current_no = current_no + 1
                 WHERE code_key = ?
                   AND ymd = ?
                """,
                ("QET", ymd),
            )
            if int(getattr(cur, "rowcount", 0) or 0) == 0:
                cur.execute("DELETE FROM dbo.lab_running_no WHERE code_key = ?", ("QET",))
                cur.execute(
                    "INSERT INTO dbo.lab_running_no(code_key, ymd, current_no) VALUES (?, ?, ?)",
                    ("QET", ymd, 1),
                )
                return f"{prefix}001"

            cur.execute(
                "SELECT current_no FROM dbo.lab_running_no WHERE code_key = ? AND ymd = ?",
                ("QET", ymd),
            )
            row = cur.fetchone()
            seq = int((row[0] if row else 1) or 1)
            return f"{prefix}{seq:03d}"
    except Exception:
        current_app.logger.warning("[lab_qet] lab_running_no fallback unavailable; using max(form_no)", exc_info=True)

    cur.execute(
        """
        SELECT MAX(form_no)
        FROM dbo.lab_qet_form
        WHERE form_no LIKE ?
        """,
        (prefix + "%",),
    )
    row = cur.fetchone()
    max_no = str((row[0] if row else "") or "").strip()
    seq = 0
    match = re.search(r"-(\d+)$", max_no)
    if match:
        seq = int(match.group(1) or 0)
    return f"{prefix}{seq + 1:03d}"


def _json_safe_value(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return value


def _json_safe_data(value):
    if isinstance(value, dict):
        return {k: _json_safe_data(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe_data(v) for v in value]
    return _json_safe_value(value)


def rows_to_dicts(cur):
    cols = [c[0] for c in cur.description]
    rows = []
    for raw_row in cur.fetchall():
        row = {}
        for idx, col in enumerate(cols):
            row[col] = _json_safe_value(raw_row[idx])
        rows.append(row)
    return rows


def uploads_dir() -> str:
    base = UPLOADS_DIR
    os.makedirs(base, exist_ok=True)
    for sub in ("templates", "instances", "exports"):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    return base


def _obj_id(cur, name: str):
    cur.execute("SELECT OBJECT_ID(?, 'U')", (name,))
    row = cur.fetchone()
    return row[0] if row else None


def _obj_exists(cur, name: str) -> bool:
    return bool(_obj_id(cur, name))


def _has_col(cur, table_name: str, col_name: str) -> bool:
    cur.execute(
        """
        SELECT 1
        FROM sys.columns
        WHERE object_id = OBJECT_ID(?)
          AND name = ?
        """,
        (table_name, col_name),
    )
    return cur.fetchone() is not None


def _ensure_judgment_columns(cur):
    if _obj_exists(cur, "dbo.lab_qet_form"):
        if not _has_col(cur, "dbo.lab_qet_form", "judge_date"):
            cur.execute("ALTER TABLE dbo.lab_qet_form ADD judge_date datetime NULL")
        if not _has_col(cur, "dbo.lab_qet_form", "judge_reviewer"):
            cur.execute("ALTER TABLE dbo.lab_qet_form ADD judge_reviewer nvarchar(100) NULL")
        if not _has_col(cur, "dbo.lab_qet_form", "is_deleted"):
            cur.execute("ALTER TABLE dbo.lab_qet_form ADD is_deleted bit NOT NULL CONSTRAINT DF_lab_qet_form_is_deleted DEFAULT(0)")
        if not _has_col(cur, "dbo.lab_qet_form", "deleted_at"):
            cur.execute("ALTER TABLE dbo.lab_qet_form ADD deleted_at datetime NULL")
        if not _has_col(cur, "dbo.lab_qet_form", "deleted_by"):
            cur.execute("ALTER TABLE dbo.lab_qet_form ADD deleted_by nvarchar(100) NULL")
        if not _has_col(cur, "dbo.lab_qet_form", "created_by"):
            cur.execute("ALTER TABLE dbo.lab_qet_form ADD created_by nvarchar(100) NULL")
        if not _has_col(cur, "dbo.lab_qet_form", "updated_by"):
            cur.execute("ALTER TABLE dbo.lab_qet_form ADD updated_by nvarchar(100) NULL")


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
                session = (rt_realtime.sessions.get(sid) or {})
                user = (session.get("user") or {})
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


def _blank_to_none(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _decimal_or_none(value):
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
    except (InvalidOperation, ValueError, TypeError):
        return None


def _int_or_none(value):
    raw = _blank_to_none(value)
    if raw is None:
        return None
    try:
        return int(Decimal(str(raw).replace(",", "")))
    except Exception:
        return None


def _date_text_or_none(value):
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


def _qet_form_select_sql(cur) -> str:
    has_judge_date = _has_col(cur, "dbo.lab_qet_form", "judge_date")
    has_judge_reviewer = _has_col(cur, "dbo.lab_qet_form", "judge_reviewer")
    has_is_deleted = _has_col(cur, "dbo.lab_qet_form", "is_deleted")
    has_created_by = _has_col(cur, "dbo.lab_qet_form", "created_by")
    has_updated_by = _has_col(cur, "dbo.lab_qet_form", "updated_by")
    has_deleted_by = _has_col(cur, "dbo.lab_qet_form", "deleted_by")
    has_deleted_at = _has_col(cur, "dbo.lab_qet_form", "deleted_at")
    judge_date_sql = "judge_date" if has_judge_date else "CAST(NULL AS datetime) AS judge_date"
    judge_reviewer_sql = "judge_reviewer" if has_judge_reviewer else "CAST(NULL AS nvarchar(100)) AS judge_reviewer"
    is_deleted_sql = "ISNULL(is_deleted, 0) AS is_deleted" if has_is_deleted else "CAST(0 AS bit) AS is_deleted"
    created_by_sql = "created_by" if has_created_by else "CAST(NULL AS nvarchar(100)) AS created_by"
    updated_by_sql = "updated_by" if has_updated_by else "CAST(NULL AS nvarchar(100)) AS updated_by"
    deleted_by_sql = "deleted_by" if has_deleted_by else "CAST(NULL AS nvarchar(100)) AS deleted_by"
    deleted_at_sql = "deleted_at" if has_deleted_at else "CAST(NULL AS datetime) AS deleted_at"
    return f"""
        SELECT
            form_id,
            form_no,
            entrust_no,
            product_name,
            filled_date,
            final_result,
            reviewer,
            {judge_date_sql},
            {judge_reviewer_sql},
            {is_deleted_sql},
            {created_by_sql},
            {updated_by_sql},
            {deleted_by_sql},
            {deleted_at_sql}
        FROM dbo.lab_qet_form
    """


def _fetch_entrust_meta_map(cur, entrust_nos: list[str]) -> dict[str, dict]:
    cleaned = [str(x or "").strip() for x in entrust_nos if str(x or "").strip()]
    if not cleaned or not _obj_exists(cur, "dbo.myInstance") or not _has_col(cur, "dbo.myInstance", "lab_no"):
        return {}

    placeholders = ",".join(["?"] * len(cleaned))
    cur.execute(
        f"""
        SELECT lab_no, values_json
        FROM dbo.myInstance
        WHERE lab_no IN ({placeholders})
        """,
        tuple(cleaned),
    )
    rows = rows_to_dicts(cur)
    result = {}
    for row in rows:
        lab_no = str(row.get("lab_no") or "").strip()
        if not lab_no or lab_no in result:
            continue
        values = _safe_json_loads(row.get("values_json") or "")
        result[lab_no] = {
            "customer_name": str(values.get("customer_name") or "").strip(),
            "sample_desc": str(values.get("sample_desc") or "").strip(),
            "filled_date": str(values.get("filled_date") or "").strip(),
        }
    return result


def _format_judgment_row(row: dict, entrust_meta: dict[str, dict]) -> dict:
    entrust_no = str(row.get("entrust_no") or "").strip()
    meta = entrust_meta.get(entrust_no, {})
    judge_reviewer = str(row.get("judge_reviewer") or "").strip()
    fallback_reviewer = str(row.get("reviewer") or "").strip()
    return {
        "form_id": str(row.get("form_id") or "").strip(),
        "form_no": str(row.get("form_no") or "").strip(),
        "entrust_no": entrust_no,
        "customer_name": str(meta.get("customer_name") or "").strip(),
        "product_name": _first_non_empty(row.get("product_name"), meta.get("sample_desc")),
        "filled_date": _format_date_text(row.get("filled_date") or meta.get("filled_date")),
        "final_result": str(row.get("final_result") or "").strip(),
        "judge_date": _format_date_text(row.get("judge_date")),
        "judge_reviewer": judge_reviewer or fallback_reviewer,
    }


def _format_manage_row(row: dict, entrust_meta: dict[str, dict]) -> dict:
    entrust_no = str(row.get("entrust_no") or "").strip()
    meta = entrust_meta.get(entrust_no, {})
    return {
        "form_id": str(row.get("form_id") or "").strip(),
        "form_no": str(row.get("form_no") or "").strip(),
        "entrust_no": entrust_no,
        "customer_name": str(meta.get("customer_name") or "").strip(),
        "product_name": _first_non_empty(row.get("product_name"), meta.get("sample_desc")),
        "filled_date": _format_date_text(row.get("filled_date") or meta.get("filled_date")),
        "final_result": str(row.get("final_result") or "").strip(),
        "reviewer": str(row.get("reviewer") or "").strip(),
        "created_by": str(row.get("created_by") or "").strip(),
        "updated_by": str(row.get("updated_by") or "").strip(),
    }


def _sc_obj_exists(name: str) -> bool:
    row = sc_query_one("SELECT OBJECT_ID(?, 'U') AS obj_id", [name])
    return bool((row or {}).get("obj_id"))


def _sc_has_col(table_name: str, col_name: str) -> bool:
    row = sc_query_one(
        """
        SELECT 1 AS ok
        FROM sys.columns
        WHERE object_id = OBJECT_ID(?)
          AND name = ?
        """,
        [table_name, col_name],
    )
    return bool(row)


def _ensure_judgment_columns_sc():
    if _sc_obj_exists("dbo.lab_qet_form"):
        if not _sc_has_col("dbo.lab_qet_form", "judge_date"):
            sc_execute("ALTER TABLE dbo.lab_qet_form ADD judge_date datetime NULL")
        if not _sc_has_col("dbo.lab_qet_form", "judge_reviewer"):
            sc_execute("ALTER TABLE dbo.lab_qet_form ADD judge_reviewer nvarchar(100) NULL")
        if not _sc_has_col("dbo.lab_qet_form", "is_deleted"):
            sc_execute("ALTER TABLE dbo.lab_qet_form ADD is_deleted bit NOT NULL CONSTRAINT DF_lab_qet_form_is_deleted DEFAULT(0)")
        if not _sc_has_col("dbo.lab_qet_form", "deleted_at"):
            sc_execute("ALTER TABLE dbo.lab_qet_form ADD deleted_at datetime NULL")
        if not _sc_has_col("dbo.lab_qet_form", "deleted_by"):
            sc_execute("ALTER TABLE dbo.lab_qet_form ADD deleted_by nvarchar(100) NULL")
        if not _sc_has_col("dbo.lab_qet_form", "created_by"):
            sc_execute("ALTER TABLE dbo.lab_qet_form ADD created_by nvarchar(100) NULL")
        if not _sc_has_col("dbo.lab_qet_form", "updated_by"):
            sc_execute("ALTER TABLE dbo.lab_qet_form ADD updated_by nvarchar(100) NULL")


def _qet_form_select_sql_sc() -> str:
    has_judge_date = _sc_has_col("dbo.lab_qet_form", "judge_date")
    has_judge_reviewer = _sc_has_col("dbo.lab_qet_form", "judge_reviewer")
    has_is_deleted = _sc_has_col("dbo.lab_qet_form", "is_deleted")
    has_created_by = _sc_has_col("dbo.lab_qet_form", "created_by")
    has_updated_by = _sc_has_col("dbo.lab_qet_form", "updated_by")
    has_deleted_by = _sc_has_col("dbo.lab_qet_form", "deleted_by")
    has_deleted_at = _sc_has_col("dbo.lab_qet_form", "deleted_at")
    judge_date_sql = "judge_date" if has_judge_date else "CAST(NULL AS datetime) AS judge_date"
    judge_reviewer_sql = "judge_reviewer" if has_judge_reviewer else "CAST(NULL AS nvarchar(100)) AS judge_reviewer"
    is_deleted_sql = "ISNULL(is_deleted, 0) AS is_deleted" if has_is_deleted else "CAST(0 AS bit) AS is_deleted"
    created_by_sql = "created_by" if has_created_by else "CAST(NULL AS nvarchar(100)) AS created_by"
    updated_by_sql = "updated_by" if has_updated_by else "CAST(NULL AS nvarchar(100)) AS updated_by"
    deleted_by_sql = "deleted_by" if has_deleted_by else "CAST(NULL AS nvarchar(100)) AS deleted_by"
    deleted_at_sql = "deleted_at" if has_deleted_at else "CAST(NULL AS datetime) AS deleted_at"
    return f"""
        SELECT
            form_id,
            form_no,
            entrust_no,
            product_name,
            filled_date,
            final_result,
            reviewer,
            {judge_date_sql},
            {judge_reviewer_sql},
            {is_deleted_sql},
            {created_by_sql},
            {updated_by_sql},
            {deleted_by_sql},
            {deleted_at_sql}
        FROM dbo.lab_qet_form
    """


def _fetch_entrust_meta_map_sc(entrust_nos: list[str]) -> dict[str, dict]:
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
    result = {}
    chunk_size = 900
    for idx in range(0, len(cleaned), chunk_size):
        chunk = cleaned[idx: idx + chunk_size]
        placeholders = ",".join(["?"] * len(chunk))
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
                "sample_desc": str(values.get("sample_desc") or "").strip(),
                "filled_date": str(values.get("filled_date") or "").strip(),
            }
    return result


def _safe_open_docx(path: str) -> Document:
    if not os.path.exists(path):
        raise FileNotFoundError(path)

    size = os.path.getsize(path)
    if size < 1024:
        raise RuntimeError(f"docx file too small ({size} bytes): {path}")

    try:
        with zipfile.ZipFile(path, "r") as zf:
            _ = zf.namelist()
    except Exception as e:
        raise RuntimeError(f"docx is not a valid zip/package: {path} err={e}")

    tmp_dir = tempfile.mkdtemp(prefix="lab_qet_docx_")
    tmp_path = os.path.join(tmp_dir, os.path.basename(path))
    shutil.copy2(path, tmp_path)
    return Document(tmp_path)


def _resolve_qet_template_path(docx_name: str) -> dict:
    docx_name = os.path.basename((docx_name or "QET-15-01.docx").strip())
    base = uploads_dir()
    docx_path = os.path.join(base, "templates", docx_name)
    return {
        "docx_name": docx_name,
        "base": base,
        "docx_path": docx_path,
    }


def _set_cell_text(cell, text):
    text = "" if text is None else str(text)

    if not cell.paragraphs:
        cell.text = ""

    paragraphs = cell.paragraphs
    if not paragraphs:
        cell.text = text
        return

    first_para = paragraphs[0]
    first_run = first_para.runs[0] if first_para.runs else None
    template_style = first_run.style if first_run is not None else None
    template_font = first_run.font if first_run is not None else None

    for para in paragraphs:
        for run in para.runs:
            run.text = ""

    lines = text.splitlines() or [""]
    target_para = first_para

    for idx, line in enumerate(lines):
        if idx > 0:
            target_para = cell.add_paragraph()
        run = target_para.runs[0] if target_para.runs else target_para.add_run()
        if template_style is not None:
            run.style = template_style
        try:
            run.font.size = template_font.size if template_font is not None and template_font.size is not None else Pt(12)
            if template_font is not None:
                run.font.name = template_font.name
                run.font.bold = template_font.bold
                run.font.italic = template_font.italic
                run.font.underline = template_font.underline
        except Exception:
            pass
        run.text = line

    for para in cell.paragraphs[len(lines):]:
        for run in para.runs:
            run.text = ""


def _box(selected: bool) -> str:
    return "■" if selected else "□"


def _is_pass(value) -> bool:
    return str(value or "").strip().upper() == "PASS"


def _first_non_empty(*values):
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _format_date_text(value) -> str:
    text = str(value or "").strip()
    if text.startswith("/Date("):
        m = re.search(r"/Date\((\-?\d+)", text)
        if m:
            try:
                return datetime.fromtimestamp(int(m.group(1)) / 1000).strftime("%Y-%m-%d")
            except Exception:
                pass
    return text[:10] if text else ""


def _format_qty(value) -> str:
    if value is None or value == "":
        return ""
    try:
        number = float(value)
        if number.is_integer():
            return str(int(number))
        return str(number)
    except Exception:
        return str(value)


def _build_measurement_summary(item: dict) -> str:
    values = []
    for value in item.get("measurements", []) or []:
        text = str(value or "").strip()
        if text:
            values.append(text)
    return ", ".join(values[:30])


def _delete_table_row(table, row_idx: int):
    row = table.rows[row_idx]
    table._tbl.remove(row._tr)


def _clear_row_text(row):
    for cell in row.cells:
        cell.text = ""


def _measurement_values(item: dict) -> list[str]:
    values = []
    for value in item.get("measurements", []) or []:
        text = str(value or "").strip()
        if text:
            values.append(text)
    return values


def _fill_measurement_cells(table, start_row_idx: int, values: list[str], rows: int = 2, cells_per_row: int = 10):
    total_slots = rows * cells_per_row
    values = list(values[:total_slots])

    def actual_cells(row):
        tcs = row._tr.findall(qn("w:tc"))
        return [_Cell(tc, row._parent) for tc in tcs]

    for row_offset in range(rows):
        row_idx = start_row_idx + row_offset
        if row_idx >= len(table.rows):
            break
        row = table.rows[row_idx]
        usable_cells = actual_cells(row)[1:1 + cells_per_row]
        for cell in usable_cells:
            _set_cell_text(cell, "")

    for idx, value in enumerate(values):
        row_offset = idx // cells_per_row
        cell_offset = idx % cells_per_row
        row_idx = start_row_idx + row_offset
        if row_idx >= len(table.rows):
            break
        row = table.rows[row_idx]
        usable_cells = actual_cells(row)[1:1 + cells_per_row]
        if cell_offset < len(usable_cells):
            _set_cell_text(usable_cells[cell_offset], value)


def _fill_qet_docx(doc: Document, form: dict):
    header = form.get("header", {})
    items = form.get("items", [])
    table = doc.tables[0]
    page1_slot_rows = [10, 13, 16, 19, 22, 25]
    page1_footer_row = 28
    page1_trim_rows = [28, 29, 30]
    for row_idx in reversed(page1_trim_rows):
        if row_idx < len(table.rows):
            _delete_table_row(table, row_idx)

    extra_page_start = 29
    extra_trim_offsets = [31, 32, 33]
    for offset in reversed(extra_trim_offsets):
        row_idx = extra_page_start + offset
        if row_idx < len(table.rows):
            _delete_table_row(table, row_idx)

    extra_page_footer_offset = 34
    extra_slot_offsets = [1, 4, 7, 10, 13, 16, 19, 22, 25, 28]
    extra_block_rows = list(range(extra_page_start, extra_page_start + 35))

    def set_page_header(row_idx: int, page_no: int, total_pages: int, with_unit: bool):
        if not table.rows:
            return
        row_idx = max(0, min(row_idx, len(table.rows) - 1))
        if with_unit:
            size_unit = str(header.get("size_unit") or "mm").strip().lower()
            text = (
                f"尺寸單位：{_box(size_unit == 'mm')} mm {_box(size_unit == 'inch')} Inch"
                f"      委託編號：{header.get('entrust_no') or ''}"
                f"      頁次：第 {page_no} 頁，共 {total_pages} 頁"
            )
        else:
            text = f"  委託編號：{header.get('entrust_no') or ''}                                                       頁次：第 {page_no} 頁，共 {total_pages} 頁"
        _set_cell_text(table.rows[row_idx].cells[0], text)

    def set_footer(row_idx: int):
        if not table.rows:
            return
        row_idx = max(0, min(row_idx, len(table.rows) - 1))
        final_pass = _is_pass(header.get("final_result"))
        footer_text = (
            f"判  定：{_box(final_pass)} 合格   {_box(not final_pass)} 不合格    "
            f"測試者：{header.get('tester') or ''}                  "
            f"審查者：{header.get('reviewer') or ''}"
        )
        _set_cell_text(table.rows[row_idx].cells[0], footer_text)

    export_items = []
    appearance_item = None
    for item in items:
        name = str(item.get("item_name") or "").strip()
        if appearance_item is None and ("外觀" in name or "目視" in name):
            appearance_item = item
        else:
            export_items.append(item)

    extra_item_count = max(0, len(export_items) - len(page1_slot_rows))
    extra_pages = math.ceil(extra_item_count / 10) if extra_item_count else 0
    total_pages = 1 + extra_pages

    if total_pages == 1:
        for row_idx in reversed(extra_block_rows):
            _delete_table_row(table, row_idx)
    elif total_pages > 2:
        block_template = [deepcopy(table.rows[i]._tr) for i in extra_block_rows]
        for _ in range(total_pages - 2):
            for tr in block_template:
                table._tbl.append(deepcopy(tr))

    set_page_header(1, 1, total_pages, True)

    _set_cell_text(table.rows[2].cells[9], f"{_box(bool(str(header.get('drawing_no') or '').strip()))}圖號：{header.get('drawing_no') or ''}")

    _set_cell_text(table.rows[3].cells[9], f"{_box(bool(str(header.get('regulation') or '').strip()))}法規：{header.get('regulation') or ''}")

    _set_cell_text(table.rows[5].cells[2], header.get("plating_type"))
    _set_cell_text(table.rows[5].cells[9], header.get("lot_no"))
    _set_cell_text(table.rows[5].cells[14], _format_qty(header.get("lot_qty")))
    _set_cell_text(table.rows[4].cells[2], header.get("specification"))
    _set_cell_text(table.rows[2].cells[2], header.get("product_name"))

    env_text = f"溫度：{_format_qty(header.get('env_temp'))} ℃ ； 相對溼度：{_format_qty(header.get('env_humidity'))} ％"
    _set_cell_text(table.rows[6].cells[2], env_text)
    _set_cell_text(table.rows[6].cells[9], header.get("material"))
    _set_cell_text(table.rows[6].cells[14], _format_date_text(header.get("test_date")))

    sampling_text = header.get("sampling_plan") or "□無"
    _set_cell_text(table.rows[7].cells[2], sampling_text)
    _set_cell_text(table.rows[7].cells[9], header.get("manufacturer"))
    _set_cell_text(table.rows[7].cells[14], _format_date_text(header.get("completed_date")))

    if appearance_item:
        appearance_text = (
            f"依據標準：{appearance_item.get('std_value') or '□目視'}\n"
            f"檢驗數：{_format_qty(appearance_item.get('inspect_qty'))} PCS "
            f"檢驗結果：{_box(_is_pass(appearance_item.get('result')))}合格  "
            f"{_box(not _is_pass(appearance_item.get('result')))}不合格"
        )
        _set_cell_text(table.rows[8].cells[1], appearance_text)

    page_slot_groups = [page1_slot_rows]
    for page_idx in range(extra_pages):
        block_start = extra_page_start + (page_idx * len(extra_block_rows))
        set_page_header(block_start, page_idx + 2, total_pages, False)
        set_footer(block_start + extra_page_footer_offset)
        page_slot_groups.append([block_start + offset for offset in extra_slot_offsets])

    set_footer(page1_footer_row)

    all_slot_rows = [row_no for group in page_slot_groups for row_no in group]
    for row_no in all_slot_rows:
        for offset in (0, 1, 2):
            if row_no + offset < len(table.rows):
                _clear_row_text(table.rows[row_no + offset])

    item_index = 0
    for slot_rows in page_slot_groups:
        for row_no in slot_rows:
            if item_index >= len(export_items):
                continue

            item = export_items[item_index]
            item_index += 1

            row = table.rows[row_no]
            _set_cell_text(row.cells[0], item.get("item_name"))

            detail_text = (
                f"標準值：{item.get('std_value') or ''}    "
                f"實測值：{item.get('actual_value') or ''}    "
                f"量具／編號：{item.get('gauge_no') or ''}    "
                f"檢驗數：{_format_qty(item.get('inspect_qty'))} PCS"
            )
            if str(item.get("remark") or "").strip():
                detail_text += f"\n備註：{item.get('remark')}"
            _set_cell_text(row.cells[1], detail_text)

            measure_values = _measurement_values(item)
            _fill_measurement_cells(table, row_no + 1, measure_values, rows=2, cells_per_row=10)


def _fetch_form_full(form_id):
    conn = get_db_conn()
    cur = conn.cursor()
    try:
        _ensure_judgment_columns(cur)
        cur.execute("""
        SELECT *
        FROM dbo.lab_qet_form
        WHERE form_id=?
          AND ISNULL(is_deleted, 0)=0
        """, form_id)

        header = cur.fetchone()
        if not header:
            return None

        cols = [c[0] for c in cur.description]
        header = dict(zip(cols, header))

        cur.execute("""
        SELECT *
        FROM dbo.lab_qet_item
        WHERE form_id=?
        ORDER BY seq_no
        """, form_id)
        items = rows_to_dicts(cur)

        for item in items:
            cur.execute("""
            SELECT measure_no, measure_value
            FROM dbo.lab_qet_measure
            WHERE item_id=?
            ORDER BY measure_no
            """, item["id"])
            measurements = rows_to_dicts(cur)
            item["measurements"] = [row["measure_value"] for row in measurements]

        return {
            "form_id": form_id,
            "header": header,
            "items": items,
        }
    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def _build_qet_docx(form_id):
    form = _fetch_form_full(form_id)
    if not form:
        return {"ok": False, "status": 404, "msg": "form not found"}

    template_name = os.getenv("LAB_QET_TEMPLATE") or "QET-15-01.docx"
    resolved = _resolve_qet_template_path(template_name)

    if not os.path.exists(resolved["docx_path"]):
        return {
            "ok": False,
            "status": 500,
            "msg": "template docx missing",
            "expected_path": resolved["docx_path"],
            "uploads_dir": resolved["base"],
            "docx_name": resolved["docx_name"],
        }

    doc = _safe_open_docx(resolved["docx_path"])
    _fill_qet_docx(doc, form)

    export_id = uuid.uuid4().hex
    out_dir = os.path.join(resolved["base"], "exports")
    os.makedirs(out_dir, exist_ok=True)

    file_stem = str(form["header"].get("form_no") or "QET-15-01").strip() or "QET-15-01"
    out_path = os.path.join(out_dir, f"{export_id}.docx")
    doc.save(out_path)

    try:
        conn = get_db_conn()
        cur = conn.cursor()
        try:
            if _obj_exists(cur, "dbo.myExport"):
                cur.execute(
                    "INSERT INTO dbo.myExport(export_id,form_id,fmt,file_path) VALUES (?,?,?,?)",
                    (export_id, form_id, "docx", out_path),
                )
                try:
                    conn.commit()
                except Exception:
                    pass
        finally:
            try:
                cur.close()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
    except Exception:
        try:
            current_app.logger.warning("[lab_qet] skip myExport logging for docx export", exc_info=True)
        except Exception:
            pass

    return {
        "ok": True,
        "export_id": export_id,
        "out_path": out_path,
        "download_name": f"{file_stem}.docx",
    }


# -------------------------------------------------
# Create Form
# POST /ai/api/lab/qet/forms
# -------------------------------------------------
@bp.post("/forms")
def create_form():

    data = request.get_json(force=True) or {}
    header = data.get("header", {})
    items = data.get("items", [])
    actor = _request_actor()

    conn = get_db_conn()
    cur = conn.cursor()
    _ensure_judgment_columns(cur)

    # 取得流水號
    form_no = _next_qet_form_no(cur)

    form_id = str(uuid.uuid4())

    # -------------------------------------------------
    # Insert form
    # -------------------------------------------------
    cur.execute("""
    INSERT INTO dbo.lab_qet_form(
        form_id,
        form_no,
        entrust_no,
        product_name,
        specification,
        plating_type,
        dimension_standard,
        drawing_no,
        regulation,
        lot_no,
        lot_qty,
        material,
        manufacturer,
        size_unit,
        env_temp,
        env_humidity,
        sampling_plan,
        test_date,
        completed_date,
        filled_date,
        tester,
        reviewer,
        final_result,
        remarks
    )
    VALUES(
        ?,?,?,?,?,?,?,?,?,?,
        ?,?,?,?,?,?,?,?,?,?,
        ?,?,?,?
    )
    """,
    form_id,
    form_no,
    header.get("entrust_no"),
    header.get("product_name"),
    header.get("specification"),
    header.get("plating_type"),
    header.get("dimension_standard"),
    header.get("drawing_no"),
    header.get("regulation"),
    header.get("lot_no"),
    _decimal_or_none(header.get("lot_qty")),
    header.get("material"),
    header.get("manufacturer"),
    header.get("size_unit"),
    _decimal_or_none(header.get("env_temp")),
    _decimal_or_none(header.get("env_humidity")),
    header.get("sampling_plan"),
    _date_text_or_none(header.get("test_date")),
    _date_text_or_none(header.get("completed_date")),
    _date_text_or_none(header.get("filled_date")),
    header.get("tester"),
    "",
    "PENDING",
    header.get("remarks")
    )

    if actor:
        cur.execute(
            """
            UPDATE dbo.lab_qet_form
            SET created_by=?, updated_by=?
            WHERE form_id=?
            """,
            actor,
            actor,
            form_id,
        )

    # -------------------------------------------------
    # Insert items
    # -------------------------------------------------
    for item in items:

        cur.execute("""
        INSERT INTO dbo.lab_qet_item(
            form_id,
            seq_no,
            item_name,
            std_value,
            actual_value,
            gauge_no,
            inspect_qty,
            result,
            remark
        )
        OUTPUT INSERTED.id
        VALUES (?,?,?,?,?,?,?,?,?)
        """,
        form_id,
        item.get("seq_no"),
        item.get("item_name"),
        item.get("std_value"),
        item.get("actual_value"),
        item.get("gauge_no"),
        _int_or_none(item.get("inspect_qty")),
        item.get("result"),
        item.get("remark")
        )

        item_id = cur.fetchone()[0]

        measurements = item.get("measurements", [])

        for idx, v in enumerate(measurements, start=1):

            cur.execute("""
            INSERT INTO dbo.lab_qet_measure(
                form_id,
                item_id,
                measure_no,
                measure_value
            )
            VALUES (?,?,?,?)
            """,
            form_id,
            item_id,
            idx,
            _decimal_or_none(v)
            )

    conn.commit()

    return jsonify({
        "ok": True,
        "form_id": form_id,
        "form_no": form_no
    })


# -------------------------------------------------
# Get Form
# GET /ai/api/lab/qet/forms/<form_id>
# -------------------------------------------------
@bp.get("/forms/<form_id>")
def get_form(form_id):

    conn = get_db_conn()
    cur = conn.cursor()
    _ensure_judgment_columns(cur)

    cur.execute("""
    SELECT *
    FROM dbo.lab_qet_form
    WHERE form_id=?
      AND ISNULL(is_deleted, 0)=0
    """, form_id)

    header = cur.fetchone()

    if not header:
        return jsonify({"ok": False, "msg": "form not found"}), 404

    cols = [c[0] for c in cur.description]
    header = {col: _json_safe_value(header[idx]) for idx, col in enumerate(cols)}

    # items
    cur.execute("""
    SELECT *
    FROM dbo.lab_qet_item
    WHERE form_id=?
    ORDER BY seq_no
    """, form_id)

    items = rows_to_dicts(cur)

    for item in items:

        cur.execute("""
        SELECT measure_no, measure_value
        FROM dbo.lab_qet_measure
        WHERE item_id=?
        ORDER BY measure_no
        """, item["id"])

        ms = rows_to_dicts(cur)

        item["measurements"] = [x["measure_value"] for x in ms]

    return jsonify(_json_safe_data({
        "ok": True,
        "form_id": form_id,
        "data": {
            "header": header,
            "items": items
        }
    }))


@bp.get("/forms/by-entrust")
def get_form_by_entrust():
    entrust_no = str(request.args.get("entrust_no") or "").strip()
    if not entrust_no:
        return jsonify({"ok": False, "msg": "entrust_no required"}), 400

    conn = get_db_conn()
    cur = conn.cursor()
    try:
        _ensure_judgment_columns(cur)
        cur.execute("""
        SELECT TOP 1 form_id
        FROM dbo.lab_qet_form
        WHERE entrust_no=?
          AND ISNULL(is_deleted, 0)=0
        ORDER BY
            ISNULL(filled_date, '1900-01-01') DESC,
            ISNULL(test_date, '1900-01-01') DESC,
            form_no DESC
        """, entrust_no)
        row = cur.fetchone()
        if not row:
            return jsonify({"ok": True, "form_id": "", "data": None})

        form_id = str(row[0])
        form = _fetch_form_full(form_id)
        if not form:
            return jsonify({"ok": True, "form_id": "", "data": None})

        return jsonify(_json_safe_data({
            "ok": True,
            "form_id": form_id,
            "data": {
                "header": form.get("header", {}),
                "items": form.get("items", []),
            }
        }))
    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


@bp.get("/forms/search")
def search_forms():
    entrust_no = str(request.args.get("entrust_no") or "").strip()
    form_no = str(request.args.get("form_no") or "").strip()
    customer = str(request.args.get("customer") or "").strip().lower()
    limit = max(1, min(int(request.args.get("limit") or 200), 500))

    try:
        _ensure_judgment_columns_sc()
        where = ["ISNULL(is_deleted, 0)=0"]
        params = []
        if entrust_no:
            where.append("entrust_no LIKE ?")
            params.append(f"%{entrust_no}%")
        if form_no:
            where.append("form_no LIKE ?")
            params.append(f"%{form_no}%")
        sql = (
            _qet_form_select_sql_sc()
            + f"\nWHERE {' AND '.join(where)}\n"
            + """
            ORDER BY
                ISNULL(filled_date, '1900-01-01') DESC,
                form_no DESC
            """
        )
        rows = sc_query_all(sql, params)
        entrust_meta = _fetch_entrust_meta_map_sc([row.get("entrust_no") for row in rows])
        data = [_format_manage_row(row, entrust_meta) for row in rows[:limit]]
        if customer:
            data = [row for row in data if customer in str(row.get("customer_name") or "").lower()]
        return jsonify(_json_safe_data({"ok": True, "rows": data[:limit], "count": len(data[:limit])}))
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500


@bp.get("/forms/judgment/list")
def judgment_list():
    try:
        _ensure_judgment_columns_sc()
        form_rows = sc_query_all(
            _qet_form_select_sql_sc() +
            """
            WHERE ISNULL(is_deleted, 0)=0
            ORDER BY
                ISNULL(filled_date, '1900-01-01') DESC,
                form_no DESC
            """
        )
        entrust_meta = _fetch_entrust_meta_map_sc([row.get("entrust_no") for row in form_rows])
        data = [_format_judgment_row(row, entrust_meta) for row in form_rows]
        return jsonify(_json_safe_data({"ok": True, "rows": data, "count": len(data)}))
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500


@bp.get("/forms/judgment/results")
def judgment_results():
    try:
        _ensure_judgment_columns_sc()
        form_rows = sc_query_all(
            _qet_form_select_sql_sc() +
            """
            WHERE ISNULL(is_deleted, 0)=0
              AND ISNULL(NULLIF(LTRIM(RTRIM(final_result)), ''), 'PENDING') <> 'PENDING'
            ORDER BY
                ISNULL(judge_date, filled_date) DESC,
                form_no DESC
            """
        )
        entrust_meta = _fetch_entrust_meta_map_sc([row.get("entrust_no") for row in form_rows])
        data = [_format_judgment_row(row, entrust_meta) for row in form_rows]
        return jsonify(_json_safe_data({"ok": True, "rows": data, "count": len(data)}))
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500


@bp.post("/forms/<form_id>/judgment")
def confirm_judgment(form_id):
    payload = request.get_json(silent=True) or {}
    final_result = str(payload.get("final_result") or "").strip().upper()
    judge_reviewer = str(payload.get("judge_reviewer") or "").strip() or _request_actor()

    if final_result not in {"PASS", "FAIL"}:
        return jsonify({"ok": False, "msg": "final_result must be PASS or FAIL"}), 400

    try:
        _ensure_judgment_columns_sc()
        updated = sc_execute(
            """
            UPDATE dbo.lab_qet_form
            SET
                final_result=?,
                judge_date=GETDATE(),
                judge_reviewer=?,
                updated_by=?
            WHERE form_id=?
            """,
            [final_result, judge_reviewer, judge_reviewer, form_id],
        )
        if int(updated or 0) <= 0:
            return jsonify({"ok": False, "msg": "form not found"}), 404
        if judge_reviewer:
            sc_execute(
                """
                UPDATE dbo.lab_qet_form
                SET reviewer=?
                WHERE form_id=?
                """,
                [judge_reviewer, form_id],
            )
        return jsonify({"ok": True, "form_id": form_id, "final_result": final_result})
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500


@bp.post("/forms/<form_id>/judgment/cancel")
def cancel_judgment(form_id):
    actor = _request_actor()
    try:
        _ensure_judgment_columns_sc()
        updated = sc_execute(
            """
            UPDATE dbo.lab_qet_form
            SET
                final_result='PENDING',
                judge_date=NULL,
                judge_reviewer=NULL,
                updated_by=?
            WHERE form_id=?
            """,
            [actor, form_id],
        )
        if int(updated or 0) <= 0:
            return jsonify({"ok": False, "msg": "form not found"}), 404
        return jsonify({"ok": True, "form_id": form_id})
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500


# -------------------------------------------------
# Update Form
# PUT /ai/api/lab/qet/forms/<form_id>
# -------------------------------------------------
@bp.put("/forms/<form_id>")
def update_form(form_id):

    data = request.get_json(force=True) or {}
    header = data.get("header", {})
    items = data.get("items", [])
    actor = _request_actor()

    conn = get_db_conn()
    cur = conn.cursor()
    _ensure_judgment_columns(cur)

    # update header
    cur.execute("""
    UPDATE dbo.lab_qet_form
    SET
        entrust_no=?,
        product_name=?,
        specification=?,
        plating_type=?,
        dimension_standard=?,
        drawing_no=?,
        regulation=?,
        lot_no=?,
        lot_qty=?,
        material=?,
        manufacturer=?,
        size_unit=?,
        env_temp=?,
        env_humidity=?,
        sampling_plan=?,
        test_date=?,
        completed_date=?,
        filled_date=?,
        tester=?,
        remarks=?
    WHERE form_id=?
    """,
    header.get("entrust_no"),
    header.get("product_name"),
    header.get("specification"),
    header.get("plating_type"),
    header.get("dimension_standard"),
    header.get("drawing_no"),
    header.get("regulation"),
    header.get("lot_no"),
    _decimal_or_none(header.get("lot_qty")),
    header.get("material"),
    header.get("manufacturer"),
    header.get("size_unit"),
    _decimal_or_none(header.get("env_temp")),
    _decimal_or_none(header.get("env_humidity")),
    header.get("sampling_plan"),
    _date_text_or_none(header.get("test_date")),
    _date_text_or_none(header.get("completed_date")),
    _date_text_or_none(header.get("filled_date")),
    header.get("tester"),
    header.get("remarks"),
    form_id
    )

    if actor:
        cur.execute(
            """
            UPDATE dbo.lab_qet_form
            SET updated_by=?
            WHERE form_id=?
            """,
            actor,
            form_id,
        )

    # delete old items
    cur.execute("""
    DELETE FROM dbo.lab_qet_measure
    WHERE form_id=?
    """, form_id)

    cur.execute("""
    DELETE FROM dbo.lab_qet_item
    WHERE form_id=?
    """, form_id)

    # insert items again
    for item in items:

        cur.execute("""
        INSERT INTO dbo.lab_qet_item(
            form_id,
            seq_no,
            item_name,
            std_value,
            actual_value,
            gauge_no,
            inspect_qty,
            result,
            remark
        )
        OUTPUT INSERTED.id
        VALUES (?,?,?,?,?,?,?,?,?)
        """,
        form_id,
        item.get("seq_no"),
        item.get("item_name"),
        item.get("std_value"),
        item.get("actual_value"),
        item.get("gauge_no"),
        _int_or_none(item.get("inspect_qty")),
        item.get("result"),
        item.get("remark")
        )

        item_id = cur.fetchone()[0]

        measurements = item.get("measurements", [])

        for idx, v in enumerate(measurements, start=1):

            cur.execute("""
            INSERT INTO dbo.lab_qet_measure(
                form_id,
                item_id,
                measure_no,
                measure_value
            )
            VALUES (?,?,?,?)
            """,
            form_id,
            item_id,
            idx,
            _decimal_or_none(v)
            )

    conn.commit()

    return jsonify({
        "ok": True,
        "form_id": form_id
    })


# -------------------------------------------------
# Copy Form
# -------------------------------------------------
@bp.post("/forms/<form_id>/copy")
def copy_form(form_id):
    payload = request.get_json(silent=True) or {}
    new_entrust_no = str(payload.get("entrust_no") or "").strip()
    if not new_entrust_no:
        return jsonify({"ok": False, "msg": "entrust_no required"}), 400

    original = _fetch_form_full(form_id)
    if not original:
        return jsonify({"ok": False, "msg": "not found"}), 404

    header = dict(original.get("header") or {})
    items = list(original.get("items") or [])
    actor = _request_actor()

    conn = get_db_conn()
    cur = conn.cursor()
    try:
        _ensure_judgment_columns(cur)
        form_no = _next_qet_form_no(cur)
        new_form_id = str(uuid.uuid4())

        header["entrust_no"] = new_entrust_no

        cur.execute("""
        INSERT INTO dbo.lab_qet_form(
            form_id,
            form_no,
            entrust_no,
            product_name,
            specification,
            plating_type,
            dimension_standard,
            drawing_no,
            regulation,
            lot_no,
            lot_qty,
            material,
            manufacturer,
            size_unit,
            env_temp,
            env_humidity,
            sampling_plan,
            test_date,
            completed_date,
            filled_date,
            tester,
            reviewer,
            final_result,
            remarks
        )
        VALUES(
            ?,?,?,?,?,?,?,?,?,?,
            ?,?,?,?,?,?,?,?,?,?,
            ?,?,?,?
        )
        """,
        new_form_id,
        form_no,
        header.get("entrust_no"),
        header.get("product_name"),
        header.get("specification"),
        header.get("plating_type"),
        header.get("dimension_standard"),
        header.get("drawing_no"),
        header.get("regulation"),
        header.get("lot_no"),
        _decimal_or_none(header.get("lot_qty")),
        header.get("material"),
        header.get("manufacturer"),
        header.get("size_unit"),
        _decimal_or_none(header.get("env_temp")),
        _decimal_or_none(header.get("env_humidity")),
        header.get("sampling_plan"),
        _date_text_or_none(header.get("test_date")),
        _date_text_or_none(header.get("completed_date")),
        _date_text_or_none(header.get("filled_date")),
        header.get("tester"),
        "",
        "PENDING",
        header.get("remarks")
        )

        if actor:
            cur.execute(
                """
                UPDATE dbo.lab_qet_form
                SET created_by=?, updated_by=?
                WHERE form_id=?
                """,
                actor,
                actor,
                new_form_id,
            )

        for item in items:
            cur.execute("""
            INSERT INTO dbo.lab_qet_item(
                form_id,
                seq_no,
                item_name,
                std_value,
                actual_value,
                gauge_no,
                inspect_qty,
                result,
                remark
            )
            OUTPUT INSERTED.id
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            new_form_id,
            item.get("seq_no"),
            item.get("item_name"),
            item.get("std_value"),
            item.get("actual_value"),
            item.get("gauge_no"),
            _int_or_none(item.get("inspect_qty")),
            item.get("result"),
            item.get("remark")
            )

            item_id = cur.fetchone()[0]
            for idx, value in enumerate(item.get("measurements", []) or [], start=1):
                cur.execute("""
                INSERT INTO dbo.lab_qet_measure(
                    form_id,
                    item_id,
                    measure_no,
                    measure_value
                )
                VALUES (?,?,?,?)
                """,
                new_form_id,
                item_id,
                idx,
                _decimal_or_none(value)
                )

        conn.commit()
        copied = _fetch_form_full(new_form_id)
        return jsonify(_json_safe_data({
            "ok": True,
            "form_id": new_form_id,
            "form_no": form_no,
            "data": {
                "header": copied.get("header", {}) if copied else header,
                "items": copied.get("items", []) if copied else items,
            }
        }))
    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


@bp.delete("/forms/<form_id>")
def delete_form(form_id):
    actor = _request_actor()
    try:
        _ensure_judgment_columns_sc()
        updated = sc_execute(
            """
            UPDATE dbo.lab_qet_form
            SET
                is_deleted=1,
                deleted_at=GETDATE(),
                deleted_by=?,
                updated_by=?
            WHERE form_id=?
              AND ISNULL(is_deleted, 0)=0
            """,
            [actor, actor, form_id],
        )
        if int(updated or 0) <= 0:
            return jsonify({"ok": False, "msg": "form not found"}), 404
        return jsonify({"ok": True, "form_id": form_id})
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500


@bp.post("/forms/delete")
def delete_forms():
    payload = request.get_json(silent=True) or {}
    form_ids = [
        str(x or "").strip()
        for x in (payload.get("form_ids") or [])
        if str(x or "").strip()
    ]
    actor = _request_actor()
    if not form_ids:
        return jsonify({"ok": False, "msg": "form_ids required"}), 400

    try:
        _ensure_judgment_columns_sc()
        placeholders = ",".join("?" for _ in form_ids)
        sql = f"""
            UPDATE dbo.lab_qet_form
            SET
                is_deleted=1,
                deleted_at=GETDATE(),
                deleted_by=?,
                updated_by=?
            WHERE form_id IN ({placeholders})
              AND ISNULL(is_deleted, 0)=0
        """
        updated = sc_execute(sql, [actor, actor, *form_ids])
        return jsonify({"ok": True, "deleted": int(updated or 0)})
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500


@bp.post("/forms/<form_id>/export-docx")
@bp.post("/forms/<form_id>/export-docx/")
def export_docx(form_id):
    try:
        result = _build_qet_docx(form_id)
        if not result.get("ok"):
            return jsonify({"ok": False, "msg": result.get("msg"), "detail": result}), int(result.get("status", 500))

        response = send_file(
            result["out_path"],
            as_attachment=True,
            download_name=result["download_name"],
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
    except Exception as e:
        try:
            current_app.logger.exception("[lab_qet] export failed")
        except Exception:
            pass
        return jsonify({"ok": False, "msg": str(e)}), 500
