# -*- coding: utf-8 -*-
import sys, os, json, ssl, socket, base64, hashlib, threading, time, uuid, traceback

try:
    from Queue import Queue, Empty, Full
except ImportError:
    from queue import Queue, Empty, Full

PY2 = sys.version_info[0] == 2
if not PY2:
    import urllib.request as _urlreq
    from urllib.request import Request as _Req
    from urllib.error import HTTPError, URLError
else:
    import urllib2 as _urlreq
    from urllib2 import Request as _Req, HTTPError, URLError

def _u(s):
    if PY2 and isinstance(s, unicode):
        return s
    if PY2:
        return s.decode('utf-8', 'replace')
    return s

def out(s):
    s = _u(s)
    for enc in (getattr(sys.stdout, 'encoding', None) or 'utf-8', 'gbk', 'utf-8'):
        try:
            sys.stdout.write(s + u'\n')
            sys.stdout.flush()
            return
        except UnicodeEncodeError:
            pass
        try:
            sys.stdout.write(s.encode(enc, 'replace').decode(enc) + u'\n')
            sys.stdout.flush()
            return
        except Exception:
            continue

def ask(prompt):
    out(prompt)
    line = raw_input() if PY2 else input()
    if PY2:
        try:
            line = line.decode(getattr(sys.stdin, 'encoding', None) or 'gbk')
        except Exception:
            line = line.decode('utf-8', 'replace')
    return line.strip()

def save_cfg(path, kv):
    with open(path, 'w') as f:
        for k in sorted(kv):
            f.write(k + '=' + kv[k] + '\n')

def load_cfg(path):
    kv = {}
    if not os.path.isfile(path):
        return None
    try:
        with open(path, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                kv[k.strip()] = v.strip()
        return kv if kv else None
    except Exception:
        return None

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'chatlog.txt')
_log_lock = threading.Lock()

def chat_log(kind, name, uid, text):
    line = '[%s] [%s] %s(%s): %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), kind, name, uid, text.replace('\n', ' '))
    out('  << ' + line)
    try:
        with _log_lock:
            if os.path.isfile(LOG_PATH) and os.path.getsize(LOG_PATH) > 5 * 1024 * 1024:
                try:
                    os.remove(LOG_PATH + '.old')
                except Exception:
                    pass
                os.rename(LOG_PATH, LOG_PATH + '.old')
            with open(LOG_PATH, 'ab') as f:
                f.write(line.encode('utf-8', 'replace') + b'\n')
    except Exception:
        pass

def http_json(url, token, payload=None, timeout=60):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = _Req(url, data=data)
    for k, v in headers.items():
        req.add_header(k, v)
    resp = _urlreq.urlopen(req, timeout=timeout)
    body = resp.read()
    if PY2:
        body = body.decode('utf-8', 'replace')
    return json.loads(body)

PROVIDERS = [
    ('1', 'DeepSeek', 'https://api.deepseek.com/v1', 'deepseek-chat'),
    ('2', 'GLM',      'https://open.bigmodel.cn/api/paas/v4', 'glm-4-flash'),
    ('3', 'Qwen',     'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-turbo'),
    ('4', u'自定义',   None, None),
]

def pick_provider():
    out('')
    out(u'请选择你要接入的大模型:')
    for n, name, _b, _m in PROVIDERS:
        out(u'  %s. %s' % (n, name))
    while True:
        c = ask(u'输入选项(1-4): ')
        for n, name, base, dflt in PROVIDERS:
            if c == n:
                return name, base, dflt
        out(u'无效选项,重输。')

