# -*- coding: utf-8 -*-
import sys, os, json, ssl, socket, base64, hashlib, threading, time, uuid, traceback, subprocess, re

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
        panel_line('  << ' + line)
    except Exception:
        pass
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
    try:
        if action == 'send_private_msg':
            panel_line('  >> [私聊 %s] %s' % (params.get('user_id'), str(params.get('message', '')).replace('\n', ' ')))
        elif action == 'send_group_msg':
            panel_line('  >> [群 %s] %s' % (params.get('group_id'), str(params.get('message', '')).replace('\n', ' ')))
    except Exception:
        pass

# ---------------------------------------------------------------- computer use
USE_DIR = [None]
ECHO_WAIT = {}
ECHO_LOCK = threading.Lock()

TEXT_EXT = {'.py', '.txt', '.md', '.json', '.ini', '.cfg', '.csv', '.log', '.html', '.htm', '.js', '.css', '.xml', '.yaml', '.yml', '.c', '.cpp', '.h', '.hpp', '.java', '.sh', '.bat', '.ps1', '.sql', '.toml', '.conf', '.env'}
BIN_EXT = {'.exe', '.dll', '.zip', '.rar', '.7z', '.tar', '.gz', '.msi', '.apk', '.jar', '.bin', '.so', '.sys', '.iso', '.img', '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.png', '.jpg', '.jpeg', '.gif', '.mp3', '.mp4'}

CMD_ALLOW = {'echo', 'time', 'date', 'dir', 'cd', 'ver', 'vol', 'hostname', 'type', 'tree', 'whoami', 'tasklist', 'systeminfo', 'mkdir', 'md', 'ipconfig', 'ping', 'nslookup', 'findstr', 'more'}
LINUX_CMD_ALLOW = {'echo', 'time', 'date', 'cd', 'pwd', 'ls', 'hostname', 'tree', 'whoami', 'uptime', 'free', 'df', 'uname', 'id', 'cat', 'mkdir', 'ping', 'nslookup', 'grep', 'wc', 'head', 'tail', 'stat', 'ip'}
CMD_TRANSLATE = {'dir': 'ls', 'type': 'cat', 'ver': 'uname -r', 'findstr': 'grep', 'ipconfig': 'ip a', 'md': 'mkdir', 'vol': 'df .', 'tasklist': 'ps aux', 'systeminfo': 'uname -a', 'more': 'head -50'}
PS_ALLOW = {'get-date', 'get-childitem', 'get-content', 'get-process', 'get-location', 'write-output', 'test-path', 'measure-object', 'select-string', 'sort-object', 'ping', 'get-help', 'get-item'}

DANGER_TOKENS = ['rm', 'del', 'erase', 'rmdir', 'rd', 'format', 'shutdown', 'logoff', 'restart', 'taskkill', 'tskill', 'reg', 'schtasks', 'wmic', 'attrib', 'cipher', 'diskpart', 'bcdedit', 'vssadmin', 'defrag', 'mshta', 'rundll32', 'regsvr32', 'python', 'py', 'java', 'javac', 'node', 'npm', 'pip', 'git', 'curl', 'wget', 'irm', 'iwr', 'iex', 'invoke-', 'download', 'upload', 'bitsadmin', 'certutil', 'msiexec', 'scp', 'ssh', 'ftp', 'ncat', 'telnet', 'tftp', 'start', 'call', 'cmd', 'powershell', 'pwsh', 'wscript', 'cscript', 'forfiles', 'makecab', 'expand', 'set-executionpolicy', 'executionpolicy', 'new-object', 'add-type', 'net.webclient', 'http', 'https', 'www.', '.exe', '.bat', '.cmd', '.ps1', '.vbs', '.psm1', '.sh', '.py', '.js', '.jar', '.msi', '.apk', '&&', '||', '|', '&', '>', '<', '^', ';', '`', '%', '$', '..']

def _resolve_echo(ev):
    echo = ev.get('echo')
    with ECHO_LOCK:
        w = ECHO_WAIT.pop(echo, None)
    if w is not None:
        w[0].append(ev)
        w[1].set()

def ob_api(ws, action, params, timeout=12):
    echo = uuid.uuid4().hex
    w = ([], threading.Event())
    with ECHO_LOCK:
        ECHO_WAIT[echo] = w
    try:
        ws.send_text(json.dumps({'action': action, 'params': params, 'echo': echo}))
        if not w[1].wait(timeout):
            raise IOError('API超时: ' + action)
        resp = w[0][0]
        if resp.get('status') != 'ok' or resp.get('retcode', 1) != 0:
            raise IOError('%s失败: retcode=%s' % (action, resp.get('retcode')))
        return resp.get('data')
    finally:
        with ECHO_LOCK:
            ECHO_WAIT.pop(echo, None)

