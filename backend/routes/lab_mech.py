# backend/routes/lab_mech.py
from __future__ import annotations

import os
import json
import uuid
import time
import shutil
import tempfile
import zipfile
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

import pyodbc
from flask import Blueprint, current_app, jsonify, request, send_file, g
from docx import Document
from docx.shared import RGBColor
from docx.oxml.ns import qn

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


def _rows_to_dicts(cursor) -> List[Dict[str, Any]]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]


def uploads_dir() -> str:
    base = UPLOADS_DIR
    os.makedirs(base, exist_ok=True)
    for sub in ("templates", "instances", "exports"):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    return base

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
    # ✅ 修正：如果沒傳檔名，預設為 QET-01-01.dotx
    if not docx_name:
        docx_name = "QET-01-01.dotx"
        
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
        cur.execute("SELECT * FROM dbo.labMechRptMain WHERE id=?", (report_id,))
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

            return jsonify({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            })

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

            return jsonify({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            })

        if test_code in ("ductility", "drive_performance", "hydrogen"):
            rows = []
            results = []
            for row in payload.get("rows", []):
                judged = judge_ok_ng(row.get("status"))
                rows.append({**row, **judged})
                if judged.get("result"):
                    results.append(judged["result"])

            return jsonify({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            })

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

            return jsonify({
                "ok": True,
                "rows": rows,
                "summary": calc_summary(results),
            })

        if test_code == "salt_spray":
            end_at = calc_salt_end(payload.get("start_at"), payload.get("spec_hours"))
            judged = judge_salt_spray(payload.get("actual_hours"), payload.get("spec_hours"))
            return jsonify({
                "ok": True,
                "data": {
                    **payload,
                    "end_at": end_at.strftime("%Y-%m-%d %H:%M:%S") if end_at else None,
                    **judged,
                }
            })

        return jsonify({"ok": False, "msg": f"unsupported test_code: {test_code}"}), 400

    except Exception as e:
        return _json_err(e, 500)


# =========================================================
# create / read / update reports
# =========================================================
@bp.post("/reports")
def create_report():
    ensure_mech_tables()

    data = request.get_json(force=True) or {}
    header = data.get("header") or {}
    items = data.get("items") or []

    cn = get_db_conn()
    cur = cn.cursor()

    try:
        # 1) 主表
        cur.execute(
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
                remarks
            )
            OUTPUT INSERTED.id
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                header.get("report_no"),
                header.get("entrust_no"),
                header.get("product_name"),
                header.get("spec_desc"),
                header.get("lot_no"),
                header.get("lot_qty"),
                header.get("plating"),
                header.get("material"),
                header.get("manufacturer"),
                header.get("standard_type"),
                header.get("standard_desc"),
                header.get("env_temp"),
                header.get("env_humidity"),
                header.get("test_date"),
                header.get("complete_date"),
                header.get("tester"),
                header.get("reviewer"),
                header.get("remarks"),
            ),
        )
        report_id = cur.fetchone()[0]

        # 2) 明細項
        for item in items:
            judge_mode = (item.get("judge_mode") or "").strip().lower()

            cur.execute(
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
                OUTPUT INSERTED.id
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    report_id,
                    item.get("test_code"),
                    item.get("test_name"),
                    item.get("method_code"),
                    item.get("unit"),
                    item.get("sample_count"),
                    item.get("spec_min"),
                    item.get("spec_max"),
                    item.get("spec_text"),
                    item.get("judge_mode"),
                    item.get("instrument_no"),
                    item.get("pass_count") or 0,
                    item.get("fail_count") or 0,
                    item.get("result"),
                    item.get("sort_no") or 0,
                ),
            )
            item_id = cur.fetchone()[0]

            rows = item.get("rows") or []

            # numeric_range
            if judge_mode == "numeric_range":
                # 硬度類：一個 sample 多筆 reading
                if item.get("test_code") in ("core_hardness", "surface_hardness"):
                    for r in rows:
                        sample_no = r.get("sample_no")
                        values = r.get("values") or []
                        if not values:
                            values = [None]

                        for idx, v in enumerate(values, start=1):
                            cur.execute(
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
                                (
                                    item_id,
                                    sample_no,
                                    idx,
                                    v,
                                    r.get("avg_value"),
                                    r.get("judge_value"),
                                    r.get("result"),
                                    1 if r.get("is_out_of_spec") else 0,
                                    r.get("remark"),
                                ),
                            )
                else:
                    for r in rows:
                        cur.execute(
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
                            (
                                item_id,
                                r.get("sample_no"),
                                r.get("reading_no") or 1,
                                r.get("value"),
                                r.get("avg_value"),
                                r.get("judge_value"),
                                r.get("result"),
                                1 if r.get("is_out_of_spec") else 0,
                                r.get("remark"),
                            ),
                        )

            # ok_ng
            elif judge_mode == "ok_ng":
                for r in rows:
                    cur.execute(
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
                        (
                            item_id,
                            r.get("sample_no"),
                            r.get("status"),
                            1 if r.get("is_out_of_spec") else 0,
                            r.get("remark"),
                        ),
                    )

            # decarb
            elif judge_mode == "decarb":
                for r in rows:
                    cur.execute(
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
                        (
                            item_id,
                            r.get("sample_no"),
                            r.get("hv1"),
                            r.get("hv2"),
                            r.get("hv3"),
                            r.get("result"),
                            1 if r.get("hv2_ok") else 0,
                            1 if r.get("hv3_ok") else 0,
                        ),
                    )

            # salt_spray
            elif judge_mode == "salt_spray":
                d = item.get("data") or {}
                cur.execute(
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
                    (
                        item_id,
                        d.get("spec_rust_type"),
                        d.get("spec_hours"),
                        d.get("start_at"),
                        d.get("end_at"),
                        d.get("actual_hours"),
                        d.get("no_rust_pcs") or 0,
                        d.get("white_rust_pcs") or 0,
                        d.get("red_rust_pcs") or 0,
                        d.get("result"),
                        1 if d.get("angle_ok", True) else 0,
                    ),
                )

            # hydrogen
            elif judge_mode == "hydrogen":
                d = item.get("data") or {}
                cur.execute(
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
                    OUTPUT INSERTED.id
                    VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        item_id,
                        d.get("plate_thickness"),
                        d.get("hole_diameter"),
                        d.get("plate_hardness"),
                        d.get("tighter_torque"),
                        d.get("no_failures_after_hours"),
                        d.get("sample_count") or len(rows),
                        item.get("pass_count") or 0,
                        item.get("fail_count") or 0,
                        item.get("result"),
                    ),
                )
                hydrogen_id = cur.fetchone()[0]

                for r in rows:
                    cur.execute(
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
                        (
                            hydrogen_id,
                            r.get("sample_no"),
                            r.get("tighten_at"),
                            r.get("remove_at"),
                            r.get("status"),
                        ),
                    )

        try:
            cn.commit()
        except Exception:
            pass

        return jsonify({"ok": True, "report_id": report_id})

    except Exception as e:
        try:
            cn.rollback()
        except Exception:
            pass
        return _json_err(e, 500)

    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            cn.close()
        except Exception:
            pass


