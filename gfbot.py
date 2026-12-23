# -*- coding: utf-8 -*-
# Official QQ Open Platform bot (q.qq.com) - ws gateway + REST v2, stdlib only
import sys, os, json, time, threading
import bot as core

PY2 = core.PY2
QQ_API = "https://api.sgroup.qq.com"
TOKEN_URL = "https://bots.qq.com/app/getAppAccessToken"
INTENT_GROUP_C2C = 1 << 25

LAST_SEQ = [None]
FG_MSG_SEQ = {}
SEQ_LOCK = threading.Lock()
SEEN_IDS = []
SEEN_LOCK = threading.Lock()

def _seen(msg_id):
    with SEEN_LOCK:
        if msg_id in SEEN_IDS:
            return True
        SEEN_IDS.append(msg_id)
        while len(SEEN_IDS) > 1000:
            SEEN_IDS.pop(0)
    return False

def _next_seq(msg_id):
    with SEQ_LOCK:
        n = FG_MSG_SEQ.get(msg_id, 0) + 1
        FG_MSG_SEQ[msg_id] = n
        while len(FG_MSG_SEQ) > 2000:
            FG_MSG_SEQ.pop(next(iter(FG_MSG_SEQ)))
    return n

class TokenMgr(object):
    def __init__(self, cfg):
        self.cfg = cfg
        self.tok = None
        self.expire_at = 0
        self.lock = threading.Lock()

    def fetch(self):
        body = json.dumps({"appId": self.cfg["app_id"], "clientSecret": self.cfg["app_secret"]}).encode("utf-8")
        req = core._Req(TOKEN_URL, data=body)
        req.add_header("Content-Type", "application/json")
        resp = core._urlreq.urlopen(req, timeout=15)
        raw = resp.read()
        r = json.loads(raw.decode("utf-8"))
        if "access_token" not in r:
            raise IOError("token响应异常: " + str(r)[:200])
        ttl = int(r.get("expires_in", "7200"))
        with self.lock:
            self.tok = r["access_token"]
            self.expire_at = time.time() + ttl
        core.out(u"[token] 已获取, %ds后过期" % ttl)
        return self.tok

    def get(self):
        with self.lock:
            if self.tok and time.time() < self.expire_at - 120:
                return self.tok
        return self.fetch()

    def refresh_loop(self):
        while True:
            try:
                time.sleep(max(60, min(self.expire_at - time.time() - 300, 3600)))
                self.fetch()
            except Exception as e:
                core.out(u"[token] 刷新失败: %s, 60s后重试" % str(e)[:150])
                time.sleep(60)

def qq_http(method, path, payload, tok, timeout=20):
    url = QQ_API + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = core._Req(url, data=data)
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "QQBot " + tok)
    try:
        resp = core._urlreq.urlopen(req, timeout=timeout)
        raw = resp.read()
    except Exception as e:
        detail = ""
        body = getattr(e, "read", None)
        if body:
            try:
                detail = e.read(500).decode("utf-8", "replace")
            except Exception:
                pass
        raise IOError("REST %s失败: %s %s" % (path, str(e)[:120], detail[:300]))
    return json.loads(raw.decode("utf-8")) if raw else {}

def send_reply(kind, openid, msg_id, text):
    if not text or not str(text).strip():
        text = u"(无内容)"
    text = str(text)[:2500]
    seq = _next_seq(msg_id)
    if kind == "group":
        path = "/v2/groups/%s/messages" % openid
    else:
        path = "/v2/users/%s/messages" % openid
    tok = TM[0].get()
    return qq_http("POST", path, {"content": text, "msg_type": 0, "msg_id": msg_id, "msg_seq": seq}, tok)

TM = [None]

def fg_handle_command(text, kind, openid, msg_id):
    cmd = text.split(" ", 1)[0].strip().lower()
    key = ("qg_" if kind == "group" else "qc_") + openid
    if cmd in ("/help", "/", "/?", "help", "/menu", "menu"):
        reply = core.CMD_MENU
    elif cmd == "/new":
        core.drop_history(key)
        reply = u"新对话已开启"
    elif cmd == "/ping":
        try:
            ms = core.ping_model(core.RUNTIME["aicfg"])
            reply = u"模型连接正常, 延迟: %d ms" % ms
        except Exception as e:
            reply = u"模型连接失败: %s" % str(e)[:150]
    else:
        reply = u"未知命令, 功能列表:\n" + core.CMD_MENU
    core.out(u"  >> 回复: " + reply.replace(u"\n", u" | ")[:120])
    send_reply(kind, openid, msg_id, reply)