def jail_path(rel):
    if not rel:
        raise ValueError('空路径')
    rel = rel.replace('/', os.sep).strip()
    low = rel.lower()
    if low.startswith(os.sep * 2):
        raise ValueError('禁止UNC路径')
    if '..' in low:
        raise ValueError('禁止路径穿越')
    if len(rel) >= 2 and rel[1] == ':':
        raise ValueError('禁止绝对路径')
    if os.sep * 2 in rel:
        raise ValueError('禁止异常路径')
    rel = rel.lstrip(os.sep)
    full = os.path.realpath(os.path.join(USE_DIR[0], rel))
    base = os.path.realpath(USE_DIR[0]).lower()
    fl = full.lower()
    if fl != base and not fl.startswith(base + os.sep):
        raise ValueError('越界: 仅限use文件夹')
    return full


def guard_command(cmd, mode):
    low = cmd.lower()
    if not cmd.strip():
        raise ValueError('空命令')
    if '\\n' in cmd or '\\r' in cmd:
        raise ValueError('禁止多行(套娃)')
    for t in DANGER_TOKENS:
        if t in low:
            raise ValueError('禁止的指令成分: ' + t)
    if re.search('[a-z]:[\\\\/]|\\\\\\\\', low):
        raise ValueError('禁止绝对路径/UNC')
    if mode == 'cmd':
        first = cmd.strip().split(' ', 1)[0].strip('"').lower()
        allowed = CMD_ALLOW if _is_win() else LINUX_CMD_ALLOW
        if first not in allowed:
            raise ValueError('命令不在白名单: ' + first)
    else:
        first = cmd.strip().split(' ', 1)[0].strip('"').lower()
        if first not in PS_ALLOW:
            raise ValueError('PowerShell命令不在白名单: ' + first)
    return cmd


def _is_win():
    return os.name == 'nt'

def _translate_linux(cmd):
    parts = cmd.split(' ', 1)
    head = parts[0].strip('"').lower()
    if head in CMD_TRANSLATE:
        rest = parts[1] if len(parts) > 1 else ''
        return (CMD_TRANSLATE[head] + (' ' + rest if rest else '')).strip()
    return cmd

def run_shell(cmd, mode, timeout=15):
    if not _is_win() and mode == 'cmd':
        cmd = _translate_linux(cmd)
    cmd = guard_command(cmd, mode)
    if _is_win():
        if mode == 'cmd':
            exe = ['cmd', '/c'] + cmd.split(' ')
        else:
            exe = ['powershell', '-NoProfile', '-NonInteractive', '-Command', cmd]
    else:
        if mode == 'ps':
            try:
                import shutil
            except Exception:
                shutil = None
            if shutil is None or not shutil.which('pwsh'):
                return u'错误: 当前系统没有安装 PowerShell (pwsh), 请使用 run_cmd 或安装 pwsh'
            exe = ['pwsh', '-NoProfile', '-NonInteractive', '-Command', cmd]
        else:
            toks = cmd.split(' ')
            for tk in toks[1:]:
                if tk.startswith('/'):
                    raise ValueError('Linux下禁止绝对路径参数: ' + tk)
            exe = ['/bin/sh', '-c', cmd]
    try:
        p = subprocess.Popen(exe, cwd=USE_DIR[0], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.PIPE, shell=False)
    except Exception as e:
        return u'启动失败: ' + str(e)[:200]
    try:
        out, _ = p.communicate(timeout=timeout)
    except Exception:
        try:
            p.kill()
            out, _ = p.communicate()
        except Exception:
            out = b''
        return u'命令超时(%ds), 已终止' % timeout
    if out is None:
        out = b''
    try:
        txt = out.decode('utf-8')
    except Exception:
        txt = out.decode('gbk', 'replace')
    txt = txt.strip()
    if len(txt) > 4000:
        txt = txt[:4000] + u'\n...(输出过长已截断)'
    return txt if txt else u'(无输出, 退出码%d)' % p.returncode


