# -*- coding: utf-8 -*-
"""
ATP-TUNER GUI
  VOCALUINO4CMU 用 ATP3011R4-PU チューニングツール（Windows GUI）
  Nano に ATP-TUNER.ino を書き込んで使う。GUIはスケッチのテキストコマンドを送るだけ。

  使い方
    1) COMポートを選んで［接続］→ 自動でラ(A)の音が鳴り続ける
    2) チューナーを見て、OSCCALに新しい値を入れて［書く］
       （1段で約0.4％＝約7セント。半音ずらすには約14段）
    3) 「リセットボタンを押してください」が出たら基板のリセットボタン(RST1)を押す
       → ATPに新しい値が反映され、自動でまたラが鳴る
    4) 合ったら［記録］

  ・ATPのRESETはN_RESET（リセットボタン）にだけつながっていて、
    USB接続時のNanoの自動リセットでは ATP はリセットされない。
  ・ラの音はスケッチがAquesTalkライブラリ（SetAccent/SetPitch/Synthe/Break）で鳴らす。
    SPEEDや文末ポーズには触らない。

  必要: Python 3.8+ / pyserial
  exe化: build_exe.bat
"""
import csv
import math
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

import serial
import serial.tools.list_ports

APP_TITLE = "ATP-TUNER  ATP3011R4-PU チューニング"
BAUD = 115200
ADDRS = (0x2E, 0x2F)
FONT = "Meiryo UI"
BANNER = "ATP-TUNER  ATP3011R4-PU"
# OSCCAL 1段あたりの音程変化（セント）。84→C7(67段)でE→A(+500セント)になった実測から
CENTS_PER_STEP = 7.5
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# OSCCALは 00〜7F と 80〜FF の2区間に分かれ、境目で音程が飛ぶ（80は7Fよりずっと低い）。
# 区間をまたぐとオクターブがずれて失敗するので、80〜FEの中だけで動かす。
OSC_MIN, OSC_MAX = 0x80, 0xFE
OSC_START = 0xBF          # 最初に書く値（80〜FEの中間）
REGS = [  # (アドレス, 名前, 説明)
    (0x002, "SPEED(L)", "発話速度 下位"),
    (0x003, "SPEED(H)", "発話速度 上位"),
    (0x004, "PAUSE(L)", "文末ポーズ 下位"),
    (0x005, "PAUSE(H)", "文末ポーズ 上位"),
    (0x006, "I2CADR", "I2Cアドレス"),
    (0x03C, "ACCENT", "アクセント(歌は00)"),
    (0x03D, "PITCH", "声の高さ(最後の音)"),
    (0x03E, "OSCCAL", "内部クロック"),
    (0x03F, "OSCCAL反転", "03Eの反転値"),
]

RE_SCAN = re.compile(r"^\s*0x([0-9A-Fa-f]{1,2})\b")
RE_READ = re.compile(r"#R([0-9A-Fa-f]{3})\s*->\s*\[(.*?)\]")


