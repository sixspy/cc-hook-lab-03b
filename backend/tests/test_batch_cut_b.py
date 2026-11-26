"""失败测乙：对账把七条边的影子误标成十二件已齐。

甲前先红（本测与甲同批见红）。在「已有半批归档」基础上跑互证：
- 完整批次账实必须 件数 == 边数
- 半批必须按 期望件数 12 / 影子边数 7 单列
- 七条边不得被标成十二件已齐，整体不得判对齐
"""
import os, tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ['数据目录'] = _tmp
os.environ['夹具目录'] = str(Path(__file__).resolve().parents[2] / 'fixtures')

from app import seed
from app.db import 库路径
from app.services import 入队, 夹具, 互证


def setup_module():
    库路径.unlink(missing_ok=True)
    seed.初始化库()


def test_乙_七条边的影子不得标成十二件已齐():
    体 = 夹具.读取('十二件半边批')
    rep0 = 入队.切批(体, 形态='影子归档')
    assert rep0['状态'] == '半批已回退', rep0

    rep = 互证.跑一次()

    # 完整批次：账实件数必须等于边数
    完整 = rep['完整批次']
    assert 完整['件数'] == 完整['边数'], rep

    # 半批：件数 12、边数 7，二者写在同一批行旁，不得算已齐
    半批 = rep['半批']
    assert 半批['件数'] == 12, rep
    assert 半批['边数'] == 7, rep
    assert 半批['批数'] >= 1
    assert 半批['件数'] != 半批['边数'], '七条边不得被当成十二件已齐'

    # 有半批影子时，整体不能判对齐
    assert not rep['是否对齐'], rep
    assert '半批' in rep['说明'], rep
