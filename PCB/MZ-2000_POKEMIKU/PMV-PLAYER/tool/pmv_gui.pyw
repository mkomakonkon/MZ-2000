# -*- coding: utf-8 -*-
"""
pmv_gui.pyw  -  動画・画像と PMM の曲から PMV データ (MZ-2000 の EMM に入れる) を作る
                                                作成日: 2026-12-22 / 更新日: 2026-12-24
  必要: pip install opencv-python numpy pillow tkinterdnd2 av
"""
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import cv2
import numpy as np
from PIL import Image, ImageTk

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
sys.path.insert(0, HERE)
import pmv_core as core
import pmv_sound as snd
import pmv_video as vid
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
except Exception:
    TkinterDnD = None

CONF = os.path.join(HERE, "pmv_gui.json")
CW, CH = 512, 384
S = CW / 640.0
MOVIE = [("動画・画像", "*.mp4 *.avi *.mkv *.mov *.wmv *.webm *.gif *.png *.jpg *.jpeg *.bmp *.webp"), ("すべて", "*.*")]
COLORS = {"白": 7, "緑": 4, "水色": 5, "黄": 6}


class App(object):
    def __init__(self, root):
        self.root = root
        root.title("PMV 変換 V0.3  -  MZ-2000 の EMM で動画とポケミク")
        self.layers, self.sel, self.song, self.songpath = [], None, None, ""
        self.t, self.playing, self.job, self.polytmp = 0.0, False, None, []
        self.loading, self.drag, self.q = False, None, queue.Queue()
        self.cancel = False
        self.player, self.songy, self.audio = snd.Player(), (None, None), {}     # audio = 動画の音 (ファイルごと)
        self.sq, self.busy, self.rejob, self.ptop, self.setting = queue.Queue(), False, None, 0.0, False
        self.conf = {}
        try:
            self.conf = json.load(open(CONF, encoding="utf-8"))
        except Exception:
            pass
        self.build_ui()
        if TkinterDnD:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", lambda e: self.add_paths(root.tk.splitlist(e.data)))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def close(self):
        self.playing = False; self.player.stop(); self.root.destroy()

    # ------------------------------------------------------------ 画面
    def build_ui(self):
        r = self.root
        top = ttk.Frame(r); top.pack(fill="x", padx=6, pady=4)
        for txt, cmd in (("動画・画像を追加", self.ask_media), ("連番フォルダを追加", self.ask_folder),
                         ("曲 (PMM-*)", self.ask_song), ("作業を開く", self.open_proj), ("作業を保存", self.save_proj)):
            ttk.Button(top, text=txt, command=cmd).pack(side="left", padx=2)
        self.lsong = ttk.Label(top, text="曲: なし (映像だけ)"); self.lsong.pack(side="left", padx=10)

        mid = ttk.Frame(r); mid.pack(padx=6)
        a = ttk.LabelFrame(mid, text="素材 (選んでいるレイヤー)"); a.grid(row=0, column=0, padx=3)
        b = ttk.LabelFrame(mid, text="できあがり (ドラッグで移動、右下の■で大きさ、ホイールで拡大縮小)"); b.grid(row=0, column=1, padx=3)
        self.cs = tk.Canvas(a, width=CW, height=CH, bg="#303030", highlightthickness=0); self.cs.pack()
        self.co = tk.Canvas(b, width=CW, height=CH, bg="#000000", highlightthickness=0); self.co.pack()
        m = ttk.Frame(a); m.pack(fill="x")
        self.mode = tk.StringVar(value="rect")
        for txt, v in (("四角で切り取り", "rect"), ("囲んで切り抜き", "poly"), ("透明にする色を拾う", "pick")):
            ttk.Radiobutton(m, text=txt, value=v, variable=self.mode, command=self.mode_changed).pack(side="left", padx=3)
        ttk.Button(m, text="元に戻す", command=self.reset_crop).pack(side="right")
        self.lhint = ttk.Label(b, text=""); self.lhint.pack(anchor="w")
        self.cs.bind("<Button-1>", self.s_down); self.cs.bind("<B1-Motion>", self.s_move)
        self.cs.bind("<ButtonRelease-1>", self.s_up); self.cs.bind("<Button-3>", self.s_close)
        self.co.bind("<Button-1>", self.o_down); self.co.bind("<B1-Motion>", self.o_move)
        self.co.bind("<MouseWheel>", lambda e: self.o_scale(1.05 if e.delta > 0 else 1 / 1.05))

        tl = ttk.Frame(r); tl.pack(fill="x", padx=6, pady=2)
        self.bplay = ttk.Button(tl, text="▶ 再生", width=8, command=self.toggle); self.bplay.pack(side="left")
        self.scale = ttk.Scale(tl, from_=0, to=10, command=self.seek); self.scale.pack(side="left", fill="x", expand=True, padx=4)
        self.ltime = ttk.Label(tl, text="0.00 秒", width=18); self.ltime.pack(side="left")
        for txt, d in (("−5 秒", -5), ("+5 秒", 5)):
            ttk.Button(tl, text=txt, width=6, command=lambda d=d: self.jump(d)).pack(side="left")

        sy = ttk.LabelFrame(r, text="曲と絵を合わせる (再生したまま押せます)"); sy.pack(fill="x", padx=6, pady=2)
        self.bauto = ttk.Button(sy, text="自動で合わせる", command=self.auto); self.bauto.pack(side="left", padx=4, pady=2)
        ttk.Label(sy, text="  絵を").pack(side="left")
        for txt, d in (("0.5 遅く", -0.5), ("0.05 遅く", -0.05), ("0.05 早く", 0.05), ("0.5 早く", 0.5)):
            ttk.Button(sy, text=txt, width=9, command=lambda d=d: self.nudge(d)).pack(side="left", padx=1)
        self.lsync = ttk.Label(sy, text="", width=30); self.lsync.pack(side="left", padx=8)
        ttk.Label(sy, text="鳴らす音").pack(side="left")
        self.snd = tk.StringVar(value="曲")
        w = ttk.Combobox(sy, textvariable=self.snd, values=["曲", "動画の音", "両方", "なし"], width=9, state="readonly")
        w.pack(side="left", padx=4); w.bind("<<ComboboxSelected>>", lambda e: self.restart())

        bot = ttk.Frame(r); bot.pack(fill="x", padx=6, pady=2)
        f1 = ttk.LabelFrame(bot, text="レイヤー (下にあるほど手前)"); f1.pack(side="left", fill="y")
        self.lb = tk.Listbox(f1, width=26, height=8, exportselection=False); self.lb.pack(padx=3)
        self.lb.bind("<<ListboxSelect>>", lambda e: self.pick_layer())
        g = ttk.Frame(f1); g.pack()
        for txt, cmd in (("奥へ", lambda: self.order(-1)), ("手前へ", lambda: self.order(1)),
                         ("複製", self.dup), ("削除", self.delete)):
            ttk.Button(g, text=txt, width=6, command=cmd).pack(side="left")

        f2 = ttk.LabelFrame(bot, text="選んでいるレイヤーの設定"); f2.pack(side="left", fill="both", padx=4)
        self.v = {}

        def num(row, col, key, label, lo, hi, step):
            ttk.Label(f2, text=label).grid(row=row, column=col, sticky="e", padx=2)
            v = self.v[key] = tk.StringVar()
            w = ttk.Spinbox(f2, textvariable=v, from_=lo, to=hi, increment=step, width=8)
            w.grid(row=row, column=col + 1, sticky="w", pady=1)
            v.trace_add("write", lambda *_: self.prop_changed())

        def combo(row, col, key, label, vals):
            ttk.Label(f2, text=label).grid(row=row, column=col, sticky="e", padx=2)
            v = self.v[key] = tk.StringVar()
            ttk.Combobox(f2, textvariable=v, values=vals, width=13, state="readonly").grid(row=row, column=col + 1, sticky="w")
            v.trace_add("write", lambda *_: self.prop_changed())

        def check(row, col, key, label):
            v = self.v[key] = tk.BooleanVar()
            ttk.Checkbutton(f2, text=label, variable=v, command=self.prop_changed).grid(row=row, column=col, columnspan=2, sticky="w")
        num(0, 0, "start", "曲の何秒から出す", -600, 3600, 0.1)
        num(1, 0, "src_in", "素材の何秒から使う", 0, 36000, 0.1)
        num(2, 0, "length", "使う長さ 秒 (0=最後まで)", 0, 36000, 0.5)
        num(3, 0, "seq_fps", "連番の 1 秒のコマ数", 1, 120, 1)
        check(4, 0, "loop", "くり返す"); check(5, 0, "show", "表示する")
        combo(0, 2, "method", "白黒にする方法", ["明るさ", "線画", "網点"])
        num(1, 2, "thr", "境目 (0-255)", 0, 255, 4)
        check(2, 2, "invert", "白黒を反転")
        combo(3, 2, "key", "背景を透明に", ["なし", "黒を透明", "白を透明", "拾った色を透明"])
        num(4, 2, "tol", "透明の範囲 (0-255)", 0, 255, 4)
        num(5, 2, "edge", "黒いふち (0-6)", 0, 6, 1)
        ttk.Button(f2, text="画面いっぱいに置く", command=self.fit).grid(row=6, column=2, columnspan=2, sticky="we")

        f3 = ttk.LabelFrame(bot, text="出力"); f3.pack(side="left", fill="both", expand=True)
        self.o = {}

        def out(row, key, label, val, vals=None, w=12):
            ttk.Label(f3, text=label).grid(row=row, column=0, sticky="e", padx=2)
            v = self.o[key] = tk.StringVar(value=val)
            if vals:
                ttk.Combobox(f3, textvariable=v, values=vals, width=w, state="readonly").grid(row=row, column=1, sticky="w")
            else:
                ttk.Entry(f3, textvariable=v, width=w + 2).grid(row=row, column=1, sticky="w")
        out(0, "title", "名前 (英数字)", "TEST")
        out(1, "secs", "長さ 秒 (0=自動)", "0")
        out(2, "fps", "1 秒のコマ数", "15", ["5", "7.5", "10", "12", "15", "20", "30"])
        out(3, "planes", "描き方", "2 面切替", ["2 面切替", "1 面"])
        out(4, "color", "VGA の色", "白", list(COLORS))
        out(5, "margin", "速さの余裕", str(self.conf.get("margin", 1.2)))
        ttk.Label(f3, text="ミクの音量 (伴奏より dB)").grid(row=6, column=0, sticky="e", padx=2)
        self.o["vocal"] = tk.StringVar(value="0")   # 0 = 曲データのまま。最大で足りない分は伴奏を下げる
        ttk.Spinbox(f3, textvariable=self.o["vocal"], from_=-12, to=18, increment=1, width=5).grid(row=6, column=1, sticky="w")
        ttk.Label(f3, text="picotool.exe").grid(row=7, column=0, sticky="e")
        ttk.Button(f3, text="場所を選ぶ", command=self.ask_pico).grid(row=7, column=1, sticky="w")
        self.bgo = ttk.Button(f3, text="変換する", command=self.go); self.bgo.grid(row=8, column=0, columnspan=2, sticky="we", pady=2)
        self.pb = ttk.Progressbar(f3, maximum=1.0); self.pb.grid(row=9, column=0, columnspan=2, sticky="we")
        self.lmsg = ttk.Label(r, text="動画・画像と PMM の曲を この窓にドラッグ＆ドロップしてください", anchor="w", relief="sunken")
        self.lmsg.pack(fill="x", side="bottom")

    # ------------------------------------------------------------ 読み込み
    def ask_media(self):
        self.add_paths(filedialog.askopenfilenames(filetypes=MOVIE))

    def ask_folder(self):
        p = filedialog.askdirectory()
        if p:
            self.add_paths([p])

    def ask_song(self):
        p = filedialog.askopenfilename(filetypes=[("PMM の曲", "*.mzt *.pmm"), ("すべて", "*.*")])
        if p:
            self.add_paths([p])

    def add_paths(self, paths):
        for p in paths:
            try:
                low = p.lower()
                if low.endswith((".mzt", ".pmm")):
                    self.song, self.songpath = core.load_pmm(p), p
                    self.lsong["text"] = "曲: %s  %s BPM  %.1f 秒" % (self.song.name, self.song.bpm or "?", self.song.seconds())
                    if self.o["title"].get() == "TEST" and self.song.name:
                        self.o["title"].set(self.song.name)
                elif low.endswith(".pmvproj"):
                    self.load_proj(p)
                else:
                    self.layers.append(vid.Layer(dict(path=p)))
                    self.sel = len(self.layers) - 1
            except Exception as e:
                messagebox.showerror("読み込めません", "%s\n\n%s" % (p, e))
        self.update_list()

    def update_list(self):
        self.lb.delete(0, "end")
        for L in self.layers:
            self.lb.insert("end", ("" if L.show else "(非表示) ") + L.name)
        if self.sel is not None and self.layers:
            self.sel = min(self.sel, len(self.layers) - 1)
            self.lb.selection_set(self.sel)
        else:
            self.sel = None
        self.show_props()
        self.scale.configure(to=max(1.0, self.total()))
        self.refresh()

    def total(self):
        try:
            s = float(self.o["secs"].get() or 0)
        except ValueError:
            s = 0
        if s > 0:
            return s
        if self.song:
            return self.song.seconds()
        e = [0.0]
        for L in self.layers:
            if L.src.still:
                e.append(L.start + (L.length or 5))
            else:
                d = L.src.dur - L.src_in
                e.append(L.start + (min(d, L.length) if L.length else d))
        return max(e)

    def cur(self):
        return self.layers[self.sel] if self.sel is not None and self.sel < len(self.layers) else None

    def pick_layer(self):
        s = self.lb.curselection()
        if s:
            self.sel = s[0]; self.polytmp = []
            self.show_props(); self.restart(); self.refresh()

    def show_props(self):
        L = self.cur()
        self.loading = True
        for k, v in self.v.items():
            if L:
                x = getattr(L, k)
                v.set(x if isinstance(x, (bool, str)) else ("%g" % x))
        self.loading = False

    def prop_changed(self):
        L = self.cur()
        if self.loading or not L:
            return
        for k, v in self.v.items():
            old = getattr(L, k)
            try:
                x = v.get()
                if isinstance(old, bool):
                    x = bool(x)
                elif not isinstance(old, str):
                    x = float(x)
                    if k in ("thr", "tol", "edge"):
                        x = int(max(0, min(6 if k == "edge" else 255, x)))
                    if k == "seq_fps":
                        if x <= 0:
                            continue
                        if os.path.isdir(L.path) and x != old:
                            L.src.fps = x; L.src.dur = L.src.n / x; L.src.last = (-1, None)
                setattr(L, k, x)
            except (ValueError, tk.TclError):
                pass
        i = self.sel
        self.lb.delete(i); self.lb.insert(i, ("" if L.show else "(非表示) ") + L.name); self.lb.selection_set(i)
        self.scale.configure(to=max(1.0, self.total()))
        self.restart()
        self.refresh()

    def order(self, d):
        i = self.sel
        if i is None or not 0 <= i + d < len(self.layers):
            return
        self.layers[i], self.layers[i + d] = self.layers[i + d], self.layers[i]
        self.sel = i + d; self.update_list()

    def dup(self):
        if self.cur():
            self.layers.insert(self.sel + 1, vid.Layer(json.loads(json.dumps(self.cur().todict()))))
            self.sel += 1; self.update_list()

    def delete(self):
        if self.cur():
            del self.layers[self.sel]
            self.sel = max(0, self.sel - 1) if self.layers else None
            self.update_list()

    def fit(self):
        if self.cur():
            self.cur().fit(); self.refresh()

    # ------------------------------------------------------------ 素材の側
    def view(self):
        """素材を 512x384 に収める (倍率, 左, 上)"""
        s = self.cur().src
        k = min(CW / float(s.w), CH / float(s.h))
        return k, (CW - s.w * k) / 2, (CH - s.h * k) / 2

    def s_xy(self, e):
        k, ox, oy = self.view(); s = self.cur().src
        return max(0, min(s.w, (e.x - ox) / k)), max(0, min(s.h, (e.y - oy) / k))

    def mode_changed(self):
        self.polytmp = []
        self.lmsg["text"] = {"rect": "素材の上をドラッグすると、四角で切り取ります",
                             "poly": "キャラのまわりを順にクリックし、右クリックで閉じます (囲んだ形は動きません)",
                             "pick": "透明にしたい背景の色をクリックしてください"}[self.mode.get()]
        self.refresh()

    def s_down(self, e):
        L = self.cur()
        if not L:
            return
        x, y = self.s_xy(e)
        if self.mode.get() == "rect":
            self.drag = (x, y)
        elif self.mode.get() == "poly":
            self.polytmp.append([int(x), int(y)]); self.draw_src()
        else:
            st = L.srctime(self.t)
            im = L.src.get(st if st is not None else L.src_in)
            c = im[min(L.src.h - 1, int(y)), min(L.src.w - 1, int(x))][:3]
            L.keycol = [int(v) for v in c]; L.key = "拾った色を透明"
            self.show_props(); self.refresh()

    def s_move(self, e):
        if self.drag and self.cur() and self.mode.get() == "rect":
            x, y = self.s_xy(e); x0, y0 = self.drag
            k, ox, oy = self.view()
            self.cs.delete("tmp")
            self.cs.create_rectangle(ox + x0 * k, oy + y0 * k, ox + x * k, oy + y * k, outline="#ffff00", tags="tmp")

    def s_up(self, e):
        L = self.cur()
        if self.drag and L and self.mode.get() == "rect":
            x, y = self.s_xy(e); x0, y0 = self.drag
            a, b, c, d = int(min(x, x0)), int(min(y, y0)), int(abs(x - x0)), int(abs(y - y0))
            if c >= 8 and d >= 8:
                self.recrop(L, [a, b, c, d]); L.poly = []
        self.drag = None; self.refresh()

    def recrop(self, L, crop):
        """切り取っても 絵の大きさと場所が変わらないように置き直す"""
        sx, sy = L.pos[2] / float(L.crop[2]), L.pos[3] / float(L.crop[3])
        L.pos = [L.pos[0] + (crop[0] - L.crop[0]) * sx, L.pos[1] + (crop[1] - L.crop[1]) * sy, crop[2] * sx, crop[3] * sy]
        L.crop = crop

    def s_close(self, e):
        L = self.cur()
        if L and self.mode.get() == "poly" and len(self.polytmp) >= 3:
            xs, ys = [p[0] for p in self.polytmp], [p[1] for p in self.polytmp]
            self.recrop(L, [min(xs), min(ys), max(8, max(xs) - min(xs)), max(8, max(ys) - min(ys))])
            L.poly = self.polytmp
        self.polytmp = []; self.refresh()

    def reset_crop(self):
        L = self.cur()
        if L:
            self.recrop(L, [0, 0, L.src.w, L.src.h]); L.poly = []; self.polytmp = []
            self.refresh()

    # ------------------------------------------------------------ できあがりの側
    def o_down(self, e):
        L = self.cur()
        if not L:
            return
        x, y, w, h = [v * S for v in L.pos]
        self.odrag = ("size" if abs(e.x - x - w) < 12 and abs(e.y - y - h) < 12 else "move", e.x, e.y, list(L.pos))

    def o_move(self, e):
        L = self.cur()
        if not L or not getattr(self, "odrag", None):
            return
        k, x0, y0, p = self.odrag
        if k == "move":
            L.pos = [p[0] + (e.x - x0) / S, p[1] + (e.y - y0) / S, p[2], p[3]]
        else:
            f = max(0.03, (p[2] + (e.x - x0) / S) / p[2])
            L.pos = [p[0], p[1], p[2] * f, p[3] * f]
        self.refresh()

    def o_scale(self, f):
        L = self.cur()
        if L:
            x, y, w, h = L.pos
            L.pos = [x - w * (f - 1) / 2, y - h * (f - 1) / 2, w * f, h * f]
            self.refresh()

    # ------------------------------------------------------------ 描画
    def refresh(self):
        if self.job is None:
            self.job = self.root.after(15, self.redraw)

    def redraw(self):
        self.job = None
        try:
            self.draw_src()
            b = vid.compose(self.layers, self.t)
            im = np.zeros((200, 640, 3), np.uint8); im[b] = (255, 255, 255)
            im = cv2.resize(im, (CW, CH), interpolation=cv2.INTER_AREA)
            self.po = ImageTk.PhotoImage(Image.fromarray(im))
            self.co.delete("all"); self.co.create_image(0, 0, image=self.po, anchor="nw")
            L = self.cur()
            if L and not self.playing:
                x, y, w, h = [v * S for v in L.pos]
                self.co.create_rectangle(x, y, x + w, y + h, outline="#00c0ff", dash=(4, 3))
                self.co.create_rectangle(x + w - 5, y + h - 5, x + w + 5, y + h + 5, fill="#00c0ff")
        except Exception as e:
            self.lmsg["text"] = "表示できません: %s" % e
        self.ltime["text"] = "%.2f / %.1f 秒" % (self.t, self.total())
        L = self.cur()
        self.lsync["text"] = "" if not L or L.src.still else "曲の 0 秒 = 動画の %.2f 秒" % (L.src_in - L.start)

    def draw_src(self):
        self.cs.delete("all")
        L = self.cur()
        if not L:
            return
        st = L.srctime(self.t)
        im = L.src.get(st if st is not None else L.src_in)
        if im is None:
            return
        k, ox, oy = self.view()
        im = cv2.resize(im[:, :, :3], (max(1, int(L.src.w * k)), max(1, int(L.src.h * k))), interpolation=cv2.INTER_AREA)
        self.ps = ImageTk.PhotoImage(Image.fromarray(im[:, :, ::-1]))
        self.cs.create_image(ox, oy, image=self.ps, anchor="nw")
        x, y, w, h = L.crop
        self.cs.create_rectangle(ox + x * k, oy + y * k, ox + (x + w) * k - 1, oy + (y + h) * k - 1, outline="#ffff00")
        for pts, col in ((L.poly, "#00ff00"), (self.polytmp, "#ff8000")):
            if len(pts) >= 2:
                xy = [c for p in pts + ([pts[0]] if pts is L.poly else []) for c in (ox + p[0] * k, oy + p[1] * k)]
                self.cs.create_line(*xy, fill=col, width=2)
            elif pts:
                a, b = ox + pts[0][0] * k, oy + pts[0][1] * k
                self.cs.create_oval(a - 3, b - 3, a + 3, b + 3, fill=col)
        if st is None:
            self.cs.create_text(8, 8, text="この時刻では出ていません", fill="#ff6060", anchor="nw")

    # ------------------------------------------------------------ 再生 (曲や動画の音も鳴らす)
    def seek(self, v):
        if self.setting:
            return
        self.t = float(v)
        if self.playing:
            self.restart(self.t)
        self.refresh()

    def jump(self, d):
        self.t = max(0.0, min(self.total() - 0.1, self.t + d))
        self.set_scale()
        if self.playing:
            self.restart(self.t)
        self.refresh()

    def set_scale(self):
        self.setting = True; self.scale.set(self.t); self.setting = False

    def toggle(self):
        if self.playing:
            self.playing = False
            self.player.stop(); self.bplay["text"] = "▶ 再生"
            self.set_scale(); self.refresh()
        else:
            self.prepare(lambda: (self.start_sound(self.t), self.step()))

    def restart(self, t=None):
        """再生中に 位置やずれが変わった時、音を出し直す (続けて押された時は 1 回にまとめる)"""
        if not self.playing:
            return
        if self.rejob:
            self.root.after_cancel(self.rejob)
        self.seekto = t if t is not None else getattr(self, "seekto", None)

        def f():
            self.rejob = None
            q, self.seekto = self.seekto, None
            if self.playing:
                self.prepare(lambda: self.playing and self.start_sound(self.now() if q is None else q))
        self.rejob = self.root.after(120, f)

    def now(self):
        return self.ptop + self.player.pos()

    def movie(self):
        """選んでいるレイヤーの動画 (絵や連番なら None)"""
        L = self.cur()
        return None if not L or L.src.still or os.path.isdir(L.path) else L

    def prepare(self, then, movie=None):
        """要る音を裏で用意してから then() を呼ぶ"""
        L, song = self.movie(), self.song
        if movie is None:
            movie = self.snd.get() in ("動画の音", "両方")
        path = L.path if movie and L and L.path not in self.audio else None
        if (not song or self.songy[0] is song) and not path:
            then()
            return
        if self.busy:
            return
        self.busy = True
        self.lmsg["text"] = "音を用意しています..."

        def work():
            err = ""
            try:
                if song and self.songy[0] is not song:
                    self.songy = (song, snd.synth(song))
            except Exception as e:
                err, self.songy = "曲の音を作れません: %s" % e, (song, None)
            if path:
                try:
                    self.audio[path] = snd.movie_audio(path)
                    if self.audio[path] is None:
                        err = "この動画には音が入っていません"
                except ImportError:
                    self.audio[path], err = None, "動画の音を読む部品 (av) がありません"
                except Exception as e:
                    self.audio[path], err = None, "動画の音を読めません: %s" % e
            self.sq.put(lambda: (self.lmsg.configure(text=err), then()))
        threading.Thread(target=work, daemon=True).start()
        self.wait()

    def wait(self):
        try:
            f = self.sq.get_nowait()
        except queue.Empty:
            self.root.after(50, self.wait)
            return
        self.busy = False
        f()

    def mix(self, t):
        """時刻 t から終わりまでの音"""
        n, R, k = int(max(0, self.total() - t) * snd.RATE), snd.RATE, self.snd.get()
        y = np.zeros(n, np.float32)
        s = self.songy[1] if self.song and self.songy[0] is self.song else None
        if s is not None and k in ("曲", "両方"):
            q = s[int(t * R):][:n]
            y[:len(q)] += q * (0.55 if k == "両方" else 0.9)
        L = self.movie()
        a = self.audio.get(L.path) if L else None
        if a is not None and k in ("動画の音", "両方"):
            i, j = int((L.start - t) * R), int(L.src_in * R)    # 出る所 (音の並びの中), 動画の中の場所
            if i < 0:
                i, j = 0, j - i
            q = a[j:]
            if L.length:
                q = q[:max(0, int((L.start + L.length - max(t, L.start)) * R))]
            q = q[:max(0, n - i)]
            y[i:i + len(q)] += q * (0.55 if k == "両方" else 0.9)
        return y

    def start_sound(self, t):
        if t >= self.total():
            t = 0.0
        y = None if self.snd.get() == "なし" else self.mix(t)
        self.playing, self.ptop, self.t = True, t, t
        self.bplay["text"] = "■ 停止"
        if y is not None and not self.player.play(y):
            self.lmsg["text"] = "音を鳴らせません (スピーカーの設定を確かめてください)。絵だけ再生します"
        elif y is None:
            self.player.play(None)                  # 時計だけ動かす

    def step(self):
        if not self.playing:
            return
        if not self.rejob:
            self.t = self.now()
            if self.t >= self.total():
                self.start_sound(0.0)
            self.set_scale()
        self.redraw()
        self.root.after(15, self.step)

    # ------------------------------------------------------------ 曲と絵を合わせる
    def set_shift(self, L, d, keep=False):
        """曲の 0 秒 = 動画の d 秒 にする。keep = 途中から出すレイヤーは 出る時刻を変えない"""
        if L.start > 0 and L.start + d >= 0 and (keep or L.src_in > 0):
            L.src_in = round(L.start + d, 3)
        else:
            L.src_in, L.start = round(max(0.0, d), 3), round(max(0.0, -d), 3)
        self.show_props(); self.scale.configure(to=max(1.0, self.total()))
        self.restart(); self.refresh()

    def nudge(self, d):
        L = self.cur()
        if L and not L.src.still:
            self.set_shift(L, L.src_in - L.start + d)

    def auto(self):
        L = self.movie()
        if not self.song or not L:
            messagebox.showinfo("自動で合わせる", "動画と PMM の曲の両方を入れて、合わせたい動画のレイヤーを選んでください")
            return
        if self.busy:
            return
        self.prepare(lambda: self.auto2(L, self.song), movie=True)

    def auto2(self, L, song):
        a, y = self.audio.get(L.path), self.songy[1]
        if a is None or y is None:
            messagebox.showinfo("自動で合わせる", (self.lmsg["text"] or "動画の音がありません")
                                + "\n\n自動では合わせられません。再生しながら「遅く」「早く」で合わせてください")
            return
        self.busy = True
        self.bauto["state"] = "disabled"; self.lmsg["text"] = "曲と動画の音を比べています..."

        def work():
            try:
                r = snd.align(y, a)
            except Exception as e:
                r = e
            self.sq.put(lambda: self.auto3(L, song, r))
        threading.Thread(target=work, daemon=True).start()
        self.wait()

    def auto3(self, L, song, r):
        self.bauto["state"] = "normal"; self.lmsg["text"] = ""
        if isinstance(r, Exception):
            messagebox.showerror("自動で合わせる", "計算できませんでした: %s" % r)
            return
        d, k, sure = r
        if L not in self.layers or song is not self.song:
            return
        if sure < 7:
            messagebox.showwarning("自動で合わせる", "合う場所がはっきりしないので、変えませんでした。\n"
                                   "(曲と動画の音が違う曲、短い動画、アレンジが大きく違う時に起きます)\n\n"
                                   "再生しながら「遅く」「早く」で合わせてください")
            return
        self.set_shift(L, d, keep=True)
        msg = "合わせました: 曲の 0 秒 = 動画の %.2f 秒" % d
        if abs(k - 1) * song.seconds() > 0.15:
            bpm = "%.1f" % (float(song.bpm) / k) if song.bpm else "今の %.4f 倍" % (1 / k)
            msg += ("\n\nただし、テンポが %.1f%% 違うので、だんだんずれます (終わりで約 %.1f 秒)。\n"
                    "MIDI のテンポを %s BPM にして、smf2pmm で変換し直してください"
                    % (abs(k - 1) * 100, abs(k - 1) * song.seconds(), bpm))
            messagebox.showwarning("自動で合わせる", msg)
        else:
            msg += "。テンポも合っています。「▶ 再生」で確かめてください"
        self.lmsg["text"] = msg.replace("\n", " ")

    # ------------------------------------------------------------ 作業の保存
    def todict(self):
        return dict(song=self.songpath, out={k: v.get() for k, v in self.o.items()}, layers=[L.todict() for L in self.layers])

    def save_proj(self):
        p = filedialog.asksaveasfilename(defaultextension=".pmvproj", filetypes=[("PMV の作業", "*.pmvproj")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self.todict(), f, ensure_ascii=False, indent=1)
            self.lmsg["text"] = "保存しました: " + p

    def open_proj(self):
        p = filedialog.askopenfilename(filetypes=[("PMV の作業", "*.pmvproj")])
        if p:
            try:
                self.load_proj(p)
            except Exception as e:
                messagebox.showerror("開けません", str(e))
            self.update_list()

    def load_proj(self, p):
        d = json.load(open(p, encoding="utf-8"))
        layers = [vid.Layer(x) for x in d["layers"]]
        self.layers, self.sel = layers, 0 if layers else None
        self.o["vocal"].set("0")                    # (前の版の作業には入っていない)
        for k, v in d.get("out", {}).items():
            if k in self.o:
                self.o[k].set(v)
        if d.get("song"):
            self.add_paths([d["song"]])

    def ask_pico(self):
        p = filedialog.askopenfilename(title="picotool.exe を選ぶ", filetypes=[("picotool.exe", "picotool.exe"), ("すべて", "*.*")])
        if p:
            self.conf["picotool"] = os.path.normpath(p); self.save_conf()
            self.lmsg["text"] = "picotool: " + self.conf["picotool"]

    def save_conf(self):
        try:
            json.dump(self.conf, open(CONF, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    # ------------------------------------------------------------ 変換
    def go(self):
        if self.bgo["text"] == "中止":
            self.cancel = True
            return
        if not self.layers and not self.song:   # 曲だけ (画面は黒) でもよい
            messagebox.showinfo("素材がありません", "動画・画像か PMM の曲を追加してください")
            return
        if self.playing:
            self.toggle()
        name = "".join(c for c in self.o["title"].get().upper() if c.isalnum() and ord(c) < 128 or c in "-_")[:15] or "NONAME"
        try:
            opt = dict(fps=float(self.o["fps"].get()), margin=float(self.o["margin"].get()),
                       planes=2 if self.o["planes"].get().startswith("2") else 1, color=COLORS[self.o["color"].get()], title=name)
            if not 1.0 <= opt["margin"] <= 5.0:
                raise ValueError
        except ValueError:
            messagebox.showerror("設定", "「速さの余裕」は 1.0 から 5.0 の数にしてください")
            return
        try:
            vocal = float(self.o["vocal"].get() or 0)
            if not -12 <= vocal <= 18:
                raise ValueError
        except ValueError:
            messagebox.showerror("設定", "「ミクの音量」は -12 から 18 の数にしてください")
            return
        d = filedialog.askdirectory(title="出力するフォルダ", initialdir=self.conf.get("outdir") or HERE)
        if not d:
            return
        self.conf["outdir"], self.conf["margin"] = d, opt["margin"]; self.save_conf()
        self.cancel = False
        self.bgo["text"] = "中止"
        spec, secs, song = [L.todict() for L in self.layers], self.total(), self.song
        threading.Thread(target=self.work, args=(spec, secs, song, vocal, opt, d, name), daemon=True).start()
        self.poll()

    def work(self, spec, secs, song, vocal, opt, d, name):
        try:
            layers = [vid.Layer(json.loads(json.dumps(x))) for x in spec]

            def prog(p):
                self.q.put(("p", p)); return not self.cancel
            vmsg = ""
            if song and vocal:
                song, vmsg = core.vocal_balance(song, vocal)
            data, info = core.build(lambda t: vid.pack(vid.compose(layers, t)), secs, song, progress=prog, **opt)
            core.decode(data)                       # 最後まで読めることを確かめる
            write_files(d, name, data, self.conf.get("picotool", "picotool.exe"))
            info["vocal"] = vmsg
            self.q.put(("ok", (name, info)))
        except Exception as e:
            self.q.put(("ng", str(e) or repr(e)))

    def poll(self):
        try:
            while True:
                k, v = self.q.get_nowait()
                if k == "p":
                    self.pb["value"] = v; self.lmsg["text"] = "変換中 %d%%" % (v * 100)
                    continue
                self.bgo["text"] = "変換する"; self.pb["value"] = 0
                if k == "ng":
                    self.lmsg["text"] = v; messagebox.showerror("変換できません", v)
                else:
                    name, i = v
                    msg = ("%s と PMV-%s.bin を作りました\n\n長さ %.1f 秒 / 平均 毎秒 %.1f コマ\n%.2f MB (%d / 32 スロット)"
                           % (core.mzt_name(name), name, i["seconds"], i["fps"], i["bytes"] / 1e6, i["slots"]))
                    if not self.layers:
                        msg += "\n曲だけのデータです (再生中の画面は黒)"
                    if i["dropped"] + i["late"]:
                        msg += "\n絵が重くて飛ばしたコマ %d、遅れて出るコマ %d" % (i["dropped"], i["late"])
                    if i["vocal"]:
                        msg += "\n音量: " + i["vocal"]
                    self.lmsg["text"] = msg.replace("\n", "  ")
                    messagebox.showinfo("できました", msg)
                return
        except queue.Empty:
            pass
        self.root.after(100, self.poll)


def write_files(d, name, data, picotool):
    if len(data) > core.SLOT * core.MAXSLOT:
        raise core.PmvError("大きすぎます")
    fn = "PMV-%s.bin" % name
    with open(os.path.join(d, fn), "wb") as f:
        f.write(data)
    with open(os.path.join(d, core.mzt_name(name)), "wb") as f:     # SD カードから書き込む形
        f.write(core.make_mzt(data, name))
    bat = ("@echo off\r\ncd /d \"%~dp0\"\r\n"
           "echo RP2350B を MZ-2000 から外し、BOOT を押しながら USB をつないでください\r\n"
           "echo EMM のスロット 0 から上書きします\r\npause\r\n"
           "\"" + picotool + "\" load -v -x " + fn + " -t bin -o 0x%08X\r\npause\r\n" % core.FLASH)
    with open(os.path.join(d, "PMV-%s_WRITE.bat" % name), "wb") as f:
        f.write(bat.encode("cp932", "replace"))


def main():
    global CW, CH, S
    root = TkinterDnD.Tk() if TkinterDnD else tk.Tk()
    h = root.winfo_screenheight() - (CH + 480) * root.winfo_fpixels("1i") / 96.0    # 低い画面では 絵を小さくする
    if h < 0:
        CH = max(210, int(CH + h) // 3 * 3); CW = CH * 4 // 3; S = CW / 640.0
    app = App(root)
    if len(sys.argv) > 1:
        app.add_paths(sys.argv[1:])
    root.mainloop()


if __name__ == "__main__":
    main()
