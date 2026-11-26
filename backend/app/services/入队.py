from __future__ import annotations
import hashlib
import json
import sqlite3
import uuid
from app.db import 连接
from app.services import 校验
from app.services.时间 import 此刻

骨签 = "十二件必须和边表同生同灭"
切批形态 = ("影子归档", "拒回刷")
零指纹 = "0" * 32


def _边界指纹(批次键: str, 前批指纹: str, 件数: int, 边数: int, 内容: str) -> str:
    raw = f"{批次键}|{前批指纹}|{件数}|{边数}|{内容}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def _当前边界(conn):
    return conn.execute("SELECT * FROM 批次边界 ORDER BY 边界号 DESC LIMIT 1").fetchone()


def _物化包(批次键: str, 前批指纹: str, 件数: int, 边数: int, 指纹: str, 形态: str) -> str:
    包 = {
        "批次键": 批次键,
        "前批指纹": 前批指纹,
        "件数": 件数,
        "边数": 边数,
        "边界指纹": 指纹,
        "形态": 形态,
        "骨签": 骨签,
    }
    return json.dumps(包, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def 建事件(body: dict) -> dict:
    """单件入队：不进批次，批次键留空，活读集合按单件档放行。"""
    类型 = 校验.非空("事件类型", body.get("事件类型"))
    端点键 = 校验.非空("端点键", body.get("端点键"))
    摘要 = str(body.get("载荷摘要") or "")
    优先级 = str(body.get("优先级") or "普通")
    事件号 = str(body.get("事件号") or f"EVT-{uuid.uuid4().hex[:10]}")
    t = 此刻()
    conn = 连接()
    try:
        ep = conn.execute("SELECT * FROM 投递端点 WHERE 端点键=?", (端点键,)).fetchone()
        if not ep:
            raise ValueError("端点不存在")
        if int(ep["启用"]) != 1:
            raise ValueError("端点已停用，拒绝入队")
        if conn.execute("SELECT 1 FROM 事件 WHERE 事件号=?", (事件号,)).fetchone():
            raise ValueError("事件号已存在")
        conn.execute(
            "INSERT INTO 事件(事件号,事件类型,端点键,载荷摘要,优先级,状态,入队时,更新时,批次键)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (事件号, 类型, 端点键, 摘要, 优先级, "待投", t, t, ""),
        )
        conn.execute("INSERT INTO 操作留痕(时刻,操作,事件号,详情) VALUES (?,?,?,?)",
                     (t, "入队", 事件号, 类型))
        conn.commit()
        return dict(conn.execute("SELECT * FROM 事件 WHERE 事件号=?", (事件号,)).fetchone())
    finally:
        conn.close()


def _写归档(conn, 批次键: str, 前批指纹: str, 期望件数: int, 影子数: int,
            事件号表: list[str], 状态: str, t: str) -> int:
    """只读归档轨：半批/拒回刷的影子边单独落，活队列一件都读不到。"""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "INSERT INTO 批次影子(批次键,前批指纹,期望件数,影子边数,轨,状态,时刻)"
            " VALUES (?,?,?,?,?,?,?)",
            (批次键, 前批指纹, 期望件数, 影子数, "归档", 状态, t),
        )
        影子号 = conn.execute("SELECT last_insert_rowid() AS r").fetchone()["r"]
        for 序号, 事件号 in enumerate(事件号表, start=1):
            conn.execute("INSERT INTO 影子边(影子号,事件号,序号) VALUES (?,?,?)",
                         (影子号, 事件号, 序号))
        conn.execute("INSERT INTO 操作留痕(时刻,操作,事件号,详情) VALUES (?,?,?,?)",
                     (t, "切批回退", "", f"{批次键} {状态} 期望{期望件数}/影子{影子数}"))
        conn.commit()
        return 影子号
    except Exception:
        conn.rollback()
        raise


