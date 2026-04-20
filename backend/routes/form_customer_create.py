# backend/routes/form_customer_create.py
from flask import Blueprint, request, jsonify, current_app

# ✅ 一定要先宣告 bp
bp = Blueprint(
    "form_customer_create",
    __name__,
    url_prefix="/api/form/customer_create"
)

def get_db_conn():
    return current_app.config["GET_DB_CONN"]()

# -------------------------------------------------
# ✅ 先有 save（你原本就有）
# -------------------------------------------------
@bp.post("/save")
def customer_create_save():
    data = request.get_json() or {}
    # ...你原本的 save 邏輯
    return jsonify(ok=True)

@bp.get("/load")
def customer_create_load():
    refno = (request.args.get("refno") or "").strip()
    if not refno:
        return jsonify(ok=False, msg="missing refno"), 400

    conn = get_db_conn()
    cur = conn.cursor()

    cur.execute("""
        SELECT TOP 1 *
        FROM ai_customers
        WHERE refno = ?
    """, (refno,))

    row = cur.fetchone()
    if not row:
        return jsonify(ok=False, msg="not found"), 404

    cols = [d[0] for d in cur.description]
    data = dict(zip(cols, row))

    # ---- normalize: 確保前端 MultiInputCard 一律拿到 Array ----
    def _to_list(v):
        if v is None:
            return []
        if isinstance(v, (list, tuple)):
            return [x for x in v if x not in (None, "", " ")]
        s = str(v).strip()
        return [s] if s else []

    # 你的前端是 MultiInputCard(電話/傳真/Email/地址/聯絡人...)，都用 array 最安全
    data["tel"] = _to_list(data.get("tel"))
    data["fax"] = _to_list(data.get("fax"))
    data["sales_reps"] = _to_list(data.get("sales_reps"))

    # 若你的前端用的是 addresses/contacts/emails，就補上（避免 undefined）
    data.setdefault("addresses", _to_list(data.get("address")))
    data.setdefault("contacts", _to_list(data.get("contact")))
    data.setdefault("emails", _to_list(data.get("email")))
    data.setdefault("sales_reps", data.get("sales_reps") if isinstance(data.get("sales_reps"), list) else [])

    # quit / secret 常見轉型
    if "quit" in data:
        data["quit"] = (str(data["quit"]).upper() == "Y")
    if "secret" in data:
        data["secret"] = bool(data["secret"])

    return jsonify(ok=True, data=data)
