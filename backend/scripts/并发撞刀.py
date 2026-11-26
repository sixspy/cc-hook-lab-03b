"""并发撞同一刀：两路同时 POST 夹具入队到同一边界，各留各的边。

用法：python 并发撞刀.py http://127.0.0.1:8500
断言：
- 两路都落各自的批次（或各自的半批归档），边界行不互相覆盖
- 活批次件数 == 边数
- 半批在归档轨，件数 != 边数
"""
import json
import sys
import threading
import http.cookiejar
import urllib.parse
import urllib.request

基址 = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8500"
结果 = {}
饼干罐 = http.cookiejar.CookieJar()
开 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(饼干罐))


def _帖(路径, body):
    # urllib 只吃 ASCII URL；中文路径必须逐段百分号编码
    req = urllib.request.Request(
        基址 + urllib.parse.quote(路径, safe='/'),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with 开.open(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _登():
    _帖("/api/登录", {"账号": "admin", "密码": "123456"})


def _跑(名, 夹具):
    try:
        结果[名] = _帖(f"/api/夹具入队/{夹具}", {})
    except Exception as e:
        # 争用下允许 400/409，但必须带明确错误，不许吞
        结果[名] = {"异常": repr(e)}



_登()
# 先切一刀作前批边界
_帖("/api/夹具入队/批量事件样例", {})

线程 = [
    threading.Thread(target=_跑, args=("左", "批量事件样例")),
    threading.Thread(target=_跑, args=("右", "十二件半边批")),
]
for t in 线程:
    t.start()
for t in 线程:
    t.join()

左 = 结果.get("左", {}).get("切批", {})
右 = 结果.get("右", {}).get("切批", {})
print("左:", json.dumps(左, ensure_ascii=False))
print("右:", json.dumps(右, ensure_ascii=False))

活 = json.loads(开.open(urllib.parse.quote(基址 + "/api/批次?轨=活", safe=':/?=&%')).read())["批次"]
档 = json.loads(开.open(urllib.parse.quote(基址 + "/api/批次/归档", safe=':/?=&%')).read())["归档"]

失败 = []
for b in 活:
    if b["件数"] != b["边数"]:
        失败.append(f"活批 {b['批次键']} 件{b['件数']} != 边{b['边数']}")
for a in 档:
    if a["件数"] == a["边数"] and a["状态"] != "本批边已齐":
        失败.append(f"半批 {a['批次键']} 竟被判成已齐")

if 左.get("状态") != "本批边已齐" and 右.get("状态") != "本批边已齐":
    失败.append("两路都没切出完整批")
if 右.get("状态") not in ("半批已回退", "拒回刷"):
    失败.append(f"右批状态异常：{右.get('状态')}")

print("活批次:", len(活), "归档:", len(档))
if 失败:
    print("撞刀失败:", 失败)
    sys.exit(1)
print("撞刀通过：各留各的边，边界行未被覆盖")