def base_dir():
    """exe のときは exe の場所、スクリプトのときはスクリプトの場所"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def parse_read(line):
    """'  #R03E -> [84>>>]' → (0x03E, 0x84)。値が返っていなければ (addr, None)"""
    m = RE_READ.search(line)
    if not m:
        return None
    addr = int(m.group(1), 16)
    body = m.group(2)
    if len(body) >= 2 and all(c in "0123456789ABCDEFabcdef" for c in body[:2]):
        return addr, int(body[:2], 16)
    return addr, None


def parse_scan(line):
    """'  0x2E  (ATP?)' → 0x2E"""
    m = RE_SCAN.match(line)
    return int(m.group(1), 16) if m else None


class Link:
    """シリアル接続。受信スレッドで行に分けてキューへ入れる"""

    def __init__(self, on_lost, on_banner):
        self.ser = None
        self.lines = queue.Queue()
        self._stop = threading.Event()
        self._on_lost = on_lost
        self._on_banner = on_banner
        self.expect_banner = False   # 接続直後の起動表示は通知しない

    def open(self, port):
        self.ser = serial.Serial(port, BAUD, timeout=0.1)
        while not self.lines.empty():
            self.lines.get_nowait()
        self.expect_banner = True
        self._stop.clear()
        threading.Thread(target=self._reader, args=(self.ser,), daemon=True).start()

    def close(self):
        self._stop.set()
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None

    @property
    def is_open(self):
        return self.ser is not None and self.ser.is_open

    def _reader(self, ser):
        buf = b""
        while not self._stop.is_set():
            try:
                data = ser.read(256)
            except Exception:
                if not self._stop.is_set():
                    self.lines.put(None)
                    self._on_lost()
                return
            if not data:
                continue
            buf += data
            while True:
                i = buf.find(b"\n")
                if i < 0:
                    break
                raw, buf = buf[:i], buf[i + 1:]
                ln = raw.rstrip(b"\r").decode("utf-8", errors="replace")
                self.lines.put(ln)
                # リセットボタンでNanoが再起動すると起動表示が出る
                if BANNER in ln:
                    if self.expect_banner:
                        self.expect_banner = False
                    else:
                        self._on_banner()

    def write_line(self, text):
        self.ser.write((text + "\r\n").encode("ascii", errors="replace"))
        self.ser.flush()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.minsize(860, 640)
        style = ttk.Style(self)
        for name in ("TLabel", "TButton", "TRadiobutton", "TLabelframe.Label"):
            style.configure(name, font=(FONT, 11))
        style.configure("Big.TLabel", font=("Consolas", 28, "bold"))
        style.configure("Treeview", font=(FONT, 11), rowheight=24)
        style.configure("Treeview.Heading", font=(FONT, 11))

        self.link = Link(on_lost=lambda: self.ui.put(("lost", None)),
                         on_banner=lambda: self.ui.put(("reset", None)))
        self.tasks = queue.Queue()      # ワーカーへの仕事
        self.ui = queue.Queue()         # ワーカー→GUI
        self.looping = False            # スケッチ側で連続発声中
        self.found = set()              # SCANで見つかったアドレス
        self.regs = {}                  # EEPROM読み値
        self.osc = None                 # 現在のOSCCAL
        self.mic_win = None             # MIC-TUNERのウィンドウ
        self.mic_app = None

        self._build()
        self._refresh_ports()
        self._set_connected(False)
        threading.Thread(target=self._worker, daemon=True).start()
        self.after(50, self._poll_ui)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------ 画面
    def _build(self):
        pad = {"padx": 6, "pady": 4}

        # 接続
        f = ttk.LabelFrame(self, text="接続")
        f.grid(row=0, column=0, columnspan=2, sticky="ew", **pad)
        ttk.Label(f, text="COMポート").pack(side="left", padx=4)
        self.cmb_port = ttk.Combobox(f, width=28, state="readonly", font=(FONT, 11))
        self.cmb_port.pack(side="left", padx=4)
        ttk.Button(f, text="更新", command=self._refresh_ports).pack(side="left", padx=2)
        self.btn_conn = ttk.Button(f, text="接続", command=self._toggle_conn)
        self.btn_conn.pack(side="left", padx=8)
        self.lbl_conn = ttk.Label(f, text="未接続")
        self.lbl_conn.pack(side="left", padx=4)

        # 案内（次にやること）
        self.lbl_msg = tk.Label(self, text="", font=(FONT, 13, "bold"), anchor="w",
                                bg="#f4f4f4", padx=8, pady=6)
        self.lbl_msg.grid(row=1, column=0, columnspan=2, sticky="ew", **pad)

        # 対象チップ
        f = ttk.LabelFrame(self, text="現在のI2Cアドレス")
        f.grid(row=2, column=0, sticky="nsew", **pad)
        self.var_adr = tk.IntVar(value=0x2E)
        self.rb = {}
        for a in ADDRS:
            b = tk.Button(f, text=f"{a:02X}", font=(FONT, 12, "bold"), width=5, relief="raised",
                          command=lambda a=a: self._on_adr_btn(a))
            b.pack(side="left", padx=4, pady=4)
            self.rb[a] = b
        self.btn_bg = self.rb[ADDRS[0]].cget("bg")
        self.lbl_found = ttk.Label(f, text="")
        self.lbl_found.pack(side="left", padx=8)
        self.btn_setadr = ttk.Button(f, text="アドレス切り替え…", command=self._on_setadr)
        self.btn_setadr.pack(side="left", padx=4)

        # EEPROM表
        f = ttk.LabelFrame(self, text="EEPROM")
        f.grid(row=3, column=0, sticky="nsew", **pad)
        self.tree = ttk.Treeview(f, columns=("adr", "name", "val", "desc"), show="headings",
                                 height=len(REGS))
        for c, t, w in (("adr", "番地", 64), ("name", "名前", 96), ("val", "値", 50),
                        ("desc", "内容", 170)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c == "desc" else "center")
        for a, n, d in REGS:
            self.tree.insert("", "end", iid=str(a), values=(f"0x{a:03X}", n, "--", d))
        self.tree.pack(fill="both", expand=True, padx=4, pady=4)
        ttk.Label(f, text="接続・リセット・チップ切替のときに自動で読み込みます",
                  font=(FONT, 9)).pack(anchor="w", padx=4)

        # 右側
        right = ttk.Frame(self)
        right.grid(row=2, column=1, rowspan=2, sticky="nsew", **pad)

        f = ttk.LabelFrame(right, text="① 基準音（ラ）")
        f.pack(fill="x", pady=4)
        self.btn_tone = ttk.Button(f, text="▶ ラの音を出す", width=16, command=self._on_tone)
        self.btn_tone.pack(side="left", padx=6, pady=6)
        ttk.Label(f, text="接続すると自動で鳴ります").pack(side="left", padx=4)

        f = ttk.LabelFrame(right, text="② OSCCAL（全体の音程）")
        f.pack(fill="x", pady=4)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="今の値").pack(side="left", padx=4)
        self.lbl_osc = ttk.Label(row, text="--", style="Big.TLabel", width=3, anchor="center")
        self.lbl_osc.pack(side="left", padx=4)
        self.lbl_inv = ttk.Label(row, text="反転: --\n範囲: --", font=(FONT, 9))
        self.lbl_inv.pack(side="left", padx=4)
        ttk.Label(row, text="目標：A（440Hz）", font=(FONT, 12, "bold")).pack(side="left", padx=12)

        # [1] 音階を押すと推定値を「新しい値」へ入れる。［視聴］でPCからその音を鳴らして聞き比べ
        ttk.Label(f, text="[1] 今の音階を押す（大まかに合わせる）").pack(anchor="w", padx=4, pady=(6, 0))
        ttk.Label(f, text="押すと推定値が「新しい値」に入ります。チューナーが無いときは［視聴］で聞き比べて一番近い音を探す",
                  font=(FONT, 9)).pack(anchor="w", padx=6)
        # 鍵盤のように2段：上段＝#、下段＝白鍵。#は白鍵の間に半分ずらして置く
        kb = ttk.Frame(f)
        kb.pack(anchor="w", padx=4, pady=2)
        self.note_btns = {}
        self.sel_note = None
        white = ["C", "D", "E", "F", "G", "A", "B"]
        sharp = {"C#": 0, "D#": 1, "F#": 3, "G#": 4, "A#": 5}   # 左の白鍵の位置
        for i, n in enumerate(white):
            b = tk.Button(kb, text=n, width=4, font=(FONT, 10), command=lambda n=n: self._select_note(n))
            b.grid(row=1, column=i * 2, columnspan=2, padx=1, pady=1)
            self.note_btns[n] = b
        for n, i in sharp.items():
            b = tk.Button(kb, text=n, width=4, font=(FONT, 10), command=lambda n=n: self._select_note(n))
            b.grid(row=0, column=i * 2 + 1, columnspan=2, padx=1, pady=1)
            self.note_btns[n] = b
        self.note_bg = self.note_btns["C"].cget("bg")
        self.btn_listen = ttk.Button(kb, text="視聴", width=6, command=self._on_listen)
        self.btn_listen.grid(row=0, column=15, rowspan=2, padx=(10, 0), pady=1, sticky="ns")
        # マイクで測る（MIC-TUNER）
        row = ttk.Frame(f)
        row.pack(fill="x", padx=4, pady=(2, 0))
        ttk.Label(row, text="マイクで自動に測るとき", font=(FONT, 10)).pack(side="left")
        ttk.Button(row, text="マイクで測る…", command=self._open_mic).pack(side="left", padx=6)

        # 書き込み
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 2))
        ttk.Label(row, text="新しい値(16進)").pack(side="left", padx=4)
        self.var_osc = tk.StringVar(value=f"{OSC_START:02X}")
        ent = ttk.Entry(row, textvariable=self.var_osc, width=4, font=("Consolas", 20, "bold"),
                        justify="center")
        ent.pack(side="left", padx=4)
        ent.bind("<Return>", lambda e: self._on_osc_direct())
        self.btn_oscset = ttk.Button(row, text="書く", width=8, command=self._on_osc_direct)
        self.btn_oscset.pack(side="left", padx=6)
        ttk.Label(row, text="→ リセットボタン", font=(FONT, 10)).pack(side="left")
        ttk.Label(f, text="Aになったら、仕上げは耳で聞きながら「新しい値」を1〜数段ずつ変えて調整。\n"
                          "80〜FEの範囲で使います（最初はBF）。大きいほど高い音。1段で約7.5セント（半音≒13段）。",
                  font=(FONT, 9)).pack(anchor="w", padx=6)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        self.btn_restore = ttk.Button(row, text="工場値に戻す(FF/FF)", command=self._on_restore)
        self.btn_restore.pack(side="left", padx=4)

        f = ttk.LabelFrame(right, text="③ 結果を記録（ATP-TUNER_log.csv）")
        f.pack(fill="x", pady=4)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="チップ名/メモ").pack(side="left", padx=4)
        self.var_memo = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_memo, width=22, font=(FONT, 11)).pack(side="left", padx=4)
        self.btn_rec = ttk.Button(row, text="記録", command=self._on_record)
        self.btn_rec.pack(side="left", padx=4)

        f = ttk.LabelFrame(right, text="任意の文字列を送る（例: konnitiwa.  #R03E）")
        f.pack(fill="x", pady=4)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        self.var_raw = tk.StringVar()
        ent = ttk.Entry(row, textvariable=self.var_raw, width=28, font=(FONT, 11))
        ent.pack(side="left", padx=4)
        ent.bind("<Return>", lambda e: self._on_raw())
        self.btn_raw = ttk.Button(row, text="送信", command=self._on_raw)
        self.btn_raw.pack(side="left", padx=4)

        # ログ
        f = ttk.LabelFrame(self, text="ログ")
        f.grid(row=4, column=0, columnspan=2, sticky="nsew", **pad)
        self.txt = tk.Text(f, height=8, font=("Consolas", 10), wrap="none")
        sb = ttk.Scrollbar(f, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(4, weight=1)

        self.ctrls = [self.btn_setadr, self.btn_tone, self.btn_oscset, self.btn_restore,
                      *self.note_btns.values(),
                      self.btn_raw, self.btn_rec, *self.rb.values()]

    # ------------------------------------------------------------ 表示更新
    def log(self, s):
        self.txt.insert("end", s + "\n")
        self.txt.see("end")

    def _msg(self, text, color="#333333"):
        self.lbl_msg.configure(text=text, fg=color)

    def _set_connected(self, on):
        for w in self.ctrls:
            w.configure(state="normal" if on else "disabled")
        self.btn_conn.configure(text="切断" if on else "接続")
        self.lbl_conn.configure(text="接続中" if on else "未接続")
        self.cmb_port.configure(state="disabled" if on else "readonly")
        if on:
            self._show_found()
        else:
            self._show_adr()
            self._show_tone(False)
            self._msg("COMポートを選んで［接続］を押してください")

    def _show_found(self):
        if not self.found:
            self.lbl_found.configure(text="ATPが見つかりません")
        else:
            self.lbl_found.configure(text="")
        self._show_adr()

    def _show_adr(self):
        """調整中のチップのボタンを緑にする。見つからないチップは押せない"""
        cur = self.var_adr.get()
        on = self.link.is_open
        for a, b in self.rb.items():
            if not on or a not in self.found:
                b.configure(state="disabled", bg=self.btn_bg, fg="black", relief="raised")
            elif a == cur:
                b.configure(state="normal", bg="#2e7d32", fg="white", activebackground="#2e7d32",
                            activeforeground="white", relief="sunken")
            else:
                b.configure(state="normal", bg=self.btn_bg, fg="black", relief="raised")

    def _show_osc(self):
        if self.osc is None:
            self.lbl_osc.configure(text="--")
            self.lbl_inv.configure(text="反転: --\n範囲: --")
        elif self.osc == 0xFF:
            self.lbl_osc.configure(text="FF")
            self.lbl_inv.configure(text="反転: FF\n工場値（未設定）")
        else:
            rng = "低レンジ(00-7F)" if self.osc < 0x80 else "高レンジ(80-FF)"
            self.lbl_osc.configure(text=f"{self.osc:02X}")
            self.lbl_inv.configure(text=f"反転: {(~self.osc) & 0xFF:02X}\n範囲: {rng}")

    def _show_regs(self):
        for a, _, _ in REGS:
            v = self.regs.get(a)
            vals = list(self.tree.item(str(a), "values"))
            vals[2] = "--" if v is None else f"{v:02X}"
            self.tree.item(str(a), values=vals)

    def _show_tone(self, on):
        self.btn_tone.configure(text="■ 音を止める" if on else "▶ ラの音を出す")

    def _poll_ui(self):
        try:
            while True:
                kind, arg = self.ui.get_nowait()
                if kind == "log":
                    self.log(arg)
                elif kind == "found":
                    self._show_found()
                elif kind == "adr":
                    self.var_adr.set(arg)
                    self._show_adr()
                elif kind == "regs":
                    self._show_regs()
                elif kind == "osc":
                    self._show_osc()
                elif kind == "tone":
                    self._show_tone(arg)
                elif kind == "msg":
                    self._msg(*arg)
                elif kind == "error":
                    messagebox.showerror(APP_TITLE, arg)
                elif kind == "reset":
                    # リセットボタンでNanoが再起動した → 最初からやり直す
                    self.looping = False
                    self._show_tone(False)
                    self._task(self._t_startup, True)
                elif kind == "closed":
                    self.link.close()
                    self.looping = False
                    self._set_connected(False)
                elif kind == "lost":
                    self.link.close()
                    self.looping = False
                    self._set_connected(False)
                    messagebox.showerror(APP_TITLE, "接続が切れました")
        except queue.Empty:
            pass
        self.after(50, self._poll_ui)

    # ------------------------------------------------------------ 接続
    def _refresh_ports(self):
        ports = list(serial.tools.list_ports.comports())
        items = [f"{p.device}  {p.description}" for p in ports]
        self.cmb_port["values"] = items
        if items and not self.cmb_port.get():
            idx = next((i for i, p in enumerate(ports)
                        if re.search(r"CH340|Arduino|USB-SERIAL|FTDI", p.description, re.I)), 0)
            self.cmb_port.current(idx)

    def _toggle_conn(self):
        if self.link.is_open:
            self._task(self._t_disconnect)
            return
        sel = self.cmb_port.get()
        if not sel:
            messagebox.showwarning(APP_TITLE, "COMポートを選んでください")
            return
        port = sel.split()[0]
        try:
            self.link.open(port)
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"{port} を開けません\n{e}")
            return
        self._set_connected(True)
        self._msg("準備中…")
        self.log(f"--- {port} に接続 ---")
        self._task(self._t_startup, False)

    def _on_close(self):
        # 鳴らしたまま閉じたときは、音を止めてから終わる
        if self.link.is_open and self.looping:
            self._task(self._t_disconnect)
            t0 = time.time()
            while self.link.is_open and time.time() - t0 < 5:
                self.update()
                time.sleep(0.05)
                try:
                    while True:
                        kind, _ = self.ui.get_nowait()
                        if kind == "closed":
                            self.link.close()
                except queue.Empty:
                    pass
        if self.mic_app is not None:
            try:
                self.mic_app.stop()
            except Exception:
                pass
        self.link.close()
        self.destroy()

    # ------------------------------------------------------------ MIC-TUNER
    def _open_mic(self):
        """マイク内蔵チューナー（mic_tuner.py）を子ウィンドウで開く。開いていれば前に出す"""
        if self.mic_win is not None and self.mic_win.winfo_exists():
            self.mic_win.deiconify()
            self.mic_win.lift()
            return
        try:
            import mic_tuner
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"マイクで測る機能を開けません\n{e}\n"
                                            "（numpy と sounddevice が必要です）")
            return
        self.mic_win = tk.Toplevel(self)
        self.mic_app = mic_tuner.App(self.mic_win, get_osccal=self._mic_get_osccal,
                                     on_apply=self._mic_apply)

    def _mic_get_osccal(self):
        """MIC-TUNERへ今のOSCCALを渡す（16進文字列。分からなければ空）"""
        return "" if self.osc is None else f"{self.osc:02X}"

    def _mic_apply(self, hexval):
        """MIC-TUNERの提案値を「新しい値」に入れる。書き込みは［書く］で"""
        self.var_osc.set(hexval)
        self._msg(f"マイクで測る：提案値 {hexval} を入れました。よければ［書く］を押してください",
                  "#00008b")
        self.lift()

    # ------------------------------------------------------------ ワーカー
    def _task(self, fn, *args):
        self.tasks.put((fn, args))

    def _worker(self):
        while True:
            fn, args = self.tasks.get()
            if not self.link.is_open:
                continue
            try:
                fn(*args)
            except Exception as e:
                self.ui.put(("log", f"! 例外: {e}"))

    def _collect(self, idle=0.5, maxwait=5.0, until=None):
        """受信行を集める。idle秒新しい行が来ないか、untilにマッチしたら終わる"""
        got = []
        t_end = time.time() + maxwait
        t_last = time.time()
        while time.time() < t_end:
            try:
                ln = self.link.lines.get(timeout=0.05)
            except queue.Empty:
                if time.time() - t_last > idle:
                    break
                continue
            if ln is None:
                break
            t_last = time.time()
            got.append(ln)
            self.ui.put(("log", ln))
            r = parse_read(ln)
            if r:
                self.regs[r[0]] = r[1]
                if r[0] == 0x03E and r[1] is not None:
                    self.osc = r[1]
                    self.ui.put(("osc", None))
                self.ui.put(("regs", None))
            if until and re.search(until, ln):
                break
        return got

    def _send(self, text, idle=0.5, maxwait=5.0, until=None):
        if self.looping:
            self._stop_loop()
        self.ui.put(("log", f">> {text}"))
        self.link.write_line(text)
        return self._collect(idle, maxwait, until)

    def _read_reg(self, a):
        self._send(f"#R{a:03X}", idle=0.5, until=rf"#R{a:03X}\s*->")
        return self.regs.get(a)

    def _write_reg(self, a, v):
        self._send(f"#W{a:03X}{v:02X}", idle=0.6)
        self.regs[a] = v
        self.ui.put(("regs", None))

    # --- 鳴らす・止める ---
    def _stop_loop(self):
        self.looping = False
        self.ui.put(("log", ">> （停止）"))
        self.link.write_line("")
        self._collect(idle=0.4, maxwait=2.0)
        time.sleep(0.3)  # スケッチ側の受信バッファ掃除を待つ
        self.ui.put(("tone", False))

    def _start_tone(self):
        """値を読んで表示し、ラを鳴らし続ける（ACCENT/PITCHの設定と発声はスケッチ側がAquesTalkライブラリで行う）"""
        self._send(f"ADR {self.var_adr.get():02X}")
        self.regs.clear()
        for a, _, _ in REGS:
            self._read_reg(a)
        self.osc = self.regs.get(0x03E)
        self.ui.put(("osc", None))
        if self.osc == 0xFF:
            # 工場値（未設定）なら、最初の値BFを自動で書く。鳴らすのはリセット後
            self._t_osc(OSC_START, f"工場値(FF)だったので、最初の値 {OSC_START:02X} ")
            return
        self._send("TL", idle=0.3)
        self.looping = True
        self.ui.put(("tone", True))
        self.ui.put(("msg", ("ラ(A)の音を出しています。チューナーを見て、OSCCALに新しい値を入れて［書く］",
                             "#006400")))

    def _stop_tone(self):
        if self.looping:
            self._stop_loop()

    # --- 各処理（ワーカースレッドで実行） ---
    def _t_startup(self, after_reset):
        lines = self._collect(idle=1.5, maxwait=6.0)
        self.link.expect_banner = False   # 以後の起動表示はリセットボタンによるもの
        if not any(BANNER in l for l in lines):
            lines = self._send("SCAN", idle=0.6)
        self._scan_from(lines)
        if not self.found:
            self.ui.put(("msg", ("ATPが見つかりません。挿し方と電源を確認してください", "#c00000")))
            return
        self._start_tone()

    def _scan_from(self, lines):
        found = set()
        for l in lines:
            a = parse_scan(l)
            if a is not None:
                found.add(a)
        self.found = found & set(ADDRS)
        self.ui.put(("found", None))
        if self.found and self.var_adr.get() not in self.found:
            a = min(self.found)
            self.var_adr.set(a)
            self.ui.put(("adr", a))

    def _t_scan(self):
        self._stop_tone()
        lines = self._send("SCAN", idle=0.6)
        self._scan_from(lines)
        if self.found:
            self._start_tone()

    def _t_adr(self, new):
        self._stop_tone()            # 前のチップの音を止めてから
        self.var_adr.set(new)
        self._start_tone()

    def _t_tone_toggle(self):
        if self.looping:
            self._stop_tone()
            self.ui.put(("msg", ("音を止めました", "#333333")))
        else:
            self._start_tone()

    def _t_dump(self):
        was = self.looping
        if was:
            self._stop_loop()
        self._send("DUMP", idle=1.0, maxwait=40.0)
        if was:
            self._send("TL", idle=0.3)
            self.looping = True
            self.ui.put(("tone", True))

    def _t_disconnect(self):
        self._stop_tone()
        self.ui.put(("closed", None))

    def _ask_reset(self, what):
        self.ui.put(("msg", (f"{what}を書きました。基板のリセットボタンを押してください（押すと自動でまたラが鳴ります）",
                             "#c00000")))

    def _pre_write(self):
        """書き込み前：音を止める"""
        self.ui.put(("msg", ("書き込み中…まだリセットしないでください", "#c00000")))
        if self.looping:
            self._stop_loop()

    def _t_osc(self, v, what=None):
        self._pre_write()
        lines = self._send(f"OSC {v:02X}", idle=1.0, maxwait=15.0)
        if any(l.startswith("!") for l in lines):
            self.ui.put(("error", "書き込みでエラーが出ました。ログを確認してください"))
            return
        self.osc = v
        self.regs[0x03E] = v
        self.regs[0x03F] = (~v) & 0xFF
        self.ui.put(("regs", None))
        self.ui.put(("osc", None))
        self._ask_reset(what or f"OSCCAL={v:02X} ")

    def _t_restore(self):
        self._pre_write()
        lines = self._send("RESTORE", idle=1.0, maxwait=15.0)
        if any(l.startswith("!") for l in lines):
            self.ui.put(("error", "書き込みでエラーが出ました。ログを確認してください"))
            return
        self.osc = 0xFF
        self.regs[0x03E] = 0xFF
        self.regs[0x03F] = 0xFF
        self.ui.put(("regs", None))
        self.ui.put(("osc", None))
        self._ask_reset("工場値(FF/FF)")

    def _t_setadr(self, new):
        self._pre_write()
        lines = self._send(f"SETADR {new:02X}", idle=0.8, until=r"YES、")
        if not any("YES、" in l for l in lines):
            self.ui.put(("error", "アドレス切り替えを始められませんでした。ログを確認してください"))
            return
        lines = self._send("YES", idle=1.0, maxwait=15.0)
        if any(l.startswith("!") for l in lines):
            self.ui.put(("error", "アドレス切り替えに失敗しました。ログを確認してください"))
            return
        self.regs[0x006] = new
        self.ui.put(("regs", None))
        self.var_adr.set(new)
        self.ui.put(("adr", new))
        self._ask_reset(f"I2Cアドレス 0x{new:02X} ")

    def _t_raw(self, text):
        self._send(text, idle=0.6, maxwait=10.0)

    # ------------------------------------------------------------ ボタン
    def _on_adr_btn(self, a):
        if a == self.var_adr.get():
            return
        self.var_adr.set(a)
        self._show_adr()
        self._task(self._t_adr, a)

    def _on_tone(self):
        self._task(self._t_tone_toggle)

    def _hex(self, s, lo, hi, what):
        try:
            v = int(s.strip(), 16)
        except ValueError:
            v = -1
        if not (lo <= v <= hi):
            messagebox.showwarning(APP_TITLE, f"{what}は {lo:02X}〜{hi:02X} の16進で入力してください")
            return None
        return v

    def _estimate(self, cents, how):
        """Aまでのずれ(セント)から、新しいOSCCALを推定して入力欄に入れる"""
        if self.osc is None or self.osc == 0xFF:
            self.var_osc.set(f"{OSC_START:02X}")
            self._msg(f"まだOSCCALが設定されていません。まず {OSC_START:02X} を［書く］→リセットしてから推定してください",
                      "#00008b")
            return
        steps = int(round(cents / CENTS_PER_STEP))
        new = self.osc + steps
        note = ""
        lo, hi = (OSC_MIN, OSC_MAX) if self.osc >= OSC_MIN else (0x01, 0x7F)
        if new < lo or new > hi:
            # 今の区間の外には出さない（区間をまたぐとオクターブがずれる）
            new = max(lo, min(hi, new))
            steps = new - self.osc
            note = "（端の値です。これ以上は動かせません）"
        self.var_osc.set(f"{new:02X}")
        sign = "+" if steps >= 0 else ""
        if steps == 0:
            self._msg(f"{how}：今の値 {self.osc:02X} のままでよさそうです", "#006400")
        else:
            self._msg(f"{how}：{self.osc:02X} → {new:02X}。よければ［書く］を押してください{note}",
                      "#00008b")
        self.log(f"* 推定({how}): {self.osc:02X} → {new:02X} ({sign}{steps}段, {sign}{cents:.0f}セント)")

    def _select_note(self, note):
        """[1] 音階を押す：選んだボタンを緑にして、推定値を「新しい値」に入れる"""
        self.sel_note = note
        for n, b in self.note_btns.items():
            if n == note:
                b.configure(bg="#7fc97f", activebackground="#7fc97f")
            else:
                b.configure(bg=self.note_bg, activebackground=self.note_bg)
        self._on_setnote()

    def _on_listen(self):
        """［視聴］選んだ音階をPCから鳴らす（チップの声と聞き比べる用）"""
        if self.sel_note is None:
            self._msg("先に音階を選んでください", "#c00000")
            return
        try:
            import mic_tuner
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"視聴できません\n{e}\n（numpy と sounddevice が必要です）")
            return
        err = mic_tuner.play_note(NOTES.index(self.sel_note), octave=4)
        if err:
            messagebox.showerror(APP_TITLE, err)

    def _on_setnote(self):
        """選んだ音階からAまでの推定値を「新しい値」に入れる"""
        note = self.sel_note
        if note is None:
            self._msg("先に音階を選んでください", "#c00000")
            return
        if note == "A":
            self._msg("Aになっています。仕上げは「新しい値」に直接値を入れて［書く］で調整してください", "#006400")
            return
        d = (NOTES.index("A") - NOTES.index(note)) % 12   # Aまでの半音数（近い方向 -6〜+5）
        if d > 6:
            d -= 12
        self._estimate(d * 100, f"{note}から")

    def _on_osc_direct(self):
        v = self._hex(self.var_osc.get(), 0x01, OSC_MAX, "OSCCAL")
        if v is None:
            return
        if v < OSC_MIN and not messagebox.askyesno(
                APP_TITLE,
                f"{v:02X} は 00〜7F の別の区間の値です。\n"
                "区間が変わるので、オクターブが下がるかもしれません。\n\n"
                "書き込んでよいですか？"):
            return
        self._task(self._t_osc, v)

    def _on_restore(self):
        if messagebox.askyesno(APP_TITLE, "OSCCALを工場値(FF/FF)に戻しますか？\n"
                                          f"（次に接続・リセットしたときは、自動で {OSC_START:02X} が書かれます）"):
            self._task(self._t_restore)

    def _on_setadr(self):
        cur = self.var_adr.get()
        new = 0x2F if cur == 0x2E else 0x2E
        if new in self.found:
            messagebox.showwarning(APP_TITLE, f"0x{new:02X} には既にATPがいます。\n"
                                              "アドレス切り替えはATPを1個だけ挿した状態で行ってください。")
            return
        if not messagebox.askyesno(
                APP_TITLE,
                f"I2Cアドレスを 0x{cur:02X} から 0x{new:02X} に切り替えます。\n\n"
                "基板に挿しているATPは1個だけですか？\n"
                "（同じアドレスのATPが複数あると両方とも書き換わります）"):
            return
        self._task(self._t_setadr, new)

    def _on_raw(self):
        text = self.var_raw.get().strip()
        if not text:
            return
        if len(text) > 30:
            messagebox.showwarning(APP_TITLE, "ATPに送れるのは30文字までです")
            return
        try:
            text.encode("ascii")
        except UnicodeEncodeError:
            messagebox.showwarning(APP_TITLE, "ローマ字（半角英数字・記号）で入力してください")
            return
        self._task(self._t_raw, text)

    def _on_record(self):
        path = os.path.join(base_dir(), "ATP-TUNER_log.csv")
        new = not os.path.exists(path)
        osc = "" if self.osc is None else f"{self.osc:02X}"
        try:
            with open(path, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["日時", "I2Cアドレス", "OSCCAL", "メモ"])
                w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            f"{self.var_adr.get():02X}", osc, self.var_memo.get()])
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"記録できませんでした\n{e}")
            return
        self.log(f"* 記録: 0x{self.var_adr.get():02X} OSCCAL {osc} → {path}")
        self._msg(f"記録しました（0x{self.var_adr.get():02X} : OSCCAL {osc}）", "#006400")


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
