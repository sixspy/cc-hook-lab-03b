from __future__ import annotations
from app.db import 连接
from app.services import 校验


def 签名规() -> dict:
    conn = 连接()
    try:
        rows = conn.execute("SELECT 键,值 FROM 签名规").fetchall()
        return {r["键"]: r["值"] for r in rows}
    finally:
        conn.close()


def 改签名规(body: dict) -> dict:
    conn = 连接()
    try:
        for k, v in body.items():
            键 = 校验.非空("键", k)
            值 = 校验.非空("值", v)
            conn.execute(
                "INSERT INTO 签名规(键,值) VALUES (?,?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
                (键, 值),
            )
        conn.commit()
        return 签名规()
    finally:
        conn.close()


def 概览() -> dict:
    conn = 连接()
    try:
        def c(sql, *a):
            return conn.execute(sql, a).fetchone()[0]
        活批 = c("SELECT COUNT(*) FROM 批次边界 WHERE 状态='本批边已齐'")
        半批 = c("SELECT COUNT(*) FROM 批次影子 WHERE 状态 != '本批边已齐'")
        活边 = c("SELECT COUNT(*) FROM 批次边")
        return {
            "端点数": c("SELECT COUNT(*) FROM 投递端点"),
            "启用端点": c("SELECT COUNT(*) FROM 投递端点 WHERE 启用=1"),
            "事件总数": c("SELECT COUNT(*) FROM 事件"),
            "待投": c("SELECT COUNT(*) FROM 事件 WHERE 状态='待投'"),
            "投递中": c("SELECT COUNT(*) FROM 事件 WHERE 状态='投递中'"),
            "已投递": c("SELECT COUNT(*) FROM 事件 WHERE 状态='已投递'"),
            "死信": c("SELECT COUNT(*) FROM 事件 WHERE 状态='死信'"),
            "尝试数": c("SELECT COUNT(*) FROM 投递尝试"),
            "死信匣": c("SELECT COUNT(*) FROM 死信 WHERE 状态='待处置'"),
            "活批次": 活批,
            "半批归档": 半批,
            "活边数": 活边,
            "签名规": 签名规(),
        }
    finally:
        conn.close()


def _活读集合(conn) -> set[str]:
    """活队列只读含完整批次的读集合：完整批次的事件 + 非批次单件。"""
    完整键 = {
        r["批次键"]
        for r in conn.execute("SELECT 批次键 FROM 批次边界 WHERE 状态='本批边已齐'").fetchall()
    }
    允许 = set()
    for r in conn.execute("SELECT 事件号,批次键 FROM 事件").fetchall():
        键 = r["批次键"] or ""
        if 键 == "" or 键 in 完整键:
            允许.add(r["事件号"])
    return 允许


def 事件列表() -> list:
    conn = 连接()
    try:
        允许 = _活读集合(conn)
        rows = conn.execute("SELECT * FROM 事件 ORDER BY 入队时 DESC").fetchall()
        return [dict(r) for r in rows if r["事件号"] in 允许]
    finally:
        conn.close()


def 事件一条(事件号: str) -> dict | None:
    conn = 连接()
    try:
        row = conn.execute("SELECT * FROM 事件 WHERE 事件号=?", (事件号,)).fetchone()
        if not row:
            # 半批影子只读：事件本体已退回，但可在归档轨按影子事件号查到
            for 影子 in conn.execute(
                "SELECT * FROM 影子边 WHERE 事件号=? ORDER BY 边号 DESC", (事件号,)
            ).fetchall():
                批 = conn.execute(
                    "SELECT * FROM 批次影子 WHERE 影子号=?", (影子["影子号"],)
                ).fetchone()
                if 批:
                    批次 = conn.execute("SELECT * FROM 批次边界 WHERE 批次键=?", (批["批次键"],)).fetchone()
                    归档 = dict(批)
                    归档["影子边"] = dict(影子)
                    return {
                        "事件号": 事件号,
                        "状态": 批["状态"],
                        "轨": "归档",
                        "批次": dict(批次) if 批次 else None,
                        "归档": 归档,
                    }
            return None
        d = dict(row)
        d["轨"] = "活" if 事件号 in _活读集合(conn) else "归档"
        d["尝试"] = [dict(x) for x in conn.execute(
            "SELECT * FROM 投递尝试 WHERE 事件号=? ORDER BY 投递时 DESC", (事件号,)
        ).fetchall()]
        dl = conn.execute("SELECT * FROM 死信 WHERE 事件号=?", (事件号,)).fetchone()
        d["死信"] = dict(dl) if dl else None
        if d["批次键"]:
            批 = conn.execute("SELECT * FROM 批次边界 WHERE 批次键=?", (d["批次键"],)).fetchone()
            d["批次"] = dict(批) if 批 else None
            d["边"] = dict(conn.execute(
                "SELECT * FROM 批次边 WHERE 批次键=? AND 事件号=?", (d["批次键"], 事件号)
            ).fetchone() or {})
        return d
    finally:
        conn.close()