def setup_ai():
    name, base, dflt = pick_provider()
    if base is None:
        base = ask(u'自定义 API 地址(Base URL,如 https://xx.com/v1): ')
        dflt = None
    token = ''
    while not token:
        token = ask(u'请输入 API Token/Key(获取可用模型的前提): ')
    model = None
    out(u'正在获取可用模型列表...')
    models = []
    try:
        r = http_json(base.rstrip('/') + '/models', token, None, 20)
        lst = r.get('data') or []
        models = sorted([m.get('id') for m in lst if m.get('id')])
    except Exception as e:
        out(u'获取模型列表失败: %s' % str(e)[:200])
    if models:
        out(u'可用模型(%d个),输入序号选择:' % len(models))
        per = min(len(models), 30)
        for i, mid in enumerate(models[:per]):
            out(u'  %d. %s' % (i + 1, mid))
        while True:
            c = ask(u'模型序号(1-%d)或直接输入模型名: ' % len(models[:per]))
            if c.isdigit() and 1 <= int(c) <= len(models[:per]):
                model = models[int(c) - 1]
                break
            if c:
                model = c
                break
            out(u'重输。')
    else:
        out(u'已跳过自动获取,手动填写模型名。')
        while not model:
            model = ask((u'模型名[默认 %s,回车用默认]: ' % dflt) if dflt else u'模型名: ')
            if not model and dflt:
                model = dflt
    cfg = {'provider': name, 'base_url': base, 'api_key': token, 'model': model}
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'aimodel.cfg')
    save_cfg(p, cfg)
    out(u'AIModel已写入到aimodel.cfg')
    return cfg

