from __future__ import annotations

import uuid
from flask import Blueprint, request, jsonify, current_app

bp = Blueprint("lab_qet_api", __name__, url_prefix="/ai/api/lab/qet")


# -------------------------------------------------
# DB Connection
# -------------------------------------------------
def get_db_conn():
    return current_app.config["GET_DB_CONN"]()


def rows_to_dicts(cur):
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# -------------------------------------------------
# Create Form
# POST /ai/api/lab/qet/forms
# -------------------------------------------------
@bp.post("/forms")
def create_form():

    data = request.get_json(force=True) or {}
    header = data.get("header", {})
    items = data.get("items", [])

    conn = get_db_conn()
    cur = conn.cursor()

    # 取得流水號
    cur.execute("""
        DECLARE @x varchar(30);
        EXEC dbo.sp_lab_qet_next_no @x OUTPUT;
        SELECT @x;
    """)
    row = cur.fetchone()
    form_no = row[0]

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
    header.get("lot_qty"),
    header.get("material"),
    header.get("manufacturer"),
    header.get("size_unit"),
    header.get("env_temp"),
    header.get("env_humidity"),
    header.get("sampling_plan"),
    header.get("test_date"),
    header.get("completed_date"),
    header.get("filled_date"),
    header.get("tester"),
    header.get("reviewer"),
    header.get("final_result"),
    header.get("remarks")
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
        item.get("inspect_qty"),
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
            v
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

    cur.execute("""
    SELECT *
    FROM dbo.lab_qet_form
    WHERE form_id=?
    """, form_id)

    header = cur.fetchone()

    if not header:
        return jsonify({"ok": False, "msg": "form not found"}), 404

    cols = [c[0] for c in cur.description]
    header = dict(zip(cols, header))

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

    return jsonify({
        "ok": True,
        "form_id": form_id,
        "data": {
            "header": header,
            "items": items
        }
    })


# -------------------------------------------------
# Update Form
# PUT /ai/api/lab/qet/forms/<form_id>
# -------------------------------------------------
@bp.put("/forms/<form_id>")
def update_form(form_id):

    data = request.get_json(force=True) or {}
    header = data.get("header", {})
    items = data.get("items", [])

    conn = get_db_conn()
    cur = conn.cursor()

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
        reviewer=?,
        final_result=?,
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
    header.get("lot_qty"),
    header.get("material"),
    header.get("manufacturer"),
    header.get("size_unit"),
    header.get("env_temp"),
    header.get("env_humidity"),
    header.get("sampling_plan"),
    header.get("test_date"),
    header.get("completed_date"),
    header.get("filled_date"),
    header.get("tester"),
    header.get("reviewer"),
    header.get("final_result"),
    header.get("remarks"),
    form_id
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
        item.get("inspect_qty"),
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
            v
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

    conn = get_db_conn()
    cur = conn.cursor()

    # 讀原表
    cur.execute("""
    SELECT *
    FROM dbo.lab_qet_form
    WHERE form_id=?
    """, form_id)

    row = cur.fetchone()

    if not row:
        return jsonify({"ok": False, "msg": "not found"}), 404

    # 取新流水號
    cur.execute("""
        DECLARE @x varchar(30);
        EXEC dbo.sp_lab_qet_next_no @x OUTPUT;
        SELECT @x;
    """)
    form_no = cur.fetchone()[0]

    new_form_id = str(uuid.uuid4())

    # copy header
    cur.execute("""
    INSERT INTO dbo.lab_qet_form(
        form_id,
        form_no,
        entrust_no,
        product_name,
        specification
    )
    SELECT
        ?,?,
        entrust_no,
        product_name,
        specification
    FROM dbo.lab_qet_form
    WHERE form_id=?
    """,
    new_form_id,
    form_no,
    form_id
    )

    conn.commit()

    return jsonify({
        "ok": True,
        "form_id": new_form_id,
        "form_no": form_no
    })