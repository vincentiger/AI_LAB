# backend/routes/ai.py
from flask import Blueprint, request, jsonify
from datetime import date, datetime, timedelta

ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")

def _safe_str(x, max_len=None):
    s = "" if x is None else str(x).strip()
    return s[:max_len] if (max_len and s) else s

def _ymd(d: date):
    return d.strftime("%Y-%m-%d")

def _month_range(y: int, m: int):
    start = date(y, m, 1)
    if m == 12:
        end = date(y + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(y, m + 1, 1) - timedelta(days=1)
    return start, end

@ai_bp.post("/parse")
def ai_parse():
    """
    input: { text: "去年所有訂單" }
    output:
    {
      ok:true,
      data:{
        action:"navigate",
        target:"order_view",
        reply:"已開啟訂單列表：2025-01-01 ~ 2025-12-31",
        filters:{ date_from:"...", date_to:"...", cust_name:"...", sales_rep:"...", kw:"..." }
      }
    }
    """
    body = request.get_json(silent=True) or {}
    text = _safe_str(body.get("text"), 400)

    if not text:
        return jsonify({"ok": False, "msg": "missing text"}), 400

    t = text.replace("　", " ").strip()

    # ====== 只先做「訂單相對日期」這一類（你列的那些）======
    today = date.today()
    y = today.year
    m = today.month

    def reply_range(df, dt):
        return f"已開啟訂單列表：{df} ~ {dt}"

    filters = {}

    # 近30天
    if "近30天" in t:
        df = _ymd(today - timedelta(days=30))
        dt = _ymd(today)
        filters.update({"date_from": df, "date_to": dt})

    # 本月 / 上月
    elif "本月" in t:
        s, e = _month_range(y, m)
        filters.update({"date_from": _ymd(s), "date_to": _ymd(e)})

    elif "上個月" in t or "上月" in t:
        py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
        s, e = _month_range(py, pm)
        filters.update({"date_from": _ymd(s), "date_to": _ymd(e)})

    # 今年 / 去年 / 指定年份
    elif "今年" in t:
        filters.update({"date_from": f"{y}-01-01", "date_to": f"{y}-12-31"})

    elif "去年" in t:
        filters.update({"date_from": f"{y-1}-01-01", "date_to": f"{y-1}-12-31"})

    else:
        # 例如：2024年訂單
        import re
        m_year = re.search(r"(20\d{2})\s*年", t)
        if m_year:
            yy = int(m_year.group(1))
            filters.update({"date_from": f"{yy}-01-01", "date_to": f"{yy}-12-31"})

    # 客戶A / 公司A（簡化：抓「客戶/公司」後面的字串）
    # 你之後可以改成更嚴謹的 parser
    import re
    m_cust = re.search(r"(客戶|公司)\s*([^\s]+)", t)
    if m_cust:
        filters["cust_name"] = m_cust.group(2)

    # 業務張三 / 我（簡化）
    m_rep = re.search(r"業務\s*([^\s]+)", t)
    if m_rep:
        filters["sales_rep"] = m_rep.group(1)
    if t.startswith("我"):
        # 你可在這裡接登入使用者 name → sales_rep
        # 先保留空，讓前端可傳 currentUserName 再補
        pass

    # 尚未出清（先用旗標，後端 order/list 你之後再接）
    if "未出清" in t:
        filters["unshipped"] = "1"

    # 如果這句根本沒解析出日期條件，就回 chat
    if not filters:
        return jsonify({
            "ok": True,
            "data": {
                "action": "chat",
                "reply": "請輸入例如：去年所有訂單 / 本月訂單 / 近30天訂單 / 客戶A 去年所有訂單"
            }
        })

    df = filters.get("date_from", "")
    dt = filters.get("date_to", "")
    return jsonify({
        "ok": True,
        "data": {
            "action": "navigate",
            "target": "order_view",
            "reply": reply_range(df, dt) if df or dt else "已開啟訂單列表",
            "filters": filters
        }
    })
