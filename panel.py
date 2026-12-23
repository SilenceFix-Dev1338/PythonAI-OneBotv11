# -*- coding: utf-8 -*-
# 独立发送消息窗口 (tkinter GUI, 纯标准库)
import sys, os, json, socket, threading, time
try:
    import Tkinter as tk
    import ttk
except ImportError:
    import tkinter as tk
    from tkinter import ttk

PY2 = sys.version_info[0] == 2
PANEL_ADDR = ("127.0.0.1", 8765)

def u(s):
    if PY2 and isinstance(s, str) and not isinstance(s, unicode):
        try:
            return s.decode("utf-8")
        except Exception:
            return s.decode("gbk", "replace")
    return s

class PanelApp(object):
    def __init__(self, root):
        self.root = root
        root.title(u("QQ AI Bot — 发送窗口"))
        root.geometry("980x620")
        root.minsize(760, 480)
        root.configure(bg="#161b22")

        self.sock = None
        self.sock_lock = threading.Lock()
        self.connected = False
        self.alive = True

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Dark.TFrame", background="#161b22")
        style.configure("Dark.TLabel", background="#161b22", foreground="#c9d1d9", font=("Microsoft YaHei", 10))
        style.configure("Dim.TLabel", background="#161b22", foreground="#8b949e", font=("Microsoft YaHei", 9))
        style.configure("Status.TLabel", background="#161b22", foreground="#58a6ff", font=("Microsoft YaHei", 10))
        style.configure("Send.TButton", font=("Microsoft YaHei", 11, "bold"), padding=(6, 8))

        main = ttk.Frame(root, style="Dark.TFrame")
        main.pack(fill="both", expand=True, padx=12, pady=12)

        # left: chat log + input
        left = ttk.Frame(main, style="Dark.TFrame")
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))

        self.log = tk.Text(left, bg="#0d1117", fg="#e6edf3", insertbackground="#e6edf3",
                           relief="flat", wrap="word", font=("Consolas", 10),
                           padx=10, pady=10, state="disabled")
        self.log.pack(fill="both", expand=True)

        hint = ttk.Label(left, text=u("Enter 发送  |  Ctrl+Enter 换行"), style="Dim.TLabel")
        hint.pack(anchor="w", pady=(6, 4))

        self.input = tk.Text(left, bg="#0d1117", fg="#e6edf3", insertbackground="#e6edf3",
                             relief="flat", height=4, wrap="word", font=("Microsoft YaHei", 11),
                             padx=10, pady=8)
        self.input.pack(fill="x")
        self.input.bind("<Return>", self.on_enter)
        self.input.bind("<Control-Return>", self.on_ctrl_enter)
        self.input.bind("<Control-KP_Enter>", self.on_ctrl_enter)

        # right column
        right = ttk.Frame(main, style="Dark.TFrame", width=260)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        row = ttk.Frame(right, style="Dark.TFrame")
        row.pack(fill="x")
        self.kind = tk.StringVar(value="private")
        self.rb_private = tk.Radiobutton(row, text=u("私聊"), variable=self.kind, value="private",
                                         bg="#161b22", fg="#c9d1d9", selectcolor="#21262d",
                                         activebackground="#161b22", activeforeground="#e6edf3",
                                         font=("Microsoft YaHei", 10))
        self.rb_group = tk.Radiobutton(row, text=u("群聊"), variable=self.kind, value="group",
                                       bg="#161b22", fg="#c9d1d9", selectcolor="#21262d",
                                       activebackground="#161b22", activeforeground="#e6edf3",
                                       font=("Microsoft YaHei", 10))
        self.rb_private.pack(side="left")
        self.rb_group.pack(side="left", padx=(10, 0))

        trow = ttk.Frame(right, style="Dark.TFrame")
        trow.pack(fill="x", pady=(8, 0))
        ttk.Label(trow, text=u("目标QQ/群号:"), style="Dim.TLabel").pack(anchor="w")
        self.target = tk.Entry(trow, bg="#0d1117", fg="#e6edf3", insertbackground="#e6edf3",
                               relief="flat", font=("Consolas", 10), width=20)
        self.target.pack(fill="x", pady=(4, 0), ipady=5)

        self.send_btn = ttk.Button(right, text=u("发送"), style="Send.TButton", command=self.doSend)
        self.send_btn.pack(fill="x", pady=(12, 12))

        info = ttk.Frame(right, style="Dark.TFrame")
        info.pack(fill="both", expand=True)
        self.uptime = ttk.Label(info, text=u("运行时间: --"), style="Status.TLabel")
        self.uptime.pack(anchor="w")
        self.conn = ttk.Label(info, text=u("onebot连接状态: 未连接"), style="Status.TLabel")
        self.conn.pack(anchor="w", pady=(6, 0))
        self.result = ttk.Label(info, text=u(""), style="Dim.TLabel", wraplength=230, justify="left")
        self.result.pack(anchor="w", pady=(10, 0))

        self.input.focus_set()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.q = []
        self.q_lock = threading.Lock()
        threading.Thread(target=self.net_loop, daemon=True).start()
        self.root.after(60, self.poll)

    def on_enter(self, event):
        self.doSend()
        return "break"

    def on_ctrl_enter(self, event):
        self.input.insert("insert", "\n")
        return "break"

    def ui(self, fn):
        try:
            self.root.after(0, fn)
        except Exception:
            pass

    def doSend(self):
        text = self.input.get("1.0", "end-1c").strip()
        if not text:
            self.set_result(u("消息为空"))
            return
        tid = self.target.get().strip()
        if not tid:
            self.set_result(u("请填写目标QQ/群号"))
            return
        payload = {"cmd": "send", "target_type": self.kind.get(), "target_id": tid, "text": text}
        ok = self.raw_send(payload)
        if not ok:
            self.set_result(u("控制端口未连接, 请先启动 bot.py / gfbot.py"))
            return
        self.input.delete("1.0", "end")
        self.set_result(u("已提交发送..."))

    def raw_send(self, obj):
        with self.sock_lock:
            s = self.sock
        if s is None:
            return False
        try:
            s.sendall((json.dumps(obj) + "\n").encode("utf-8"))
            return True
        except Exception:
            return False

    def set_result(self, msg):
        self.ui(lambda: self.result.configure(text=u(msg)))

    def net_loop(self):
        while self.alive:
            s = None
            try:
                s = socket.create_connection(PANEL_ADDR, timeout=3)
                s.settimeout(None)
                with self.sock_lock:
                    self.sock = s
                self.connected = True
                self.ui(self._set_conn_on)
                buf = b""
                while self.alive:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if not line.strip():
                            continue
                        try:
                            obj = json.loads(line.decode("utf-8", "replace"))
                        except Exception:
                            continue
                        with self.q_lock:
                            self.q.append(obj)
            except Exception:
                pass
            with self.sock_lock:
                if self.sock is s:
                    self.sock = None
            self.connected = False
            self.ui(self._set_conn_off)
            try:
                if s:
                    s.close()
            except Exception:
                pass
            time.sleep(1.5)

    def _set_conn_on(self):
        self.result.configure(text=u(""))

    def _set_conn_off(self):
        self.conn.configure(text=u("onebot连接状态: 未连接"))

    def _append_line(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def poll(self):
        items = []
        with self.q_lock:
            if self.q:
                items = self.q
                self.q = []
        for it in items:
            t = it.get("type")
            if t == "history":
                self.log.configure(state="normal")
                self.log.delete("1.0", "end")
                for ln in it.get("lines", []):
                    self.log.insert("end", ln + "\n")
                self.log.see("end")
                self.log.configure(state="disabled")
            elif t == "line":
                self._append_line(it.get("line", ""))
            elif t == "status":
                up = it.get("uptime", 0)
                h = up // 3600
                m = (up % 3600) // 60
                s = up % 60
                self.uptime.configure(text=u("运行时间: %02d:%02d:%02d" % (h, m, s)))
                if it.get("connected"):
                    self.conn.configure(text=u("onebot连接状态: 已连接"))
                else:
                    self.conn.configure(text=u("onebot连接状态: 未连接"))
            elif t == "result":
                self.result.configure(text=u(it.get("msg", "")))
        if self.alive:
            self.root.after(60, self.poll)

    def close(self):
        self.alive = False
        try:
            self.sock.close()
        except Exception:
            pass
        self.root.destroy()

def main():
    root = tk.Tk()
    app = PanelApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