@bp.get("/reports/<int:report_id>")
def get_report(report_id: int):
    try:
        report = _fetch_report_full(report_id)
        return jsonify({"ok": True, "report": report})
    except Exception as e:
        return _json_err(e, 500)


@bp.put("/reports/<int:report_id>")
def update_report(report_id: int):
    """
    第一版更新策略：刪掉舊明細後重建。
    好處是最穩定，先跑通。
    未來若需要保留 row id 再做差異更新。
    """
    ensure_mech_tables()

    data = request.get_json(force=True) or {}
    header = data.get("header") or {}
    items = data.get("items") or []

    cn = get_db_conn()
    cur = cn.cursor()

    try:
        # 確認主檔存在
        cur.execute("SELECT COUNT(1) FROM dbo.labMechRptMain WHERE id=?", (report_id,))
        if int(cur.fetchone()[0] or 0) <= 0:
            return jsonify({"ok": False, "msg": "report not found"}), 404

        # 更新主表
        cur.execute(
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
                updated_at=GETDATE()
            WHERE id=?
            """,
            (
                header.get("report_no"),
                header.get("entrust_no"),
                header.get("product_name"),
                header.get("spec_desc"),
                header.get("lot_no"),
                header.get("lot_qty"),
                header.get("plating"),
                header.get("material"),
                header.get("manufacturer"),
                header.get("standard_type"),
                header.get("standard_desc"),
                header.get("env_temp"),
                header.get("env_humidity"),
                header.get("test_date"),
                header.get("complete_date"),
                header.get("tester"),
                header.get("reviewer"),
                header.get("remarks"),
                report_id,
            ),
        )

        # 先抓舊 item ids
        cur.execute("SELECT id FROM dbo.labMechRptItem WHERE report_id=?", (report_id,))
        old_item_ids = [r[0] for r in cur.fetchall()]

        if old_item_ids:
            placeholders = ",".join("?" for _ in old_item_ids)

            # hydrogen data -> hydrogen
            cur.execute(
                f"""
                SELECT id
                FROM dbo.labMechHydrogen
                WHERE report_test_id IN ({placeholders})
                """,
                tuple(old_item_ids),
            )
            hydrogen_ids = [r[0] for r in cur.fetchall()]

            if hydrogen_ids:
                hydrogen_ph = ",".join("?" for _ in hydrogen_ids)
                cur.execute(
                    f"DELETE FROM dbo.labMechHydrogenData WHERE hydrogen_id IN ({hydrogen_ph})",
                    tuple(hydrogen_ids),
                )
                cur.execute(
                    f"DELETE FROM dbo.labMechHydrogen WHERE id IN ({hydrogen_ph})",
                    tuple(hydrogen_ids),
                )

            cur.execute(
                f"DELETE FROM dbo.labMechSaltSpray WHERE report_test_id IN ({placeholders})",
                tuple(old_item_ids),
            )
            cur.execute(
                f"DELETE FROM dbo.labMechTestDecarb WHERE report_test_id IN ({placeholders})",
                tuple(old_item_ids),
            )
            cur.execute(
                f"DELETE FROM dbo.labMechTestStatus WHERE report_test_id IN ({placeholders})",
                tuple(old_item_ids),
            )
            cur.execute(
                f"DELETE FROM dbo.labMechTestValues WHERE report_test_id IN ({placeholders})",
                tuple(old_item_ids),
            )
            cur.execute(
                f"DELETE FROM dbo.labMechRptItem WHERE report_id=?",
                (report_id,),
            )

        # 重建 item 與明細
        for item in items:
            judge_mode = (item.get("judge_mode") or "").strip().lower()

            cur.execute(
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
                    sort_no,
                    updated_at
                )
                OUTPUT INSERTED.id
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,GETDATE())
                """,
                (
                    report_id,
                    item.get("test_code"),
                    item.get("test_name"),
                    item.get("method_code"),
                    item.get("unit"),
                    item.get("sample_count"),
                    item.get("spec_min"),
                    item.get("spec_max"),
                    item.get("spec_text"),
                    item.get("judge_mode"),
                    item.get("instrument_no"),
                    item.get("pass_count") or 0,
                    item.get("fail_count") or 0,
                    item.get("result"),
                    item.get("sort_no") or 0,
                ),
            )
            item_id = cur.fetchone()[0]

            rows = item.get("rows") or []

            if judge_mode == "numeric_range":
                if item.get("test_code") in ("core_hardness", "surface_hardness"):
                    for r in rows:
                        sample_no = r.get("sample_no")
                        values = r.get("values") or []
                        if not values:
                            values = [None]
                        for idx, v in enumerate(values, start=1):
                            cur.execute(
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
                                (
                                    item_id,
                                    sample_no,
                                    idx,
                                    v,
                                    r.get("avg_value"),
                                    r.get("judge_value"),
                                    r.get("result"),
                                    1 if r.get("is_out_of_spec") else 0,
                                    r.get("remark"),
                                ),
                            )
                else:
                    for r in rows:
                        cur.execute(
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
                            (
                                item_id,
                                r.get("sample_no"),
                                r.get("reading_no") or 1,
                                r.get("value"),
                                r.get("avg_value"),
                                r.get("judge_value"),
                                r.get("result"),
                                1 if r.get("is_out_of_spec") else 0,
                                r.get("remark"),
                            ),
                        )

            elif judge_mode == "ok_ng":
                for r in rows:
                    cur.execute(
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
                        (
                            item_id,
                            r.get("sample_no"),
                            r.get("status"),
                            1 if r.get("is_out_of_spec") else 0,
                            r.get("remark"),
                        ),
                    )

            elif judge_mode == "decarb":
                for r in rows:
                    cur.execute(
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
                        (
                            item_id,
                            r.get("sample_no"),
                            r.get("hv1"),
                            r.get("hv2"),
                            r.get("hv3"),
                            r.get("result"),
                            1 if r.get("hv2_ok") else 0,
                            1 if r.get("hv3_ok") else 0,
                        ),
                    )

            elif judge_mode == "salt_spray":
                d = item.get("data") or {}
                cur.execute(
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
                    (
                        item_id,
                        d.get("spec_rust_type"),
                        d.get("spec_hours"),
                        d.get("start_at"),
                        d.get("end_at"),
                        d.get("actual_hours"),
                        d.get("no_rust_pcs") or 0,
                        d.get("white_rust_pcs") or 0,
                        d.get("red_rust_pcs") or 0,
                        d.get("result"),
                        1 if d.get("angle_ok", True) else 0,
                    ),
                )

            elif judge_mode == "hydrogen":
                d = item.get("data") or {}
                cur.execute(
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
                    OUTPUT INSERTED.id
                    VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        item_id,
                        d.get("plate_thickness"),
                        d.get("hole_diameter"),
                        d.get("plate_hardness"),
                        d.get("tighter_torque"),
                        d.get("no_failures_after_hours"),
                        d.get("sample_count") or len(rows),
                        item.get("pass_count") or 0,
                        item.get("fail_count") or 0,
                        item.get("result"),
                    ),
                )
                hydrogen_id = cur.fetchone()[0]

                for r in rows:
                    cur.execute(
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
                        (
                            hydrogen_id,
                            r.get("sample_no"),
                            r.get("tighten_at"),
                            r.get("remove_at"),
                            r.get("status"),
                        ),
                    )

        try:
            cn.commit()
        except Exception:
            pass

        return jsonify({"ok": True, "report_id": report_id})

    except Exception as e:
        try:
            cn.rollback()
        except Exception:
            pass
        return _json_err(e, 500)

    finally:
        try:
            cur.close()
        except Exception:
            pass
        try:
            cn.close()
        except Exception:
            pass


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