def 投递列表() -> list:
    conn = 连接()
    try:
        允许 = _活读集合(conn)
        rows = conn.execute(
            "SELECT * FROM 投递尝试 ORDER BY 投递时 DESC LIMIT 200"
        ).fetchall()
        return [dict(r) for r in rows if r["事件号"] in 允许]
    finally:
        conn.close()


def 死信列表() -> list:
    conn = 连接()
    try:
        允许 = _活读集合(conn)
        out = []
        for r in conn.execute("SELECT * FROM 死信 ORDER BY 入匣时 DESC").fetchall():
            d = dict(r)
            事件 = conn.execute("SELECT 批次键 FROM 事件 WHERE 事件号=?", (r["事件号"],)).fetchone()
            键 = str(事件["批次键"]) if 事件 else ""
            批 = None
            if 键:
                批 = conn.execute("SELECT 状态,件数,边数 FROM 批次边界 WHERE 批次键=?", (键,)).fetchone()
            d["批次键"] = 键
            d["批次状态"] = str(批["状态"]) if 批 else ("单件" if 键 == "" else "半批已回退")
            d["轨"] = "活" if r["事件号"] in 允许 else "归档"
            out.append(d)
        return out
    finally:
        conn.close()


def 端点列表() -> list:
    conn = 连接()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM 投递端点 ORDER BY 端点键").fetchall()]
    finally:
        conn.close()


def 互证列表() -> list:
    conn = 连接()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM 互证批次 ORDER BY 批次号 DESC LIMIT 50").fetchall()]
    finally:
        conn.close()


def 批次列表(轨: str = "活") -> list:
    """批次详情：活轨读完整批次（件数==边数），归档轨读半批影子。"""
    conn = 连接()
    try:
        if 轨 == "归档":
            rows = conn.execute("SELECT * FROM 批次影子 WHERE 轨='归档' ORDER BY 影子号").fetchall()
            return [
                {
                    "影子号": r["影子号"],
                    "批次键": r["批次键"],
                    "前批指纹": r["前批指纹"],
                    "期望件数": r["期望件数"],
                    "件数": r["期望件数"],
                    "影子边数": r["影子边数"],
                    "边数": r["影子边数"],
                    "轨": r["轨"],
                    "状态": r["状态"],
                    "时刻": r["时刻"],
                }
                for r in rows
            ]
        rows = conn.execute("SELECT * FROM 批次边界 ORDER BY 边界号").fetchall()
        return [
            {
                "边界号": r["边界号"],
                "批次键": r["批次键"],
                "前批指纹": r["前批指纹"],
                "边界指纹": r["边界指纹"],
                "件数": r["件数"],
                "边数": r["边数"],
                "状态": r["状态"],
                "轨": "活",
                "时刻": r["时刻"],
            }
            for r in rows
        ]
    finally:
        conn.close()


def 归档列表() -> list:
    """双写两轨：完整批与半批都列在这里，用「轨」列区分活/归档。"""
    conn = 连接()
    try:
        rows = conn.execute("SELECT * FROM 批次影子 ORDER BY 影子号").fetchall()
        return [
            {
                "影子号": r["影子号"],
                "批次键": r["批次键"],
                "前批指纹": r["前批指纹"],
                "期望件数": r["期望件数"],
                "件数": r["期望件数"],
                "影子边数": r["影子边数"],
                "边数": r["影子边数"],
                "轨": r["轨"],
                "状态": r["状态"],
                "时刻": r["时刻"],
            }
            for r in rows
        ]
    finally:
        conn.close()


def 当前边界() -> dict | None:
    conn = 连接()
    try:
        r = conn.execute("SELECT * FROM 批次边界 ORDER BY 边界号 DESC LIMIT 1").fetchone()
        return dict(r) if r else None
    finally:
        conn.close()