def resolve_at_target(ws, gid, who):
    who = str(who).strip()
    if who == 'all':
        return 'all'
    if who.isdigit():
        return who
    if who in (u'owner', u'群主'):
        members = ob_api(ws, 'get_group_member_list', {'group_id': gid}, 12)
        for m in members:
            if m.get('role') == 'owner':
                return str(m.get('user_id'))
        raise IOError('群主不存在')
    members = ob_api(ws, 'get_group_member_list', {'group_id': gid}, 12)
    for m in members:
        card = (m.get('card') or '') + (m.get('nickname') or '')
        if who in card:
            return str(m.get('user_id'))
    raise IOError('找不到成员: ' + who)


def tool_at(ws, gid, who, text, uid):
    target = resolve_at_target(ws, gid, who)
    msg = '[CQ:at,qq=%s]' % target
    if text:
        msg += ' ' + str(text)
    msg += u' (是这个人叫我at的，可不是我自己at的)[CQ:at,qq=%s]' % uid
    ob_call(ws, 'send_group_msg', {'group_id': gid, 'message': msg})
    return u'已发送@消息 -> ' + str(target)


def tool_write(rel, content):
    full = jail_path(rel)
    d = os.path.dirname(full)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    data = content if isinstance(content, str) else str(content)
    if PY2 and isinstance(data, unicode):
        data = data.encode('utf-8')
    with open(full, 'wb') as f:
        f.write(data if isinstance(data, str) else data.encode('utf-8'))
    return u'已写入 %s (%d字节)' % (rel, len(content))


def tool_read(rel):
    full = jail_path(rel)
    if not os.path.isfile(full):
        raise IOError('文件不存在: ' + rel)
    ext = os.path.splitext(full)[1].lower()
    if ext in BIN_EXT:
        return u'[二进制文件 %s, %d字节, 只读描述不运行]' % (rel, os.path.getsize(full))
    with open(full, 'rb') as f:
        raw = f.read(65536)
    try:
        txt = raw.decode('utf-8')
    except Exception:
        txt = raw.decode('gbk', 'replace')
    if len(txt) > 8000:
        txt = txt[:8000] + u'\n...(过长截断)'
    return txt


def tool_list():
    names = []
    for root, dirs, files in os.walk(USE_DIR[0]):
        dirs[:] = [d for d in dirs if d not in ('__pycache__',)]
        for fn in files:
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, USE_DIR[0])
            names.append('%s (%d B)' % (rel, os.path.getsize(p)))
        if len(names) > 200:
            break
    return '\n'.join(names) if names else u'(use文件夹为空)'


def exec_tool(ws, obj, ctx):
    tool = obj.get('tool')
    if tool == 'run_cmd':
        return tool_at_guard(obj, 'cmd')
    if tool == 'run_ps':
        return tool_at_guard(obj, 'ps')
    if tool == 'write_file':
        return tool_write(obj.get('path', ''), obj.get('content', ''))
    if tool == 'read_file':
        return tool_read(obj.get('path', ''))
    if tool == 'list_files':
        return tool_list()
    if tool == 'at':
        gid = ctx.get('gid')
        if not gid:
            return u'错误: @功能仅支持群聊'
        return tool_at(ws, gid, obj.get('who', ''), obj.get('text', ''), ctx.get('uid', 0))
    if tool == 'reply':
        return None
    return u'未知工具: ' + str(tool)


def tool_at_guard(obj, mode):
    c = obj.get('cmd', '') or obj.get('command', '')
    return run_shell(c, mode)


TOOL_PROMPT = u'''你可以调用工具完成用户交给你的任务(computer use模式)。规则:
- 你的全部文件权限仅限use文件夹内, 禁止越界, 禁止删除文件, 禁止运行任何代码/脚本文件(.py/.bat/.exe等一律禁止运行, 只能读)
- 禁止联网下载/上传(irm/iwr/curl等一律禁止), 禁止执行危害系统的命令(rm/del/format等一律被拦截)
- 需要调用工具时, 你的整条回复必须是单个JSON对象(不要加markdown代码块):
  {"tool":"run_cmd","cmd":"echo hello"}   执行cmd白名单命令(echo/time/date/dir/cd/ver/hostname/type/tree/whoami/tasklist/systeminfo/mkdir/ipconfig/ping/nslookup/findstr/more)
  {"tool":"run_ps","cmd":"Get-Date"}      执行PowerShell只读白名单命令(Get-Date/Get-ChildItem/Get-Content/Get-Process/ping等), 下载类(irm/iwr)会被拒绝
  {"tool":"write_file","path":"a.txt","content":"..."}   在use文件夹内写文件
  {"tool":"read_file","path":"a.txt"}     读use文件夹内文件
  {"tool":"list_files"}                    列出use文件夹全部文件
  {"tool":"at","who":"owner","text":"!"}   群里@某人(owner=群主/qq号/昵称), 发出后自动附注(是这个人叫我at的，可不是我自己at的)并@下命令的人
  {"tool":"reply","text":"..."}           直接回复
- 不需要工具时, 直接用纯文本回复, 不要输出JSON。
- 工具结果会以tool_result返回给你, 然后你可以继续调用工具或给出最终回答。
'''