class WsClient(object):
    def __init__(self, host, port, path='/', token='', use_tls=False):
        self.host, self.port, self.path = host, port, path or '/'
        self.token = token
        self.use_tls = use_tls
        self.sock = None
        self._send_lock = threading.Lock()

    def _connect_tcp(self):
        sock = socket.create_connection((self.host, self.port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode('ascii')
        q = ''
        if self.token:
            q = ('?access_token=' + _urlreq.quote(self.token)) if not PY2 else ('?access_token=' + self.token)
        lines = [
            'GET %s%s HTTP/1.1' % (self.path, q),
            'Host: %s:%d' % (self.host, self.port),
            'Upgrade: websocket',
            'Connection: Upgrade',
            'Sec-WebSocket-Key: %s' % key,
            'Sec-WebSocket-Version: 13',
        ]
        if self.token:
            lines.append('Authorization: Bearer %s' % self.token)
        req = ('\r\n'.join(lines) + '\r\n\r\n').encode('ascii')
        if self.use_tls:
            try:
                ctx = ssl.create_default_context()
            except AttributeError:
                ctx = None
            if ctx is not None:
                try:
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                except Exception:
                    pass
                sock = ctx.wrap_socket(sock)
            else:
                sock = ssl.wrap_socket(sock)
        sock.settimeout(10)
        sock.sendall(req)
        buf = b''
        while b'\r\n\r\n' not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise IOError('handshake closed')
            buf += chunk
            if len(buf) > 65536:
                raise IOError('handshake too large')
        head, _, rest = buf.partition(b'\r\n\r\n')
        status = head.split(b'\r\n')[0].decode('latin-1')
        if ' 101 ' not in status and not status.startswith('HTTP/1.1 101'):
            raise IOError('handshake rejected: ' + status[:80])
        accept = None
        for ln in head.split(b'\r\n'):
            if ln.lower().startswith(b'sec-websocket-accept:'):
                accept = ln.split(b':', 1)[1].strip()
        want = base64.b64encode(hashlib.sha1(key.encode('ascii') + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
        if PY2:
            want = want.decode('ascii')
        if accept is not None and accept != want:
            raise IOError('bad ws accept key')
        self.sock = sock
        self.sock.settimeout(5)
        self._rbuf = rest
        return True

    def _read_exact(self, n):
        buf = bytearray(self._rbuf[:n])
        self._rbuf = self._rbuf[len(buf):]
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise IOError('closed')
            buf += chunk
        return bytes(buf)

    def recv_frame(self):
        h = self._read_exact(2)
        fin = h[0] & 0x80
        opcode = h[0] & 0x0F
        masked = h[1] & 0x80
        ln = h[1] & 0x7F
        if ln == 126:
            ext = self._read_exact(2)
            ln = (ext[0] << 8) | ext[1]
        elif ln == 127:
            ext = self._read_exact(8)
            ln = 0
            for b in ext:
                ln = (ln << 8) | b
        if ln > 32 * 1024 * 1024:
            raise IOError('frame too large')
        mask = self._read_exact(4) if masked else None
        payload = bytearray(self._read_exact(ln))
        if mask:
            for i in range(len(payload)):
                payload[i] ^= mask[i % 4]
        return fin, opcode, bytes(payload)

    def send_frame(self, opcode, payload):
        if PY2 and isinstance(payload, unicode):
            payload = payload.encode('utf-8')
        elif (not PY2) and isinstance(payload, str):
            payload = payload.encode('utf-8')
        payload = bytearray(payload)
        n = len(payload)
        h = bytearray([0x80 | opcode])
        maskbit = 0x80
        if n < 126:
            h.append(maskbit | n)
        elif n < 65536:
            h.append(maskbit | 126)
            h.append((n >> 8) & 0xFF)
            h.append(n & 0xFF)
        else:
            h.append(maskbit | 127)
            for sh in range(56, -1, -8):
                h.append((n >> sh) & 0xFF)
        mask = bytearray(os.urandom(4))
        h += mask
        for i in range(n):
            payload[i] ^= mask[i % 4]
        data = bytes(h + payload)
        with self._send_lock:
            self.sock.sendall(data)

    def send_text(self, s):
        self.send_frame(0x1, s)

    def send_ping(self):
        self.send_frame(0x9, b'hb')

    def close(self):
        try:
            self.send_frame(0x8, b'')
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass
        self.sock = None

SELF_ID = [0]
_api_echo = {}

def extract_text(message):
    if isinstance(message, str):
        if PY2:
            message = message.decode('utf-8', 'replace')
        return message
    if isinstance(message, list):
        parts = []
        for seg in message:
            if isinstance(seg, dict) and seg.get('type') == 'text':
                parts.append(seg.get('data', {}).get('text', ''))
        return ''.join(parts)
    return ''

def has_at_me(message):
    me = str(SELF_ID[0])
    if isinstance(message, str):
        if PY2:
            message = message.decode('utf-8', 'replace')
        if ('[CQ:at,qq=' + me + ']') in message or '[CQ:at,qq=all]' in message:
            return True
    if isinstance(message, list):
        for seg in message:
            if isinstance(seg, dict) and seg.get('type') == 'at':
                qq = str(seg.get('data', {}).get('qq', ''))
                if qq == me or qq == 'all':
                    return True
    return False

HISTORY = {}
HIST_MAX = 20
HIST_LOCK = threading.Lock()
GROUP_PREFIX = u'ai '

def push_history(key, role, content):
    with HIST_LOCK:
        h = HISTORY.setdefault(key, [])
        h.append({'role': role, 'content': content[:4000]})
        while len(h) > HIST_MAX:
            h.pop(0)

def get_history(key):
    with HIST_LOCK:
        return list(HISTORY.get(key, []))

def drop_history(key):
    with HIST_LOCK:
        HISTORY.pop(key, None)

def ob_call(ws, action, params):
    ws.send_text(json.dumps({'action': action, 'params': params, 'echo': uuid.uuid4().hex}))

CMD_MENU = (u'---Python AI Menu---\n'
            u'/help 获取帮助\n'
            u'/new 新对话\n'
            u'/ping 检查连接模型延迟\n'
            u'--------------------')

def ping_model(aicfg):
    url = aicfg['base_url'].rstrip('/') + '/models'
    t0 = time.time()
    http_json(url, aicfg.get('api_key', ''), None, 10)
    return int((time.time() - t0) * 1000)

def handle_command(ws, mt, chat_id, text, nick):
    cmd = text.split(' ', 1)[0].strip().lower()
    key = ('p_%s' if mt == 'private' else 'g_%s') % chat_id
    if cmd in ('/help', '/', '/?', 'help', '/menu', 'menu', u'帮助', u'菜单', u'/帮助', u'/菜单', u'菜单呢', u'指令'):
        reply = CMD_MENU
    elif cmd == '/new':
        drop_history(key)
        reply = u'新对话已开启'
    elif cmd == '/ping':
        try:
            ms = ping_model(RUNTIME['aicfg'])
            reply = u'模型连接正常, 延迟: %d ms' % ms
        except Exception as e:
            reply = u'模型连接失败: %s' % str(e)[:150]
    else:
        reply = u'未知命令, 功能列表:\n' + CMD_MENU
    if mt == 'private':
        out(u'  >> 回复%s(%s): %s' % (nick, chat_id, reply.replace(u'\n', u' | ')[:120]))
        ob_call(ws, 'send_private_msg', {'user_id': chat_id, 'message': reply})
    else:
        out(u'  >> 回复群%s %s(%s): %s' % (chat_id, nick, text, reply.replace(u'\n', u' | ')[:120]))
        ob_call(ws, 'send_group_msg', {'group_id': chat_id, 'message': reply})

def handle_event(ws, ev):
    if not isinstance(ev, dict):
        return
    sid = ev.get('self_id')
    if sid:
        SELF_ID[0] = sid
    pt = ev.get('post_type')
    if pt == 'meta_event':
        st = ev.get('meta_event_type', ev.get('sub_type', ''))
        if st == 'lifecycle':
            out(u'[meta] 生命周期: %s (self_id=%s)' % (ev.get('sub_type', ''), sid))
        return
    if pt != 'message':
        return
    mt = ev.get('message_type')
    uid = ev.get('user_id')
    sender = ev.get('sender') or {}
    nick = sender.get('card') or sender.get('nickname') or str(uid)
    raw = ev.get('message')
    text = extract_text(raw).strip()
    if mt == 'private':
        chat_log(u'私聊', nick, uid, text)
        if not text:
            return
        if text.startswith('/'):
            handle_command(ws, 'private', uid, text, nick)
            return
        key = 'p_%s' % uid
        push_history(key, 'user', text)
        try:
            reply = call_ai_text(key, text, raw, False)
        except Exception as e:
            out(u'[!] AI调用失败: %s' % str(e)[:300])
            reply = u'AI调用失败,请稍后再试'
        push_history(key, 'assistant', reply)
        reply = reply[:3000]
        out(u'  >> 回复%s(%s): %s' % (nick, uid, reply.replace('\n', ' ')[:120]))
        ob_call(ws, 'send_private_msg', {'user_id': uid, 'message': reply})
    elif mt == 'group':
        gid = ev.get('group_id')
        chat_log(u'群聊', nick, uid, u'[%s] %s' % (gid, text))
        if text.startswith('/'):
            handle_command(ws, 'group', gid, text, nick)
            return
        atme = has_at_me(raw)
        trig = text.lower().startswith('ai ')
        if not (atme or trig):
            return
        if trig:
            text = text[3:].strip()
        if not text:
            return
        key = 'g_%s' % gid
        push_history(key, 'user', u'%s: %s' % (nick, text))
        try:
            reply = call_ai_text(key, text, raw, True)
        except Exception as e:
            out(u'[!] AI调用失败: %s' % str(e)[:300])
            reply = u'AI调用失败,请稍后再试'
        push_history(key, 'assistant', reply)
        reply = reply[:3000]
        out(u'  >> 回复群%s %s(%s): %s' % (gid, nick, uid, reply.replace('\n', ' ')[:120]))
        ob_call(ws, 'send_group_msg', {'group_id': gid, 'message': reply})

def call_ai_text(key, text, raw, is_group):
    aicfg = RUNTIME['aicfg']
    hist = get_history(key)
    sysmsg = {u'role': u'system',
              u'content': u'你是一个QQ聊天里的AI助手。回答简洁、有用,默认用中文。' + (u'当前在QQ群聊中。' if is_group else u'当前是私聊。')}
    msgs = [sysmsg] + hist[-10:]
    url = aicfg['base_url'].rstrip('/') + '/chat/completions'
    r = http_json(url, aicfg.get('api_key', ''), {
        'model': aicfg['model'],
        'messages': msgs,
        'max_tokens': 1024,
        'temperature': 0.7,
        'stream': False,
    }, 90)
    return r['choices'][0]['message']['content'].strip()

RUNTIME = {'aicfg': None, 'evq': None, 'reader_alive': [False]}

def reader_thread(ws):
    try:
        while True:
            try:
                fin, opcode, payload = ws.recv_frame()
            except socket.timeout:
                ws.send_ping()
                continue
            if opcode == 0x8:
                break
            if opcode == 0x9:
                ws.send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode not in (0x1, 0x2):
                continue
            txt = payload.decode('utf-8', 'replace') if not PY2 else payload.decode('utf-8', 'replace')
            try:
                ev = json.loads(txt)
            except Exception:
                continue
            q = RUNTIME['evq']
            try:
                q.put_nowait(ev)
            except Full:
                try:
                    q.get_nowait()
                    q.put_nowait(ev)
                except Exception:
                    pass
    except Exception as e:
        out(u'[连接异常] %s' % str(e)[:200])
    finally:
        RUNTIME['reader_alive'][0] = False

def run_bridge(aicfg, obcfg):
    host, port, token = obcfg['host'], int(obcfg['port']), obcfg.get('token', '')
    RUNTIME['aicfg'] = aicfg
    RUNTIME['evq'] = Queue(maxsize=500)
    attempt = 0
    while True:
        attempt += 1
        use_tls = False
        h = host.lower()
        if h.startswith('wss://'):
            host, use_tls = host[6:], True
        elif h.startswith('ws://'):
            host = host[5:]
        host = host.rstrip('/')
        try:
            ws = WsClient(host, port, '/', token, use_tls)
            ws._connect_tcp()
        except Exception as e:
            out(u'[尝试#%d] 连接失败: %s —— 5秒后重连...' % (attempt, str(e)[:160]))
            time.sleep(5)
            continue
        attempt = 0
        out(u'')
        out(u'OneBotV11协议连接成功!')
        out(u'等待QQ消息... (私聊直接回复; 群聊需@我或以 "ai " 开头)')
        out(u'')
        RUNTIME['reader_alive'][0] = True
        t = threading.Thread(target=reader_thread, args=(ws,))
        t.daemon = True
        t.start()
        while RUNTIME['reader_alive'][0]:
            try:
                ev = RUNTIME['evq'].get(timeout=1)
            except Empty:
                continue
            try:
                handle_event(ws, ev)
            except Exception:
                out(u'[!] 事件处理错误: %s' % traceback.format_exc().splitlines()[-1])
        try:
            ws.close()
        except Exception:
            pass
        out(u'连接断开, 5秒后重连...')
        time.sleep(5)

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ai_path = os.path.join(here, 'aimodel.cfg')
    ob_path = os.path.join(here, 'onebot.cfg')
    out(u'==============================================')
    out(u'   AI x OneBot V11 桥接器  (纯标准库/低内存)')
    out(u'==============================================')
    aicfg = load_cfg(ai_path)
    if aicfg and aicfg.get('base_url') and aicfg.get('model'):
        out(u'检测到已有 aimodel.cfg: provider=%s model=%s' % (aicfg.get('provider'), aicfg.get('model')))
        c = ask(u'回车沿用, 输入 n 重新配置: ')
        if c.lower() == 'n':
            aicfg = setup_ai()
    else:
        aicfg = setup_ai()
    out(u'')
    out(u'AIModel已写入到aimodel.cfg')
    out(u'请连接ws {需在面板上添加ws协议服务端} 按回车下一步')
    raw_input() if PY2 else input()
    obcfg = load_cfg(ob_path)
    if obcfg and obcfg.get('host') and obcfg.get('port'):
        out(u'检测到已有 onebot.cfg: %s:%s' % (obcfg['host'], obcfg['port']))
        c = ask(u'回车沿用, 输入 n 重新配置: ')
        if c.lower() != 'n':
            out(u'OneBot配置已保存到onebot.cfg')
            run_bridge(aicfg, obcfg)
            return
    host = ''
    while not host:
        host = ask(u'Host: [请填写面板host地址]')
    port = ''
    while not (port.isdigit() and 0 < int(port) < 65536):
        port = ask(u'Port: [端口]')
    token = ask(u'Token [tip:面板设置Token] (可留空直接回车): ')
    obcfg = {'host': host, 'port': port, 'token': token}
    save_cfg(ob_path, obcfg)
    out(u'OneBot配置已保存到onebot.cfg')
    out(u'正在连接 %s:%s ...' % (host, port))
    try:
        run_bridge(aicfg, obcfg)
    except KeyboardInterrupt:
        out(u'')
        out(u'已退出。')

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        out(u'')
        out(u'已退出。')
