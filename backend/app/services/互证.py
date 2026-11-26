from __future__ import annotations
from app.db import 连接
from app.services.时间 import 此刻


def _边数(conn, 批次键: str) -> int:
    return conn.execute("SELECT COUNT(*) AS c FROM 批次边 WHERE 批次键=?", (批次键,)).fetchone()["c"]


def 跑一次() -> dict:
    t = 此刻()
    conn = 连接()
    try:
        总 = conn.execute("SELECT COUNT(*) AS c FROM 事件").fetchone()["c"]
        已 = conn.execute("SELECT COUNT(*) AS c FROM 事件 WHERE 状态='已投递'").fetchone()["c"]
        死 = conn.execute("SELECT COUNT(*) AS c FROM 事件 WHERE 状态='死信'").fetchone()["c"]
        待 = conn.execute("SELECT COUNT(*) AS c FROM 事件 WHERE 状态 IN ('待投','投递中')").fetchone()["c"]
        匣 = conn.execute("SELECT COUNT(*) AS c FROM 死信 WHERE 状态='待处置'").fetchone()["c"]

        # 完整批次：活轨，账实件数必须等于边数，件数与边数同列
        完整行 = conn.execute("SELECT * FROM 批次边界 WHERE 状态='本批边已齐'").fetchall()
        完整批数 = len(完整行)
        完整件数 = sum(int(r["件数"]) for r in 完整行)
        完整边数 = sum(_边数(conn, r["批次键"]) for r in 完整行)
        完整被动 = sum(1 for r in 完整行 if _边数(conn, r["批次键"]) != int(r["件数"]))
        完整对齐 = 完整被动 == 0

        # 半批：归档轨，按期望件数 vs 影子边数单列，绝不并入完整批次
        半行 = conn.execute(
            "SELECT * FROM 批次影子 WHERE 轨='归档' AND 状态 != '本批边已齐'"
        ).fetchall()
        半批数 = len(半行)
        半期望 = sum(int(r["期望件数"]) for r in 半行)
        半影子 = sum(int(r["影子边数"]) for r in 半行)

        明细 = []
        for r in 完整行:
            n = _边数(conn, r["批次键"])
            明细.append({"批次键": r["批次键"], "轨": "活", "件数": int(r["件数"]), "边数": n,
                         "同生同灭": n == int(r["件数"]), "状态": r["状态"]})
        for r in 半行:
            明细.append({"批次键": r["批次键"], "轨": "归档", "件数": int(r["期望件数"]),
                         "边数": int(r["影子边数"]),
                         "同生同灭": False, "状态": r["状态"]})

        对齐 = 1 if (死 == 匣 and 完整对齐 and 半批数 == 0) else 0
        if 半批数:
            说明 = f"半批未清：期望{半期望}件 / 影子{半影子}边，七条边不得当成十二件已齐"
        elif not 完整对齐:
            说明 = f"完整批次账实不符：件{完整件数} / 边{完整边数}"
        elif 死 != 匣:
            说明 = "死信匣与事件死信数不一致"
        else:
            说明 = "完整批次账实对齐，件数等于边数"

        conn.execute(
            "INSERT INTO 互证批次(时刻,事件总数,已投递数,死信数,待投数,是否对齐,说明) VALUES (?,?,?,?,?,?,?)",
            (t, 总, 已, 死, 待, 对齐, 说明),
        )
        conn.commit()
        return {
            "时刻": t,
            "事件总数": 总,
            "已投递数": 已,
            "死信数": 死,
            "待投数": 待,
            "死信匣待处置": 匣,
            "完整批次": {"批数": 完整批数, "件数": 完整件数, "边数": 完整边数, "对齐": 完整对齐},
            "半批": {"批数": 半批数, "件数": 半期望, "边数": 半影子, "对齐": 半批数 == 0},
            "是否对齐": bool(对齐),
            "是否全部对齐": bool(对齐),
            "说明": 说明,
            "明细": 明细,
        }
    finally:
        conn.close()