def fg_handle_event(t, d):
    if t == "GROUP_AT_MESSAGE_CREATE":
        openid = d.get("group_openid", "")
        uid = (d.get("author") or {}).get("member_openid", "")
        msg_id = d.get("id", "")
        text = (d.get("content") or "").strip()
        if not text or _seen(msg_id):
            return
        core.chat_log(u"官方群聊", uid, openid, text)
        key = "qg_" + openid
        if text.startswith("/"):
            fg_handle_command(text, "group", openid, msg_id)
            return
        core.push_history(key, "user", text)
        try:
            reply = core.call_ai_text(key, text, None, True, uid=uid, gid=openid)
        except Exception as e:
            core.out(u"[!] AI调用失败: %s" % str(e)[:300])
            reply = u"AI调用失败,请稍后再试"
        core.push_history(key, "assistant", reply)
        core.out(u"  >> 回复: " + reply.replace(u"\n", u" | ")[:120])
        send_reply("group", openid, msg_id, reply)
    elif t == "C2C_MESSAGE_CREATE":
        openid = (d.get("author") or {}).get("user_openid", "")
        msg_id = d.get("id", "")
        text = (d.get("content") or "").strip()
        if not text or _seen(msg_id):
            return
        core.chat_log(u"官方私聊", openid, openid, text)
        key = "qc_" + openid
        if text.startswith("/"):
            fg_handle_command(text, "c2c", openid, msg_id)
            return
        core.push_history(key, "user", text)
        try:
            reply = core.call_ai_text(key, text, None, False, uid=openid, gid=0)
        except Exception as e:
            core.out(u"[!] AI调用失败: %s" % str(e)[:300])
            reply = u"AI调用失败,请稍后再试"
        core.push_history(key, "assistant", reply)
        core.out(u"  >> 回复: " + reply.replace(u"\n", u" | ")[:120])
        send_reply("c2c", openid, msg_id, reply)

FGEV = [None]
READER_ALIVE = [False]

def fg_reader(ws):
    try:
        while True:
            try:
                fin, opcode, payload = ws.recv_frame()
            except socket_timeout():
                ws.send_text(json.dumps({"op": 1, "d": LAST_SEQ[0]}))
                continue
            if opcode == 0x8:
                break
            if opcode == 0x9:
                ws.send_frame(0xA, payload)
                continue
            if opcode not in (0x1, 0x2):
                continue
            try:
                obj = json.loads(payload.decode("utf-8", "replace"))
            except Exception:
                continue
            op = obj.get("op")
            if op == 0:
                LAST_SEQ[0] = obj.get("s")
                try:
                    FGEV[0].put_nowait((obj.get("t"), obj.get("d") or {}))
                except Exception:
                    pass
            elif op == 11:
                continue
            elif op in (7, 9):
                core.out(u"[ws] 服务端要求重连(op=%s)" % op)
                break
    except Exception as e:
        core.out(u"[连接异常] %s" % str(e)[:200])
    finally:
        READER_ALIVE[0] = False

def socket_timeout():
    import socket as _s
    return _s.timeout