def call_ai_text(key, text, raw, is_group, uid=0, gid=0, extra_user=None):
    aicfg = RUNTIME['aicfg']
    hist = get_history(key)
    sysmsg = {u'role': u'system',
              u'content': u'你是一个QQ聊天里的AI助手。回答简洁、有用,默认用中文。' + (u'当前在QQ群聊中。' if is_group else u'当前是私聊。') + u'\n' + TOOL_PROMPT}
    msgs = [sysmsg] + hist[-6:]
    if extra_user is not None:
        msgs.append({u'role': u'user', u'content': extra_user})
    else:
        msgs.append({u'role': u'user', u'content': text[:4000]})
    url = aicfg['base_url'].rstrip('/') + '/chat/completions'
    final = None
    for _turn in range(6):
        r = http_json(url, aicfg.get('api_key', ''), {
            'model': aicfg['model'],
            'messages': msgs,
            'max_tokens': 1024,
            'temperature': 0.7,
            'stream': False,
        }, 90)
        content = r['choices'][0]['message']['content'].strip()
        obj = _parse_tool_json(content)
        if obj is None:
            final = content
            break
        tool = obj.get('tool')
        if tool == 'reply':
            final = str(obj.get('text', ''))
            break
        try:
            result = exec_tool(RUNTIME.get('ws'), obj, {'uid': uid, 'gid': gid})
            if result is None:
                result = u'(完成)'
        except Exception as e:
            result = u'工具执行失败: ' + str(e)[:300]
        msgs.append({u'role': u'assistant', u'content': content[:2000]})
        msgs.append({u'role': u'user', u'content': u'tool_result: ' + str(result)[:4000]})
    if final is None:
        final = u'(工具循环达到上限, 已停止)'
    return final.strip()[:3000]


def _parse_tool_json(content):
    c = content.strip()
    if c.startswith('```'):
        c = c.strip('`')
        if c.lower().startswith('json'):
            c = c[4:]
        c = c.strip()
    try:
        obj = json.loads(c)
        if isinstance(obj, dict) and 'tool' in obj:
            return obj
    except Exception:
        pass
    i = c.find('{')
    j = c.rfind('}')
    if i >= 0 and j > i:
        try:
            obj = json.loads(c[i:j + 1])
            if isinstance(obj, dict) and 'tool' in obj:
                return obj
        except Exception:
            pass
    return None


def handle_file_upload(ws, ev):
    nt = ev.get('notice_type', '')
    fileinfo = ev.get('file') or {}
    fid = fileinfo.get('id') or ev.get('file_id')
    fname = fileinfo.get('name') or ev.get('file_name') or 'file'
    fsize = fileinfo.get('size') or ev.get('file_size') or 0
    gid = ev.get('group_id')
    uid = ev.get('user_id')
    if nt == 'group_upload':
        chat_log(u'群文件', str(uid), gid, fname)
    else:
        chat_log(u'私聊文件', str(uid), uid, fname)
    if not fid:
        _file_reply(ws, gid, uid, u'收到文件 %s 但拿不到文件ID, 无法分析' % fname)
        return
    try:
        data = ob_api(ws, 'get_file', {'file_id': fid}, 20)
    except Exception as e:
        _file_reply(ws, gid, uid, u'收到文件 %s, 获取内容失败: %s' % (fname, str(e)[:120]))
        return
    path = None
    if isinstance(data, dict):
        path = data.get('file') or data.get('file_path') or data.get('local_path')
    elif isinstance(data, str):
        path = data
    raw = None
    if path and os.path.isfile(path):
        try:
            if os.path.getsize(path) <= 10 * 1024 * 1024:
                with open(path, 'rb') as f:
                    raw = f.read()
        except Exception:
            raw = None
    if raw is None:
        _file_reply(ws, gid, uid, u'收到文件 %s (%s), 内容无法读取, 不做分析' % (fname, _fmt_size(fsize)))
        return
    try:
        updir = os.path.join(USE_DIR[0], 'uploads')
        if not os.path.isdir(updir):
            os.makedirs(updir)
        safe = str(abs(hash(fname)) % 10 ** 8) + '_' + os.path.basename(fname)
        with open(os.path.join(updir, safe), 'wb') as f:
            f.write(raw)
    except Exception:
        pass
    ext = os.path.splitext(fname)[1].lower()
    if ext in BIN_EXT or ext not in TEXT_EXT:
        _file_reply(ws, gid, uid, u'收到文件 %s (%s, %s)\n这是二进制/非文本文件, 按规定只看不运行, 不执行任何内容。' % (fname, ext or '无扩展名', _fmt_size(fsize)))
        return
    try:
        txt = raw.decode('utf-8')
    except Exception:
        txt = raw.decode('gbk', 'replace')
    if len(txt) > 8000:
        txt = txt[:8000] + u'\n...(文件过长, 已截断)'
    key = ('g_%s' % gid) if gid else ('p_%s' % uid)
    prompt = u'有人在聊天中发来了文件 %s (%s, %s)。内容如下。请分析这个文件里是什么内容(说明用途/结构/是否有可疑之处), 只分析, 绝对不运行:\n\n%s' % (fname, ext, _fmt_size(fsize), txt)
    try:
        reply = call_ai_text(key, prompt, None, bool(gid), uid=uid, gid=gid)
    except Exception as e:
        reply = u'文件分析失败: ' + str(e)[:200]
    _file_reply(ws, gid, uid, u'[文件分析] %s\n%s' % (fname, reply))


