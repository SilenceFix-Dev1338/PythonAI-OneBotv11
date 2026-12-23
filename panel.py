# -*- coding: utf-8 -*-
# 独立发送消息窗口 (tkinter GUI, 纯标准库, 浅色主题)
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
        root.configure(bg="#f0f2f5")

        self.sock = None
        self.sock_lock = threading.Lock()
        self.alive = True
        self.connected = False
        self.target_items = []
        self.target_map = {}
        self.last_kind = None

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Light.TFrame", background="#f0f2f5")
        style.configure("Light.TLabel", background="#f0f2f5", foreground="#1f2328", font=("Microsoft YaHei", 10))
        style.configure("Dim.TLabel", background="#f0f2f5", foreground="#656d76", font=("Microsoft YaHei", 9))
        style.configure("Status.TLabel", background="#f0f2f5", foreground="#0969da", font=("Microsoft YaHei", 10))
        style.configure("Send.TButton", font=("Microsoft YaHei", 11, "bold"), padding=(6, 8))

        main = ttk.Frame(root, style="Light.TFrame")
        main.pack(fill="both", expand=True, padx=12, pady=12)

        left = ttk.Frame(main, style="Light.TFrame")
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))
        self.log = tk.Text(left, bg="#ffffff", fg="#1f2328", insertbackground="#1f2328",
                           relief="flat", highlightthickness=1, highlightbackground="#d0d7de",
                           wrap="word", font=("Consolas", 10), padx=10, pady=10, state="disabled")
        self.log.pack(fill="both", expand=True)

        hint = ttk.Label(left, text=u("Enter 发送  |  Ctrl+Enter 换行"), style="Dim.TLabel")
        hint.pack(anchor="w", pady=(6, 4))

        self.input = tk.Text(left, bg="#ffffff", fg="#1f2328", insertbackground="#1f2328",
                             relief="flat", highlightthickness=1, highlightbackground="#d0d7de",
                             highlightcolor="#0969da", height=4, wrap="word",
                             font=("Microsoft YaHei", 11), padx=10, pady=8)
        self.input.pack(fill="x")
        self.input.bind("<Return>", self.on_enter)
        self.input.bind("<Control-Return>", self.on_ctrl_enter)
        self.input.bind("<Control-KP_Enter>", self.on_ctrl_enter)

        right = ttk.Frame(main, style="Light.TFrame", width=280)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        row = ttk.Frame(right, style="Light.TFrame")
        row.pack(fill="x")
        self.kind = tk.StringVar(value="private")
        self.rb_private = tk.Radiobutton(row, text=u("私聊"), variable=self.kind, value="private",
                                         bg="#f0f2f5", fg="#1f2328", selectcolor="#ffffff",
                                         activebackground="#f0f2f5", activeforeground="#1f2328",
                                         font=("Microsoft YaHei", 10), command=self.on_kind_change)
        self.rb_group = tk.Radiobutton(row, text=u("群聊"), variable=self.kind, value="group",
                                       bg="#f0f2f5", fg="#1f2328", selectcolor="#ffffff",
                                       activebackground="#f0f2f5", activeforeground="#1f2328",
                                       font=("Microsoft YaHei", 10), command=self.on_kind_change)
        self.rb_private.pack(side="left")
        self.rb_group.pack(side="left", padx=(10, 0))

        trow = ttk.Frame(right, style="Light.TFrame")
        trow.pack(fill="x", pady=(10, 0))
        self.target_label = ttk.Label(trow, text=u("选择好友:"), style="Dim.TLabel")
        self.target_label.pack(anchor="w")
        self.target = tk.StringVar()
        self.combo = ttk.Combobox(trow, textvariable=self.target, state="normal",
                                  font=("Microsoft YaHei", 10), width=26)
        self.combo.pack(fill="x", pady=(4, 0), ipady=3)
        self.combo.bind("<<ComboboxSelected>>", self.on_pick)
        self.combo.bind("<Return>", lambda ev: self.doSend())

        self.send_btn = ttk.Button(right, text=u("发送"), style="Send.TButton", command=self.doSend)
        self.send_btn.pack(fill="x", pady=(12, 12))

        info = ttk.Frame(right, style="Light.TFrame")
        info.pack(fill="both", expand=True)
        self.uptime = ttk.Label(info, text=u("运行时间: --"), style="Status.TLabel")
        self.uptime.pack(anchor="w")
        self.conn = ttk.Label(info, text=u("onebot连接状态: 未连接"), style="Status.TLabel")
        self.conn.pack(anchor="w", pady=(6, 0))
        self.result = ttk.Label(info, text=u(""), style="Dim.TLabel", wraplength=250, justify="left")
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

    def on_kind_change(self):
        if self.kind.get() == "group":
            self.target_label.configure(text=u("选择群聊:"))
        else:
            self.target_label.configure(text=u("选择好友:"))
        self.target.set("")
        self.refresh_targets()

    def refresh_targets(self):
        if self.raw_send({"cmd": "targets", "kind": self.kind.get()}):
            self.set_result(u("正在获取列表..."))
        else:
            self.set_result(u("控制端口未连接, 请先启动 bot.py"))

    def on_pick(self, event=None):
        pass

    def resolve_target(self):
        val = self.target.get().strip()
        if not val:
            return ""
        if " | " in val:
            return val.rsplit(" | ", 1)[1].strip()
        if val in self.target_map:
            return self.target_map[val]
        return val

    def doSend(self):
        text = self.input.get("1.0", "end-1c").strip()
        if not text:
            self.set_result(u("消息为空"))
            return
        tid = self.resolve_target()
        if not tid:
            self.set_result(u("请选择目标好友/群聊"))
            return
        payload = {"cmd": "send", "target_type": self.kind.get(), "target_id": tid, "text": text}
        ok = self.raw_send(payload)
        if not ok:
            self.set_result(u("控制端口未连接, 请先启动 bot.py"))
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
        self.ui(lambda: self.result.configure(text=msg))

    def net_loop(self):
        while self.alive:
            s = None
            try:
                s = socket.create_connection(PANEL_ADDR, timeout=3)
                s.settimeout(None)
                with self.sock_lock:
                    self.sock = s
                self.connected = True
                self.ui(self._on_connect)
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

    def _on_connect(self):
        self.result.configure(text=u(""))
        self.refresh_targets()

    def _set_conn_off(self):
        self.conn.configure(text=u("onebot连接状态: 未连接"))

    def _append_line(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _apply_targets(self, items, err):
        self.target_items = items or []
        self.target_map = {}
        vals = []
        for it in self.target_items:
            nm = it.get("name") or ""
            iid = str(it.get("id") or "")
            if not iid:
                continue
            label = ("%s | %s" % (nm, iid)) if nm else iid
            self.target_map[label] = iid
            vals.append(label)
        self.combo["values"] = vals
        if err:
            self.result.configure(text=u("获取列表失败: ") + err)
        elif not vals:
            self.result.configure(text=u("列表为空 (检查协议端是否支持)") if self.connected else u(""))
        else:
            self.result.configure(text=u("已获取 %d 项" % len(vals)))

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
                was = self.connected
                if it.get("connected"):
                    self.conn.configure(text=u("onebot连接状态: 已连接"))
                    if not self._prev_conn_ok:
                        self._prev_conn_ok = True
                        self.refresh_targets()
                else:
                    self.conn.configure(text=u("onebot连接状态: 未连接"))
                    self._prev_conn_ok = False
            elif t == "targets":
                if it.get("kind") == self.kind.get():
                    self._apply_targets(it.get("items"), it.get("error", ""))
            elif t == "result":
                self.result.configure(text=u(it.get("msg", "")))
        if self.alive:
            self.root.after(60, self.poll)

    _prev_conn_ok = False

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