def run_fgbot():
    FGEV[0] = core.Queue(maxsize=500)
    attempt = 0
    while True:
        attempt += 1
        try:
            tok = TM[0].get()
        except Exception as e:
            core.out(u"[尝试#%d] 获取token失败: %s —— 5秒后重试..." % (attempt, str(e)[:160]))
            time.sleep(5)
            continue
        try:
            ws = core.WsClient("api.sgroup.qq.com", 443, "/websocket", "", True)
            ws._connect_tcp()
        except Exception as e:
            core.out(u"[尝试#%d] 连接失败: %s —— 5秒后重连..." % (attempt, str(e)[:160]))
            time.sleep(5)
            continue
        attempt = 0
        try:
            fin, opcode, payload = ws.recv_frame()
            hello = json.loads(payload.decode("utf-8"))
            if hello.get("op") != 10:
                raise IOError("hello异常: " + str(hello)[:120])
            interval_ms = (hello.get("d") or {}).get("heartbeat_interval", 30000)
            interval = min(interval_ms / 1000.0, 30.0)
            identify = {"op": 2, "d": {"token": "QQBot " + tok, "intents": INTENT_GROUP_C2C, "shard": [0, 1]}}
            ws.send_text(json.dumps(identify))
            ws.sock.settimeout(interval)
        except Exception as e:
            core.out(u"[鉴权失败] %s —— 5秒后重连..." % str(e)[:200])
            try: ws.close()
            except Exception: pass
            time.sleep(5)
            continue
        core.out(u"")
        core.out(u"官方QQBot(OpenPlatform)连接成功! 等待消息... (群内需@机器人)")
        core.out(u"")
        READER_ALIVE[0] = True
        th = threading.Thread(target=fg_reader, args=(ws,))
        th.daemon = True
        th.start()
        while READER_ALIVE[0]:
            try:
                t, d = FGEV[0].get(timeout=1)
            except core.Empty:
                continue
            try:
                fg_handle_event(t, d)
            except Exception:
                core.out(u"[!] 事件处理错误: %s" % __import__("traceback").format_exc().splitlines()[-1])
        try: ws.close()
        except Exception: pass
        core.out(u"连接断开, 5秒后重连...")
        time.sleep(5)

GF_TOOL_NOTE = u"注意: 当前为官方QQBot模式, 不支持@指定成员, 如被要求@人请说明该限制。\n"

def gf_tool_at(ws, gid, who, text, uid):
    return u"错误: 官方QQBot模式不支持@指定用户, 请直接文字回复说明"

def setup_qq():
    here = os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(here, "qqbot.cfg")
    kv = core.load_cfg(p)
    if kv and kv.get("app_id") and kv.get("app_secret"):
        core.out(u"检测到已有 qqbot.cfg: appId=%s" % kv["app_id"])
        c = core.ask(u"回车沿用, 输入 n 重新配置: ")
        if c.lower() != "n":
            return kv
    app_id = ""
    while not app_id:
        app_id = core.ask(u"AppID [QQ开放平台 q.qq.com 获取]: ")
    app_secret = ""
    while not app_secret:
        app_secret = core.ask(u"AppSecret [QQ开放平台机器人管理页获取]: ")
    kv = {"app_id": app_id, "app_secret": app_secret}
    core.save_cfg(p, kv)
    core.out(u"QQBot配置已写入到qqbot.cfg")
    return kv

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    use = os.path.join(here, "use")
    if not os.path.isdir(use):
        os.makedirs(use)
    core.USE_DIR[0] = os.path.realpath(use)
    core.out(u"==============================================")
    core.out(u"   官方QQBot x AI  (QQ开放平台 ws网关)")
    core.out(u"==============================================")
    aicfg = core.load_cfg(os.path.join(here, "aimodel.cfg"))
    if aicfg and aicfg.get("base_url") and aicfg.get("model"):
        core.out(u"检测到 aimodel.cfg, 沿用: provider=%s model=%s" % (aicfg.get("provider"), aicfg.get("model")))
    else:
        core.out(u"未检测到 aimodel.cfg, 进入AI配置向导...")
        aicfg = core.setup_ai()
    core.RUNTIME["aicfg"] = aicfg
    core.TOOL_PROMPT = GF_TOOL_NOTE + core.TOOL_PROMPT
    core.tool_at = gf_tool_at
    qq = setup_qq()
    TM[0] = TokenMgr(qq)
    try:
        TM[0].fetch()
    except Exception as e:
        core.out(u"[警告] token获取失败(将自动重试): %s" % str(e)[:200])
    threading.Thread(target=TM[0].refresh_loop, daemon=True).start()
    core.out(u"正在连接官方QQBot网关 api.sgroup.qq.com ...")
    try:
        run_fgbot()
    except KeyboardInterrupt:
        core.out(u"")
        core.out(u"已退出。")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        core.out(u"")
        core.out(u"已退出。")