def _fmt_size(n):
    try:
        n = int(n)
    except Exception:
        return '?'
    if n >= 1024 * 1024:
        return '%.1fMB' % (n / 1048576.0)
    if n >= 1024:
        return '%.1fKB' % (n / 1024.0)
    return '%dB' % n


def _file_reply(ws, gid, uid, text):
    if gid:
        ob_call(ws, 'send_group_msg', {'group_id': gid, 'message': text[:3000]})
    else:
        ob_call(ws, 'send_private_msg', {'user_id': uid, 'message': text[:3000]})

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
    if cmd in ('/help', '/', '/?', 'help', '/menu', 'menu'):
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
    if pt == 'notice':
        nt = ev.get('notice_type', '')
        if nt in ('group_upload', 'offline_file', 'group_increase'):
            if nt in ('group_upload', 'offline_file'):
                try:
                    handle_file_upload(ws, ev)
                except Exception:
                    out(u'[!] 文件处理错误: %s' % traceback.format_exc().splitlines()[-1])
        return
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
        RUNTIME['ws'] = ws
        try:
            reply = call_ai_text(key, text, raw, False, uid=uid, gid=0)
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
        RUNTIME['ws'] = ws
        try:
            reply = call_ai_text(key, text, raw, True, uid=uid, gid=gid)
        except Exception as e:
            out(u'[!] AI调用失败: %s' % str(e)[:300])
            reply = u'AI调用失败,请稍后再试'
        push_history(key, 'assistant', reply)
        reply = reply[:3000]
        out(u'  >> 回复群%s %s(%s): %s' % (gid, nick, uid, reply.replace('\n', ' ')[:120]))
        ob_call(ws, 'send_group_msg', {'group_id': gid, 'message': reply})

RUNTIME = {'aicfg': None, 'evq': None, 'reader_alive': [False], 'ws': None, 'connected': False, 'start_time': time.time()}

# ---------------------------------------------------------------- panel bridge
PANEL_PORT = 8765
PANEL_CLIENTS = []
PANEL_LOCK = threading.Lock()
CHAT_RING = []

def _panel_send(sock, obj):
    try:
        sock.sendall((json.dumps(obj) + '\n').encode('utf-8'))
    except Exception:
        pass

def panel_broadcast(obj):
    data = (json.dumps(obj) + '\n').encode('utf-8')
    with PANEL_LOCK:
        clients = list(PANEL_CLIENTS)
    dead = []
    for c in clients:
        try:
            c.sendall(data)
        except Exception:
            dead.append(c)
    if dead:
        with PANEL_LOCK:
            for c in dead:
                if c in PANEL_CLIENTS:
                    PANEL_CLIENTS.remove(c)
        for c in dead:
            try:
                c.close()
            except Exception:
                pass

def panel_line(line):
    CHAT_RING.append(line)
    while len(CHAT_RING) > 400:
        CHAT_RING.pop(0)
    panel_broadcast({'type': 'line', 'line': line})

