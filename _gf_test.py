# -*- coding: utf-8 -*-
import sys, json, os, time
sys.path.insert(0, r"E:\sfsfsfqs\ai1")
import gfbot
import bot

# 1. real gateway: connect wss, read hello op10
ws = bot.WsClient("api.sgroup.qq.com", 443, "/websocket", "", True)
ws._connect_tcp()
print("GATEWAY HANDSHAKE OK")
fin, op, pl = ws.recv_frame()
hello = json.loads(pl.decode("utf-8"))
print("first frame op:", hello.get("op"), "t:", hello.get("t"), "hb_interval:", (hello.get("d") or {}).get("heartbeat_interval"))
if hello.get("op") != 10:
    print("FAIL: expected op10 hello")
    sys.exit(1)
print("HELLO OP10 OK")
ws.close()

# 2. unit: seq counter, dedup, send_reply payload via mock
bot.USE_DIR[0] = os.path.join(os.path.dirname(os.path.abspath(bot.__file__)), "use")
CAP = []
class TMFake(object):
    def get(self): return "tok123"
gfbot.TM[0] = TMFake()
core_ = None
orig_urlopen = bot._urlreq.urlopen
def fake_urlopen(req, timeout=None):
    CAP.append((req.get_full_url() if hasattr(req, "get_full_url") else str(req), req.get_header("Authorization"), req.data))
    class R(object):
        def read(self): return b"{}"
    return R()
bot._urlreq.urlopen = fake_urlopen
gfbot.send_reply("group", "GRP1", "M1", "hello world")
gfbot.send_reply("group", "GRP1", "M1", "second reply")
gfbot.send_reply("c2c", "USR1", "M2", "hi")
urls = [c[0] for c in CAP]
assert "/v2/groups/GRP1/messages" in urls[0], urls
assert "/v2/users/USR1/messages" in urls[2], urls
assert CAP[0][1] == "QQBot tok123", CAP[0][1]
b1 = json.loads(CAP[0][2].decode("utf-8"))
b2 = json.loads(CAP[1][2].decode("utf-8"))
assert b1["msg_seq"] == 1 and b2["msg_seq"] == 2, (b1, b2)
assert b1["msg_id"] == "M1"
print("REST PAYLOAD OK:", b1)
assert not gfbot._seen("X1") and gfbot._seen("X1"), "dedup"
print("DEDUP OK")
print("=== RESULT === ALL PASS")
