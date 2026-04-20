import os
import uuid
from flask import Blueprint, request, jsonify, current_app, session
from functools import wraps
bp = Blueprint("customer_view_api", __name__, url_prefix="/ai/api/customer")

def _get_db_conn():
    return current_app.config["GET_DB_CONN"]()


# UI 需要的字段
VIEW_COLS = [
    "refno", "company", "short", "country", "headquarter", "URL", "ceo", "class2", "items", "employee",
    "quit", "secret", "licenceNo", "payment", "credit", "commission", "remarks",
    "Address", "contact", "tel", "email", "sales_rep",
]

# ai_customers 长表：基本字段 + item_value
SEARCH_BASE_COLS = [
    "refno", "company", "short", "no1", "no2", "country", "headquarter", "URL", "ceo", "class2", "items"
]

DEDUP_KEYS = ["refno"]

# 日志功能
def debug_log(msg: str, **kv):
    if not _debug_enabled():
        return
    try:
        req_id = getattr(request, "_req_id", None)
        if not req_id:
            req_id = request.headers.get("X-Req-Id") or uuid.uuid4().hex[:8]
            request._req_id = req_id
        if kv:
            tail = " ".join([f"{k}={_safe_str(v, 500)}" for k, v in kv.items()])
            line = f"[customer_view_api:{req_id}] {msg} | {tail}"
        else:
            line = f"[customer_view_api:{req_id}] {msg}"
        current_app.logger.info(line)
    except Exception:
        pass

# 构建查询条件
def _build_where_kw(kw: str):
    kw = (kw or "").strip()
    if not kw:
        return "", []

    like = f"%{kw}%"
    ors = []
    params = []

    for c in SEARCH_BASE_COLS:
        ors.append(f"[{c}] LIKE ?")
        params.append(like)

    # item_value 搜索（Address/tel/email/contact/sales_rep 全走这）
    ors.append("[item_value] LIKE ?")
    params.append(like)

    return "WHERE (" + " OR ".join(ors) + ")", params

# 合并子表数据
def _merge_children(rows, child_rows):
    bucket = {}
    for r in child_rows:
        refno = r["refno"]
        t = r["item_type"]
        v = r["item_value"]
        bucket.setdefault(refno, {}).setdefault(t, []).append((r["item_seq"], v))

    for row in rows:
        refno = row["refno"]
        m = bucket.get(refno, {})

        def sorted_vals(tp):
            pairs = m.get(tp, [])
            pairs.sort(key=lambda x: (x[0] if x[0] is not None else 999999))
            return [v for _, v in pairs]

        row["Address"] = _join_top3(sorted_vals("ADDRESS"))
        row["contact"] = _join_top3(sorted_vals("CONTACT"))
        row["tel"] = _join_top3(sorted_vals("TEL"))
        row["email"] = _join_top3(sorted_vals("EMAIL"))
        row["sales_rep"] = _join_top3(sorted_vals("SALES_REP"))

    return rows

def _debug_enabled():
    return current_app.config.get("DEBUG", False)

# 客户列表路由
@bp.get("/list")
def customer_list():
    page = int(request.args.get("page", 1) or 1)
    pageSize = int(request.args.get("pageSize", 20) or 20)
    kw = (request.args.get("kw") or "").strip()

    page = max(page, 1)
    pageSize = min(max(pageSize, 1), 200)
    offset = (page - 1) * pageSize

    # 请求 ID
    request._req_id = request.headers.get("X-Req-Id") or uuid.uuid4().hex[:8]

    debug_log("request", page=page, pageSize=pageSize, kw=kw, offset=offset)

    conn = None
    try:
        conn = _get_db_conn()
        cur = conn.cursor()

        where_sql, where_params = _build_where_kw(kw)

        # 获取客户总数的 SQL
        total_sql = f"""
        SELECT COUNT(1) AS total
        FROM dbo.customer
        {where_sql}
        """
        cur.execute(total_sql, where_params)
        total = int(cur.fetchone()[0] or 0)

        # 获取分页数据的 SQL
        sql_rows = f"""
        SELECT
            refno,
            company,
            short,
            country,
            headquarter,
            ceo,
            licenceNo,
            payment,
            credit,
            sales_rep
        FROM dbo.customer
        {where_sql}
        ORDER BY refno
        OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        cur.execute(sql_rows, where_params + [offset, pageSize])
        rows = cur.fetchall()
        cols = [col[0] for col in cur.description]

        result_rows = []
        for row in rows:
            result_rows.append(dict(zip(cols, row)))

        return jsonify(ok=True, data={
            "rows": result_rows,
            "total": total,
            "page": page,
            "pageSize": pageSize
        })

    except Exception as e:
        # 错误日志
        try:
            current_app.logger.error(f"Error in /ai/api/customer/list: {str(e)}", exc_info=True)
        except Exception:
            pass
        return jsonify(ok=False, msg=str(e)), 500

    finally:
        try:
            if conn:
                conn.close()
        except Exception:
            pass