def panel_handle_cmd(conn, obj):
    cmd = obj.get('cmd')
    if cmd == 'targets':
        kind = obj.get('kind', 'private')
        items = []
        err = ''
        ws = RUNTIME.get('ws')
        if RUNTIME.get('connected') and ws is not None:
            try:
                if kind == 'group':
                    data = ob_api(ws, 'get_group_list', {}, 8) or []
                    items = [{'id': str(g.get('group_id', '')), 'name': g.get('group_name', '')} for g in data]
                else:
                    data = ob_api(ws, 'get_friend_list', {}, 8) or []
                    items = [{'id': str(f.get('user_id', '')), 'name': f.get('remark') or f.get('nickname') or ''} for f in data]
            except Exception as e:
                err = str(e)[:120]
        _panel_send(conn, {'type': 'targets', 'kind': kind, 'items': items, 'error': err})
        return
    if cmd != 'send':
        return
    tt = obj.get('target_type', 'private')
    tid = str(obj.get('target_id', '')).strip()
    text = obj.get('text', '')
    ws = RUNTIME.get('ws')
    if not text.strip():
        _panel_send(conn, {'type': 'result', 'ok': False, 'msg': '消息为空'})
        return
    if not RUNTIME.get('connected') or ws is None:
        _panel_send(conn, {'type': 'result', 'ok': False, 'msg': 'OneBot未连接'})
        return
    if not tid:
        _panel_send(conn, {'type': 'result', 'ok': False, 'msg': '目标QQ/群号为空'})
        return
    try:
        if tt == 'group':
            ob_call(ws, 'send_group_msg', {'group_id': int(tid) if tid.isdigit() else tid, 'message': text})
        else:
            ob_call(ws, 'send_private_msg', {'user_id': int(tid) if tid.isdigit() else tid, 'message': text})
        _panel_send(conn, {'type': 'result', 'ok': True, 'msg': '已发送'})
    except Exception as e:
        _panel_send(conn, {'type': 'result', 'ok': False, 'msg': '发送失败: ' + str(e)[:120]})

def panel_client_loop(conn):
    try:
        _panel_send(conn, {'type': 'history', 'lines': CHAT_RING[-300:]})
        buf = b''
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            buf += chunk
            while b'\n' in buf:
                line, buf = buf.split(b'\n', 1)
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line.decode('utf-8', 'replace'))
                except Exception:
                    continue
                try:
                    panel_handle_cmd(conn, obj)
                except Exception:
                    pass
    except Exception:
        pass
    finally:
        with PANEL_LOCK:
            if conn in PANEL_CLIENTS:
                PANEL_CLIENTS.remove(conn)
        try:
            conn.close()
        except Exception:
            pass

def panel_status_loop():
    while True:
        panel_broadcast({'type': 'status', 'connected': bool(RUNTIME.get('connected')),
                         'uptime': int(time.time() - RUNTIME.get('start_time', time.time()))})
        time.sleep(1)

def start_panel_server():
    try:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(('127.0.0.1', PANEL_PORT))
        srv.listen(4)
    except Exception as e:
        out(u'[panel] 控制端口 %d 绑定失败(可能已被占用): %s' % (PANEL_PORT, str(e)[:100]))
        return
    out(u'[panel] 发送窗口控制端口已启动: 127.0.0.1:%d' % PANEL_PORT)
    t = threading.Thread(target=panel_status_loop)
    t.daemon = True
    t.start()
    while True:
        try:
            conn, addr = srv.accept()
            with PANEL_LOCK:
                PANEL_CLIENTS.append(conn)
            th = threading.Thread(target=panel_client_loop, args=(conn,))
            th.daemon = True
            th.start()
        except Exception:
            time.sleep(1)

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
            if 'post_type' not in ev and 'echo' in ev:
                _resolve_echo(ev)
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
        RUNTIME['connected'] = False
        RUNTIME['ws'] = None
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
        RUNTIME['ws'] = ws
        RUNTIME['connected'] = True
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
        RUNTIME['ws'] = None
        RUNTIME['connected'] = False
        out(u'连接断开, 5秒后重连...')
        time.sleep(5)

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    use = os.path.join(here, 'use')
    if not os.path.isdir(use):
        os.makedirs(use)
    up = os.path.join(use, 'uploads')
    if not os.path.isdir(up):
        os.makedirs(up)
    USE_DIR[0] = os.path.realpath(use)
    out(u'[computer use] 工作区: %s' % USE_DIR[0])
    threading.Thread(target=start_panel_server, daemon=True).start()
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