def 切批(体: dict, 形态: str | None = None, 批次键: str | None = None) -> dict:
    """
    一次切一整批。骨签：十二件必须和边表同生同灭。

    - 切边是「这一批」与「上一批」之间的边界：前批指纹在提交时刻定格。
    - 事件与边表在同一事务里落，件数必须等于边数。
    - 整批边齐 → 本批边已齐，边界指纹收进物化包。
    - 任一件落不下去 → 整批退回，写半批已回退，影子边搬进只读归档。
    - 边界行只增不改；同一批次重复切（指纹已存在）→ 拒回刷。
    - 两路同切同一边界时，各按提交时刻的前批指纹落各自的行，各留各的边。
    """
    形态 = 形态 or "影子归档"
    if 形态 not in 切批形态:
        raise ValueError(f"未知切批形态：{形态}")
    批次键 = 批次键 or str(体.get("批次键") or f"批-{uuid.uuid4().hex[:10]}")
    期望件数 = len(体.get("事件", []))
    t = 此刻()

    conn = 连接()
    try:
        # 提交时刻的边界快照：两路同切时都对着同一前批边界，谁都不改谁的快照
        前 = _当前边界(conn)
        前批指纹 = str(前["边界指纹"]) if 前 else 零指纹

        事件号表: list[str] = []
        内容表: list[dict] = []
        失败原因 = ""
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        for i, item in enumerate(体.get("事件", []), start=1):
            try:
                类型 = 校验.非空("事件类型", item.get("事件类型"))
                端点键 = 校验.非空("端点键", item.get("端点键"))
                事件号 = str(item.get("事件号") or f"EVT-{uuid.uuid4().hex[:10]}")
                ep = conn.execute("SELECT * FROM 投递端点 WHERE 端点键=?", (端点键,)).fetchone()
                if not ep or int(ep["启用"]) != 1:
                    raise ValueError(f"第{i}件端点不可用：{端点键}")
                if conn.execute("SELECT 1 FROM 事件 WHERE 事件号=?", (事件号,)).fetchone():
                    raise ValueError(f"第{i}件事件号已存在：{事件号}")
                # 同事务里事件和边表一起落
                conn.execute(
                    "INSERT INTO 事件(事件号,事件类型,端点键,载荷摘要,优先级,状态,入队时,更新时,批次键)"
                    " VALUES (?,?,?,?,?,?,?,?,?)",
                    (事件号, 类型, 端点键, str(item.get("载荷摘要") or ""),
                     str(item.get("优先级") or "普通"), "待投", t, t, 批次键),
                )
                conn.execute("INSERT INTO 批次边(批次键,事件号,序号) VALUES (?,?,?)",
                             (批次键, 事件号, i))
                事件号表.append(事件号)
                内容表.append({"序号": i, "事件号": 事件号, "端点键": 端点键})
            except (ValueError, sqlite3.IntegrityError) as e:
                失败原因 = str(e)
                break

        if not 事件号表 and not 失败原因:
            失败原因 = "批次为空"

        if 失败原因:
            # 整批退回：滚掉已落的事件与边，再把影子边搬进只读归档
            conn.rollback()
            影子号 = _写归档(conn, 批次键, 前批指纹, 期望件数, len(事件号表), 事件号表, "半批已回退", t)
            return {
                "批次键": 批次键,
                "状态": "半批已回退",
                "形态": 形态,
                "前批指纹": 前批指纹,
                "期望件数": 期望件数,
                "件数": 期望件数,
                "落库件数": 0,
                "边数": len(事件号表),
                "影子号": 影子号,
                "错误": 失败原因,
                "骨签": 骨签,
            }

        件数 = len(事件号表)
        边数 = 件数
        内容 = json.dumps(内容表, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        指纹 = _边界指纹(批次键, 前批指纹, 件数, 边数, 内容)
        包 = _物化包(批次键, 前批指纹, 件数, 边数, 指纹, 形态)
        try:
            conn.execute(
                "INSERT INTO 批次边界(批次键,前批指纹,边界指纹,件数,边数,状态,物化包,时刻)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (批次键, 前批指纹, 指纹, 件数, 边数, "本批边已齐", 包, t),
            )
        except sqlite3.IntegrityError:
            # 这一刀的边界指纹已收进物化包：后来批次拒回刷这一刀
            conn.rollback()
            影子号 = _写归档(conn, 批次键, 前批指纹, 期望件数, len(事件号表), 事件号表, "拒回刷", t)
            return {
                "批次键": 批次键,
                "状态": "拒回刷",
                "形态": 形态,
                "前批指纹": 前批指纹,
                "期望件数": 期望件数,
                "件数": 期望件数,
                "落库件数": 0,
                "边数": len(事件号表),
                "影子号": 影子号,
                "错误": "这一刀的边界指纹已存在，后来批次拒回刷",
                "骨签": 骨签,
            }
        conn.execute(
            "INSERT INTO 批次影子(批次键,前批指纹,期望件数,影子边数,轨,状态,时刻)"
            " VALUES (?,?,?,?,?,?,?)",
            (批次键, 前批指纹, 件数, 边数, "活", "本批边已齐", t),
        )
        conn.execute("INSERT INTO 操作留痕(时刻,操作,事件号,详情) VALUES (?,?,?,?)",
                     (t, "切批", "", f"{批次键} 本批边已齐 件{件数}/边{边数}"))
        conn.commit()
        return {
            "批次键": 批次键,
            "状态": "本批边已齐",
            "形态": 形态,
            "前批指纹": 前批指纹,
            "边界指纹": 指纹,
            "期望件数": 件数,
            "件数": 件数,
            "落库件数": 件数,
            "边数": 边数,
            "物化包": json.loads(包),
            "骨签": 骨签,
        }
    finally:
        conn.close()
