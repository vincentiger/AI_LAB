# C:\ai_erp\backend\sockets\auth_events.py
import threading
import time
from flask import request
from flask_socketio import emit

from sockets.socketio import socketio  # ✅ 明確使用同一個 instance

online_users = {}  # account -> user_info
_REGISTERED = False


def _broadcast_user_list():
    # ✅ broadcast 讓所有 client 都收到
    socketio.emit("updateUserList", list(online_users.values()), broadcast=True)


def register_auth_socket_handlers(get_db_conn, logger):
    global _REGISTERED
    if _REGISTERED:
        logger.warning("⚠️ auth socket handlers already registered, skip.")
        return
    _REGISTERED = True

    logger.info("✅ register auth socket handlers ...")

    # ✅ 重要：connect 事件會帶 auth；沒收參數會直接 TypeError → 500
    @socketio.on("connect")
    def handle_connect(auth=None):
        try:
            logger.info(f"⚡ [socket] connect sid={request.sid} auth={auth}")
        except Exception:
            logger.info(f"⚡ [socket] connect sid={request.sid} (log failed)")

        # ✅ connect 階段永遠放行；驗證放在 login event
        return True

    @socketio.on("login")
    def handle_login(data):
        data = data or {}
        account = (data.get("account") or "").strip()
        password = (data.get("password") or "").strip()
        sid = request.sid

        logger.info(f"🔐 [socket] login attempt acc={account} sid={sid}")

        if not account or not password:
            emit("loginError", "請輸入帳號密碼")
            return

        conn = None
        try:
            conn = get_db_conn()
            cursor = conn.cursor()

            cursor.execute(
                "SELECT id, dep, name, authority, eid FROM staff WHERE eid = ? AND password = ?",
                (account, password),
            )
            staff = cursor.fetchone()
            if not staff:
                emit("loginError", "帳號密碼錯誤")
                return

            auth_id = staff[3]
            user_account = str(staff[4] or "").strip()

            # ✅ 重複登入檢查（用真正的 user_account）
            if user_account in online_users:
                emit("loginError", "此帳號已在其他地方登入")
                return

            # --- 主選單 ---
            cursor.execute(
                """
                SELECT DISTINCT C.auTitle, C.refno
                FROM auFunctions B
                INNER JOIN mainRoles C ON B.refno = C.refno
                WHERE B.authoritiesId = ?
                  AND ISNULL(C.au, 'N') = 'Y'
                ORDER BY C.refno
                """,
                (auth_id,),
            )
            main_raw = cursor.fetchall()

            menu_tree = []
            for m in main_raw:
                main_title = (m[0] or "").strip()
                refno = (m[1] or "").strip()

                cursor.execute(
                    """
                    SELECT secondAuTitle, vue, [view], serial
                    FROM secondRoles
                    WHERE refno = ?
                      AND ISNULL(au, 'N') = 'Y'
                    ORDER BY serial
                    """,
                    (refno,),
                )

                subs = []
                for s in cursor.fetchall():
                    title = (s[0] or "").strip()
                    vue = (s[1] or "").strip() if s[1] else ""
                    view_name = (s[2] or "").strip() if s[2] else ""
                    serial = s[3] if len(s) > 3 else None

                    subs.append({
                        "title": title,
                        "url": vue,        # ✅ 舊版相容
                        "vue": vue,        # ✅ 新版欄位
                        "view": view_name, # ✅ 檢視表
                        "serial": serial,
                        "refno": refno,
                    })

                menu_tree.append({
                    "title": main_title,
                    "refno": refno,
                    "children": subs,
                })

            user_info = {
                "id": staff[0],
                "account": user_account,
                "name": (staff[2] or "").strip(),
                "sid": sid,
                "menus": menu_tree,
            }

            online_users[user_account] = user_info

            emit("loginSuccess", user_info)
            _broadcast_user_list()

            logger.info(f"✅ {user_info['name']} 登入成功 ({user_account}) sid={sid}")

        except Exception as e:
            logger.error(f"🚨 登入失敗: {e}", exc_info=True)
            emit("loginError", f"系統錯誤: {str(e)}")
        finally:
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass

    @socketio.on("disconnect")
    def handle_disconnect(*args, **kwargs):
        sid = request.sid

        target_account = None
        for acc, info in list(online_users.items()):
            if info.get("sid") == sid:
                target_account = acc
                break

        logger.info(f"🔌 [socket] disconnect sid={sid} acc={target_account}")

        if not target_account:
            return

        def delayed_check(acc_to_check, old_sid):
            time.sleep(3)
            info = online_users.get(acc_to_check)
            if info and info.get("sid") == old_sid:
                user = online_users.pop(acc_to_check, None)
                if user:
                    logger.info(f"🧹 使用者 {user.get('name')} 已離線移除 ({acc_to_check})")
                _broadcast_user_list()

        threading.Thread(
            target=delayed_check,
            args=(target_account, sid),
            daemon=True,
        ).start()

    @socketio.on("requestUserList")
    def handle_request_user_list():
        emit("updateUserList", list(online_users.values()))
        logger.info(f"📤 [socket] requestUserList -> {len(online_users)} users")