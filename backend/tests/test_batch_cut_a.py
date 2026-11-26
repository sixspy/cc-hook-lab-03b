"""失败测甲：十二件只落下七条边仍算成功。

复现夹具「十二件半边批」第 8 件端点停用。旧路径逐件入队，前 7 件落库、
第 8 件抛错，页面却仍显示已入队。正确行为：整批 12 件与 7 条边同生同灭，
整批退回并写「半批已回退」，7 条影子边搬进只读归档，活队列一件不留。
甲先红。
"""
import os, tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ['数据目录'] = _tmp
os.environ['夹具目录'] = str(Path(__file__).resolve().parents[2] / 'fixtures')

from app import seed
from app.db import 库路径
from app.services import 入队, 夹具, 签名目录


def setup_module():
    # 与其它用例共享进程级数据目录时，先清库再播种，保证本模块独立可复跑
    库路径.unlink(missing_ok=True)
    seed.初始化库()


def test_甲_十二件与边表同生同灭():
    体 = 夹具.读取('十二件半边批')
    assert len(体['事件']) == 12

    rep = 入队.切批(体, 形态='影子归档')

    # 整批退回：绝不能把 7 条边的半批当成功
    assert rep['状态'] == '半批已回退', rep
    assert rep['期望件数'] == 12
    assert rep['落库件数'] == 0
    assert rep['边数'] == 7, '半批应只留下 7 条影子边'
    assert rep['件数'] == rep['期望件数'] == 12

    # 活队列只读完整批次：十二件一件都不许出现
    活事件 = 签名目录.事件列表()
    活号 = {e['事件号'] for e in 活事件}
    for item in 体['事件']:
        assert item['事件号'] not in 活号, f'{item["事件号"]} 不该留在活队列'
    assert not any(e['事件号'].startswith('EVT-十二-') for e in 活事件)

    # 活批次里不得出现「期望 12 / 边 7」这种假绿
    活批次 = 签名目录.批次列表(轨='活')
    for b in 活批次:
        assert b['状态'] == '本批边已齐', b
        assert b['件数'] == b['边数'], f'活批次 {b["批次号"]} 件数 != 边数'

    # 半批影子进只读归档，件数 12 与边数 7 写在同一批行
    归档 = [a for a in 签名目录.归档列表() if a['批次键'] == 体['批次键']]
    assert len(归档) == 1, 归档
    assert 归档[0]['影子边数'] == 7
    assert 归档[0]['期望件数'] == 12
    assert 归档[0]['轨'] == '归档'
