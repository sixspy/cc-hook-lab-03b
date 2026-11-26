"""争用失败测：先后两下同时切同一条边界，各留各的边，丙处也红。

两路入队并发撞同一刀（同一前批边界），中途还有一路会失败。
要求：
- 边界行只有一份，绝不互相覆盖成「谁的边表谁说了算」
- 每个成功批次各自成批、各自边数等于件数
- 半批各自归档，互不串件
- 对账时活批次账实齐，半批单列，整体不判对齐
丙处也红。
"""
import os, tempfile, threading, json
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ['数据目录'] = _tmp
os.environ['夹具目录'] = str(Path(__file__).resolve().parents[2] / 'fixtures')

from app import seed
from app.db import 库路径
from app.services import 入队, 夹具, 互证, 签名目录


def setup_module():
    库路径.unlink(missing_ok=True)
    seed.初始化库()


def _跑一路(结果: list, 键: str, 体: dict):
    try:
        结果.append(入队.切批(体, 形态='影子归档', 批次键=键))
    except Exception as e:  # 线程内异常不能吞掉，必须带回去断言
        结果.append({'异常': repr(e)})


def test_丙_两路同切一边界不互覆():
    完整 = json.loads(json.dumps({'事件': [
        {'事件类型': 'invoice.paid', '端点键': 'ep-billing', '载荷摘要': 'z1'},
        {'事件类型': 'user.created', '端点键': 'ep-notify', '载荷摘要': 'z2'},
        {'事件类型': 'order.shipped', '端点键': 'ep-partner', '载荷摘要': 'z3'},
    ]}))
    半边 = 夹具.读取('十二件半边批')   # 第 8 件端点停用 → 必半批

    # 前批边界固定在同一刀上：先落一刀，再由两路同切
    前批 = 入队.切批(完整, 形态='影子归档', 批次键='刀-前批')
    assert 前批['状态'] == '本批边已齐', 前批
    边界指纹 = 前批['边界指纹']

    结果 = []
    t1 = threading.Thread(target=_跑一路, args=(结果, '刀-左', 完整))
    t2 = threading.Thread(target=_跑一路, args=(结果, '刀-右', 半边))
    t1.start(); t2.start(); t1.join(); t2.join()

    左 = next(r for r in 结果 if r.get('批次键') == '刀-左')
    右 = next(r for r in 结果 if r.get('批次键') == '刀-右')

    # 两路都对着同一前批边界切
    assert 左['前批指纹'] == 边界指纹, 左
    assert 右['前批指纹'] == 边界指纹, 右

    # 左搅完整批：件数 == 边数；右半批：期望 12 / 边 7
    assert 左['状态'] == '本批边已齐', 左
    assert 左['件数'] == 左['边数'] == 3, 左
    assert 右['状态'] == '半批已回退', 右
    assert 右['期望件数'] == 12 and 右['边数'] == 7, 右

    # 边界行未被覆盖：两批的前批指纹都记着同一刀，活边界仍是左批这一刀
    活边界 = 签名目录.当前边界()
    assert 活边界['前批指纹'] == 边界指纹, 活边界

    # 各留各的边：归档里左、右、前批三条，互不串件
    归档 = 签名目录.归档列表()
    键表 = {a['批次键']: a for a in 归档}
    assert 键表['刀-左']['影子边数'] == 3
    assert 键表['刀-前批']['影子边数'] == 3
    assert 键表['刀-右']['影子边数'] == 7
    for a in 归档:
        assert a['影子边数'] <= a['期望件数'], a

    # 丙处对账：活批次账实齐，半批单列，整体不判对齐
    rep = 互证.跑一次()
    assert rep['完整批次']['件数'] == rep['完整批次']['边数'], rep
    assert rep['半批']['件数'] == 12 and rep['半批']['边数'] == 7, rep
    assert not rep['是否对齐'], rep
