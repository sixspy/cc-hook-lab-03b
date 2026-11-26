"""五页冒烟：队列、详情、名册、流水、死信 + 批次详情。

断言每页 200、含关键列，且批次详情能把「整批」与「半批」分开。
用法：python 五页冒烟.py http://127.0.0.1:8500
"""
import http.cookiejar
import json
import sys
import urllib.parse
import urllib.request

基址 = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8500"
罐 = http.cookiejar.CookieJar()
开 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(罐))


def 帖(路径, body):
    req = urllib.request.Request(
        基址 + urllib.parse.quote(路径, safe="/?=&%"),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with 开.open(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def 取(路径):
    with 开.open(urllib.parse.quote(基址 + 路径, safe=":/?=&%"), timeout=30) as r:
        return r.read().decode("utf-8")


帖("/api/登录", {"账号": "admin", "密码": "123456"})

失败 = []
页 = {
    "/事件队列.html": ["批次键", "件/边", "前批指纹"],
    "/事件详情.html": ["事件号", "查询"],
    "/端点名册.html": ["端点键", "回调URL"],
    "/投递流水.html": ["尝试号", "签名摘要"],
    "/死信匣.html": ["死信号", "批次状态"],
    "/批次详情.html": ["批次键", "件/边", "物化包"],
}
for 路径, 应有 in 页.items():
    正文 = 取(路径)
    for s in 应有:
        if s not in 正文:
            失败.append(f"{路径} 缺 {s}")

# 批次详情：整批与半批分得清
整 = 帖("/api/夹具入队/批量事件样例", {}).get("切批", {})
if 整.get("状态") != "本批边已齐" or 整.get("件数") != 整.get("边数"):
    失败.append(f"整批批疑似假绿：{整}")
半 = 帖("/api/夹具入队/十二件半边批", {}).get("切批", {})
if 半.get("状态") != "半批已回退" or 半.get("件数") == 半.get("边数"):
    失败.append(f"半批批疑似假绿：{半}")

整详情 = json.loads(取("/api/批次/" + urllib.parse.quote(整["批次键"])))
半详情 = json.loads(取("/api/批次/" + urllib.parse.quote(半["批次键"])))
if 整详情["轨"] != "活" or not 整详情["同生同灭"]:
    失败.append(f"整批详情判错：{整详情}")
if 半详情["轨"] != "归档" or 半详情["同生同灭"]:
    失败.append(f"半批详情判错：{半详情}")
if 半详情["件数"] != 12 or 半详情["边数"] != 7:
    失败.append(f"半批件边写错：件{半详情['件数']}/边{半详情['边数']}")

证 = 帖("/api/互证/跑", {})
if 证["完整批次"]["件数"] != 证["完整批次"]["边数"]:
    失败.append(f"互证完整批次账实不符：{证['完整批次']}")
# 不写死总数：逐批断言，归档可累积多个半批
半明细 = [x for x in 证["明细"] if x["轨"] == "归档"]
if not 半明细:
    失败.append("互证未列出半批")
for x in 半明细:
    if x["同生同灭"] or x["件数"] == x["边数"]:
        失败.append(f"半批 {x['批次键']} 被标成已齐：{x}")
    if x["边数"] > x["件数"]:
        失败.append(f"半批 {x['批次键']} 影子边多于件数：{x}")
if 证["半批"]["件数"] != sum(x["件数"] for x in 半明细) or 证["半批"]["边数"] != sum(x["边数"] for x in 半明细):
    失败.append(f"互证半批合计与明细不符：{证['半批']} vs {半明细}")
if 证["是否对齐"]:
    失败.append("有半批时互证竟判对齐")

if 失败:
    print("FAIL")
    for f in 失败:
        print(" -", f)
    sys.exit(1)
print(f"五页冒烟通过：整批件==边，半批 {len(半明细)} 批 件{证['半批']['件数']}/边{证['半批']['边数']}，页面分得清")
