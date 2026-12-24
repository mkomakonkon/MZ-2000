# -*- coding: utf-8 -*-
"""
smf2pmm_gui.pyw  V4  MIDI → PMM 変換 (smf2pmm.py の画面版)

  使い方
    1. MIDI ファイル (.mid) を窓にドラッグ＆ドロップ (または「参照」)
    2. 歌詞テキスト (_LYRIC.txt) をドロップしていれば 歌詞を入れて変換
       ドロップしていなければ 歌詞のひな形 (PMM-曲名_LYRIC.txt) を作る
    3. チャンネルごとに「捨てる」「和音を減らす」「ベンドを捨てる」を選んで「変換」
       (どの項目も マウスを乗せると説明が出る)

  smf2pmm.py と v4c2pmk.py を同じフォルダに置く (exe にした時は中に入っている)
  ドラッグ＆ドロップには tkinterdnd2 が要る:  pip install tkinterdnd2
  設定は同じフォルダの smf2pmm_gui.json に保存する (チャンネルの選び方は曲ごと)
"""
import builtins
import contextlib
import importlib
import importlib.util
import io
import json
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

FROZEN = getattr(sys, "frozen", False)          # exe にした時 (smf2pmm と v4c2pmk は中に入っている)
HERE = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
CONF = os.path.join(HERE, "smf2pmm_gui.json")

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAVE_DND = True
except ImportError:
    HAVE_DND = False

# 細かい設定の初期値 (smf2pmm.py の既定と同じ)
DEFAULTS = {"miku": "1", "poly_n": 3, "miku_early": 12, "vel": "8 段階", "bend_thin": 0,
            "off_snap": 3, "lyric_send": "まとめて送る", "plain": False, "keep_sysex": False,
            "fix_bank": True}
VEL_CHOICES = {"8 段階": 8, "16 段階": 16, "丸めない": 0}
SEND_CHOICES = {"まとめて送る": "preset", "1 文字ずつ送る": "now"}


def tool_dir():
    """smf2pmm.py と v4c2pmk.py がある所 (この .pyw と同じフォルダ。無ければ 今のフォルダ)"""
    for d in (HERE, os.getcwd()):
        if os.path.exists(os.path.join(d, "smf2pmm.py")) and os.path.exists(os.path.join(d, "v4c2pmk.py")):
            return d
    raise SystemExit("smf2pmm.py と v4c2pmk.py が見つかりません。\n"
                     f"この画面 (smf2pmm_gui.pyw) と同じフォルダに置いてください:\n{HERE}")


def load_tools():
    """smf2pmm と v4c2pmk を読み込む (毎回まっさらに)"""
    if FROZEN:
        import v4c2pmk
        import smf2pmm
        importlib.reload(v4c2pmk)
        return importlib.reload(smf2pmm)
    d = tool_dir()
    if d not in sys.path:
        sys.path.insert(0, d)
    mods = {}
    for name in ("v4c2pmk", "smf2pmm"):
        spec = importlib.util.spec_from_file_location(name, os.path.join(d, name + ".py"))
        m = importlib.util.module_from_spec(spec)
        sys.modules[name] = m
        spec.loader.exec_module(m)
        mods[name] = m
    return mods["smf2pmm"]


def load_conf():
    try:
        with open(CONF, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_conf(c):
    try:
        with open(CONF, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def channel_info(path):
    """チャンネルごとの ノート数・最初の音色・和音の多さ・ベンドの数・同じ音符を重ねているチャンネル"""
    smf2pmm = load_tools()
    events, div, fmt, ntrk = smf2pmm.read_smf(path)
    notes, prog, bends = {}, {}, {}
    for e in events:
        if e[3] != "ch":
            continue
        d = e[4]
        ch, typ = d[0] & 0x0F, d[0] & 0xF0
        if typ == 0x90 and len(d) > 2 and d[2] > 0:
            notes.setdefault(ch, []).append((e[0], d[1]))
        elif typ == 0xC0 and ch not in prog:
            prog[ch] = d[1]
        elif typ == 0xE0:
            bends[ch] = bends.get(ch, 0) + 1
    info = {}
    for ch in sorted(notes):
        same = [c for c in sorted(notes) if c < ch and notes[c] == notes[ch]]
        # 和音: 32 分音符以内に始まる音を 1 つの和音として、4 音以上の和音の数
        win, big, k, ns = div // 8, 0, 0, notes[ch]
        while k < len(ns):
            j = k
            while j < len(ns) and ns[j][0] - ns[k][0] <= win:
                j += 1
            big += (j - k) >= 4
            k = j
        info[ch] = {"n": len(ns), "prog": prog.get(ch), "same": same[0] if same else None,
                    "bend": bends.get(ch, 0), "chord4": big}
    return info


def load_song(path):
    """試聴と表示用: 時刻 (秒) つきのチャンネルイベントと、チャンネルごとの音符 (始め, 終わり, 高さ)"""
    smf2pmm = load_tools()
    events, div, fmt, ntrk = smf2pmm.read_smf(path)
    timed = smf2pmm.tick_to_us(events, div)
    ev, notes, on = [], {}, {}
    for us, kind, data in timed:
        if kind != "ch":
            continue
        t = us / 1e6
        ev.append((t, bytes(data)))
        st, ch = data[0] & 0xF0, data[0] & 0x0F
        if st == 0x90 and data[2] > 0:
            on.setdefault((ch, data[1]), []).append(t)
        elif st == 0x80 or (st == 0x90 and data[2] == 0):
            q = on.get((ch, data[1]))
            if q:
                notes.setdefault(ch, []).append((q.pop(0), t, data[1]))
    length = max([t for t, _ in ev] + [1.0])
    rng = {ch: (min(n for _, _, n in v), max(n for _, _, n in v)) for ch, v in notes.items()}
    return {"events": ev, "notes": notes, "length": length, "range": rng}


class Player:
    """パソコンの MIDI 音源で鳴らす (Windows の winmm。ほかの OS では鳴らない)"""
    SECONDS = 15

    def __init__(self, root):
        self.root = root
        self.h = None
        self.th = None
        self.stop_flag = False
        self.t0 = self.start = None

    def open(self):
        if self.h is not None:
            return None
        try:
            import ctypes
            self.winmm = ctypes.WinDLL("winmm")
            h = ctypes.c_void_p()
            for dev in (0xFFFFFFFF, 0):          # MIDI マッパー → 0 番の音源
                if self.winmm.midiOutOpen(ctypes.byref(h), ctypes.c_uint(dev), None, None, 0) == 0:
                    self.h = h
                    return None
            return "パソコンの MIDI 音源を開けませんでした"
        except (AttributeError, OSError):
            return "試聴は Windows だけで使えます"

    def send(self, b):
        if len(b) < 3:
            b = bytes(b) + b"\x00" * (3 - len(b))
        self.winmm.midiOutShortMsg(self.h, b[0] | (b[1] << 8) | (b[2] << 16))

    def playing(self):
        return self.th is not None and self.th.is_alive()

    def position(self):
        if not self.playing():
            return None
        import time
        return self.start + (time.perf_counter() - self.t0)

    def play(self, events, start, chs):
        import threading
        err = self.open()
        if err:
            return err
        self.stop()
        self.stop_flag = False
        self.th = threading.Thread(target=self.run, args=(events, start, chs), daemon=True)
        self.th.start()
        return None

    def run(self, events, start, chs):
        import time
        end = start + self.SECONDS
        # 始める所までの 音色・コントロール・ベンドを先に送る (チャンネルごとに最後の値)
        state = {}
        for t, b in events:
            if t >= start:
                break
            ch, st = b[0] & 0x0F, b[0] & 0xF0
            if ch in chs and st in (0xB0, 0xC0, 0xE0):
                key = (b[0], b[1]) if st == 0xB0 else (b[0],)
                state[key] = b
        for ch in range(16):                     # 前の状態を消す
            self.send(bytes([0xB0 | ch, 121, 0]))
            self.send(bytes([0xE0 | ch, 0, 64]))
        for b in state.values():
            if (b[0] & 0xF0) == 0xB0 and b[1] in (0, 32):
                self.send(b)
        for b in state.values():
            if not ((b[0] & 0xF0) == 0xB0 and b[1] in (0, 32)):
                self.send(b)
        self.start, self.t0 = start, time.perf_counter()
        for t, b in events:
            if t < start:
                continue
            if t > end or self.stop_flag:
                break
            if (b[0] & 0x0F) not in chs:
                continue
            while not self.stop_flag:
                d = (t - start) - (time.perf_counter() - self.t0)
                if d <= 0:
                    break
                time.sleep(min(d, 0.02))
            if not self.stop_flag:
                self.send(b)
        for ch in range(16):                     # 全部止める
            self.send(bytes([0xB0 | ch, 123, 0]))
            self.send(bytes([0xB0 | ch, 120, 0]))

    def stop(self):
        if self.playing():
            self.stop_flag = True
            self.th.join(timeout=1)


class Tip:
    """マウスを乗せると説明を出す"""
    def __init__(self, w, text):
        self.w, self.text, self.top = w, text, None
        w.bind("<Enter>", self.show)
        w.bind("<Leave>", self.hide)

    def show(self, ev=None):
        if self.top:
            return
        x, y = self.w.winfo_rootx() + 16, self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.top = tk.Toplevel(self.w)
        self.top.wm_overrideredirect(True)
        self.top.wm_geometry(f"+{x}+{y}")
        tk.Label(self.top, text=self.text, justify="left", background="#ffffe0",
                 relief="solid", borderwidth=1, padx=6, pady=3).pack()

    def hide(self, ev=None):
        if self.top:
            self.top.destroy()
            self.top = None


HELP = """MIDI → PMM 変換

1. MIDI ファイルを窓にドラッグ＆ドロップします (「参照」でも選べます)。
   チャンネルごとに 音の数・音色・ベンドの数などが出ます。

2. 歌詞
   ・歌詞テキスト (PMM-曲名_LYRIC.txt) もドロップ → 歌詞を入れて変換
   ・ドロップしない → 歌詞なしで変換し、歌詞のひな形 PMM-曲名_LYRIC.txt を作る
     (ひな形の頭に 書き方の一覧があります)

3. チャンネルごとの選択 (曲ごとに覚えます)
   捨てる      : そのチャンネルを入れない。「CHx と同じ音符」と出ているチャンネル
                 (音色違いの重ね) は 捨てても曲はほとんど変わりません
   和音を減らす : 和音を上から N 音だけにする (ギターのバッキングなど)
   ベンドを捨てる: ピッチベンドを入れない (ソロのベンドは残したい時は 他の CH だけ)

4. 曲データが 55296 バイトを超えると、自動で EMM 用の形になります。
   ファイル名も使い方も同じですが、PMM-PLAYER Ver0.3 以上と
   偽RAMFILE が必要です。無い人にも聴いてもらう曲は、
   結果の欄に出たバイト数だけ減らしてください。
   減らす順: 同じ音符の重ねを捨てる → ソロ以外のベンドを捨てる
            → ギターの和音を減らす → 音の多いチャンネルを捨てる

5. 試聴: 音符の表示をクリックすると、そこから 15 秒 パソコンの MIDI 音源で鳴ります。
   左クリック = そのチャンネルだけ / 右クリック = 「捨てる」以外の全部。
   鳴っている時にクリックするか Esc で止まります。チャンネルが要るかどうかの確認に使ってください。

6. 細かい設定 は 普通は初期値のままで大丈夫です。
   それぞれ マウスを乗せると説明が出ます。
"""


class App:
    def __init__(self, root):
        self.root = root
        self.conf = load_conf()
        g = lambda k: self.conf.get(k, DEFAULTS[k])
        root.title("MIDI → PMM 変換 V4 (MZ-POKEMIKU)")
        root.minsize(1000, 720)
        pad = {"padx": 6, "pady": 3}

        # ---- ファイル ----
        top = ttk.Frame(root)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="MIDI").grid(row=0, column=0, sticky="w")
        self.midi = tk.StringVar()
        ttk.Entry(top, textvariable=self.midi).grid(row=0, column=1, sticky="we")
        ttk.Button(top, text="参照", command=self.pick_midi).grid(row=0, column=2)
        ttk.Label(top, text="歌詞").grid(row=1, column=0, sticky="w")
        self.lyric = tk.StringVar()
        ttk.Entry(top, textvariable=self.lyric).grid(row=1, column=1, sticky="we")
        f = ttk.Frame(top)
        f.grid(row=1, column=2)
        ttk.Button(f, text="参照", command=self.pick_lyric).pack(side="left")
        ttk.Button(f, text="消す", command=lambda: self.lyric.set("")).pack(side="left")
        self.lyric_note = ttk.Label(top, foreground="#555")
        self.lyric_note.grid(row=2, column=1, sticky="w")
        self.lyric.trace_add("write", lambda *a: self.update_note())
        top.columnconfigure(1, weight=1)

        # ---- ミク ----
        mf = ttk.Frame(root)
        mf.pack(fill="x", **pad)
        lb = ttk.Label(mf, text="ミクが歌う CH")
        lb.pack(side="left")
        self.miku = tk.StringVar(value=g("miku"))
        cb = ttk.Combobox(mf, textvariable=self.miku, width=14, state="readonly",
                          values=[str(i) for i in range(1, 17)] + ["なし (インスト)"])
        cb.pack(side="left", padx=4)
        tip = ("ポケミクは CH1 がミクの声 (楽器にはできない)。\n"
               "ここで選んだ MIDI のチャンネルを CH1 に入れて ミクに歌わせる。\n"
               "インスト (歌なし) の曲は「なし」: MIDI の CH1 は空いている CH に移して楽器で鳴らす")
        Tip(lb, tip); Tip(cb, tip)
        lb = ttk.Label(mf, text="ミクの音量 (伴奏より)")
        lb.pack(side="left", padx=(24, 2))
        self.vocal = tk.IntVar(value=0)             # 曲ごとに覚える
        sc = tk.Scale(mf, from_=-12, to=18, orient="horizontal", variable=self.vocal, showvalue=False, length=200)
        sc.pack(side="left")
        sp = ttk.Spinbox(mf, from_=-12, to=18, width=4, textvariable=self.vocal)
        sp.pack(side="left", padx=(4, 0))
        ttk.Label(mf, text="dB").pack(side="left")
        ttk.Button(mf, text="0 に戻す", command=lambda: self.vocal.set(0)).pack(side="left", padx=4)
        tip = ("ミクの声を 伴奏より何 dB 大きくするか。0 = MIDI のまま。\n"
               "まずミクの音量を上げ、最大 (127) で足りない分は 伴奏を全部まとめて下げる。\n"
               "伴奏どうしのバランスは変わらない。+6 くらいから試すとよい。\n"
               "結果は変換した後の表示に出る。「試聴」の音には効かない")
        Tip(lb, tip); Tip(sc, tip); Tip(sp, tip)
        ttk.Button(mf, text="使い方", command=lambda: messagebox.showinfo("使い方", HELP)).pack(side="right")

        # ---- 頭の無音 ----
        hf = ttk.Frame(root)
        hf.pack(fill="x", **pad)
        self.trim = tk.BooleanVar(value=False)      # 曲ごとに覚える
        self.trim_sec = tk.StringVar(value="0.5")
        cb = ttk.Checkbutton(hf, text="頭の無音を縮める", variable=self.trim)
        cb.pack(side="left")
        lb = ttk.Label(hf, text="最初の音まで")
        lb.pack(side="left", padx=(12, 2))
        sp = ttk.Spinbox(hf, from_=0, to=5, increment=0.1, width=5, textvariable=self.trim_sec)
        sp.pack(side="left")
        ttk.Label(hf, text="秒").pack(side="left", padx=2)
        self.head_note = ttk.Label(hf, text="", foreground="#555")
        self.head_note.pack(side="left", padx=12)
        tip = ("曲の頭の 音が鳴らない小節などを短くする。\n"
               "音色や音量などの設定は 順番のまま全部残し、待ち時間だけを縮める。\n"
               "短くしすぎると ポケミクの準備が間に合わず、最初の音が欠けたり 音色が違ったりする。\n"
               "0.5 秒から試し、大丈夫なら短くする。歌詞テキストは そのまま使える")
        Tip(cb, tip); Tip(lb, tip); Tip(sp, tip)

        # ---- チャンネル ----
        box = ttk.LabelFrame(root, text="チャンネル (マウスを乗せると説明)")
        box.pack(fill="both", **pad)
        heads = [("", None, 0), ("音の数・音色", None, 1),
                 ("捨てる", "そのチャンネルを曲データに入れない (--drop)。\n"
                            "「CHx と同じ音符」は 音色違いで同じ音を重ねているので 捨てても曲はほぼ変わらない", 2),
                 ("和音減", "和音を減らす: 和音を 上から N 音だけにする (--poly)。N は下の「和音の音の数」。\n"
                            "ギターのバッキングなど 和音の多いパートを小さくする。\n"
                            "「4音和音」の数が多いチャンネルに効く", 3),
                 ("ベンド捨", "ベンドを捨てる: ピッチベンドを入れない (--no-bend)。\n"
                              "ギターソロのチョーキングなど 残したいベンドのチャンネルは外す", 4),
                 ("試聴: 左クリック = そのCHだけ / 右クリック = 全部 (15 秒。Esc で止める)",
                  "パソコンの MIDI 音源 (Microsoft GS Wavetable Synth) で鳴らす。\n"
                  "クリックした所から 15 秒。右クリックは「捨てる」以外の全部のチャンネル。\n"
                  "灰色のチャンネルは「捨てる」にチェックしたもの。鳴っている時にクリックか Esc で止まる。\n"
                  "ポケミクの音とは違うが、そのチャンネルが要るかどうかの確認に使う", 5)]
        for h, t, c in heads:
            w = ttk.Label(box, text=h, foreground="#333")
            w.grid(row=0, column=c, sticky="w", padx=3)
            if t:
                Tip(w, t)
        self.drop, self.poly, self.nobend, self.info_lb, self.lanes = [], [], [], [], []
        for ch in range(16):
            r = ch + 1
            ttk.Label(box, text=f"CH{ch + 1:2d}").grid(row=r, column=0, sticky="w", padx=3)
            lb = ttk.Label(box, text="", width=34)
            lb.grid(row=r, column=1, sticky="w")
            self.info_lb.append(lb)
            for lst, col in ((self.drop, 2), (self.poly, 3), (self.nobend, 4)):
                v = tk.BooleanVar()
                ttk.Checkbutton(box, variable=v, command=self.draw_lanes).grid(row=r, column=col)
                lst.append(v)
            cv = tk.Canvas(box, height=18, background="#fafafa", highlightthickness=0, cursor="hand2")
            cv.grid(row=r, column=5, sticky="we", padx=(6, 3), pady=1)
            cv.bind("<Button-1>", lambda ev, c=ch: self.play_click(ev, c, solo=True))
            cv.bind("<Button-3>", lambda ev, c=ch: self.play_click(ev, c, solo=False))
            cv.bind("<Configure>", lambda ev: self.draw_lanes())
            self.lanes.append(cv)
        box.columnconfigure(5, weight=1)
        root.bind("<Escape>", lambda ev: self.player.stop())
        self.player = Player(root)
        self.song = None                        # 試聴用の曲 (MIDI の時刻つきイベント)

        # ---- 細かい設定 ----
        adv = ttk.LabelFrame(root, text="細かい設定 (普通は初期値のまま。マウスを乗せると説明)")
        adv.pack(fill="x", **pad)
        self.poly_n = tk.IntVar(value=g("poly_n"))
        self.miku_early = tk.IntVar(value=g("miku_early"))
        self.vel = tk.StringVar(value=g("vel"))
        self.bend_thin = tk.IntVar(value=g("bend_thin"))
        self.off_snap = tk.IntVar(value=g("off_snap"))
        self.lyric_send = tk.StringVar(value=g("lyric_send"))
        self.plain = tk.BooleanVar(value=g("plain"))
        self.keep_sysex = tk.BooleanVar(value=g("keep_sysex"))
        self.fix_bank = tk.BooleanVar(value=g("fix_bank"))
        items = [
            ("和音の音の数", ttk.Spinbox(adv, from_=1, to=6, width=4, textvariable=self.poly_n),
             "「和音を減らす」を付けたチャンネルで 残す音の数 (上から)。初期値 3"),
            ("ミクを早く出す", ttk.Spinbox(adv, from_=0, to=48, width=4, textvariable=self.miku_early),
             "ミクが続けて歌う所は 声が出るのが遅れるので その音だけ早く送る。\n"
             "単位は 4 分音符の 1/96 (12 = 32 分音符)。初期値 12。0 で早めない。\n"
             "休符の後の歌いだしは遅れないので そのまま"),
            ("ベロシティ", ttk.Combobox(adv, textvariable=self.vel, width=8, state="readonly",
                                     values=list(VEL_CHOICES)),
             "音の強さを何段階に丸めるか。段階が少ないほど曲データが小さくなる。初期値 8 段階"),
            ("ベンドを間引く", ttk.Spinbox(adv, from_=0, to=48, width=4, textvariable=self.bend_thin),
             "ピッチベンドを この間隔 (4 分音符の 1/96) より細かい所だけ間引く。\n"
             "チョーキングの頂点や戻した所は残る。0 = 間引かない (初期値)。12 くらいから効く"),
            ("ノートオフをそろえる", ttk.Spinbox(adv, from_=0, to=12, width=4, textvariable=self.off_snap),
             "音を止める時刻を すぐ後ろ (この幅以内) のイベントにそろえて 曲データを小さくする。\n"
             "音がほんの少し長くなるだけ。初期値 3 (4 分音符の 1/96 単位)。0 でそろえない"),
            ("歌詞の送り方", ttk.Combobox(adv, textvariable=self.lyric_send, width=12, state="readonly",
                                      values=list(SEND_CHOICES)),
             "まとめて送る (初期値): 64 文字ずつまとめて送り、ポケミクが音ごとに次の文字へ進む。\n"
             "1 文字ずつ送る: 音ごとに送る前の形 (リズムがばらつく)"),
        ]
        for k, (name, w, tip) in enumerate(items):
            r, c = k // 3, (k % 3) * 2
            lb = ttk.Label(adv, text=name)
            lb.grid(row=r, column=c, sticky="e", padx=(8, 2), pady=2)
            w.grid(row=r, column=c + 1, sticky="w")
            Tip(lb, tip); Tip(w, tip)
        cf = ttk.Frame(adv)
        cf.grid(row=2, column=0, columnspan=6, sticky="w", padx=6)
        for var, name, tip in ((self.fix_bank, "無い音色を標準に直す",
                                "ポケミクに無い音色のバンクを 標準 (GM) のバンク 0 に直す。普通は付けておく。\n"
                                "ほかの音源では鳴るのに ポケミクでは楽器が鳴らない曲は これで鳴るようになる。\n"
                                "音色の番号と ドラムは変えない"),
                               (self.plain, "古いファーム用 (詰めない MIDI)",
                                "基板のファームが古い (X1 コマンドが無い) 時だけ。曲データが大きくなる"),
                               (self.keep_sysex, "ヤマハ以外の SysEx も残す",
                                "MIDI の中の ほかのメーカー用の SysEx も入れる。普通は捨てる (ポケミクには効かない)")):
            w = ttk.Checkbutton(cf, text=name, variable=var)
            w.pack(side="left", padx=(0, 16))
            Tip(w, tip)
        ttk.Button(cf, text="初期値に戻す", command=self.reset_adv).pack(side="left")

        # ---- 変換 ----
        bf = ttk.Frame(root)
        bf.pack(fill="x", **pad)
        ttk.Button(bf, text="変換", command=self.convert).pack(side="left")
        self.status = tk.Label(bf, text="", font=("", 10, "bold"), padx=8)
        self.status.pack(side="left")
        msg = "MIDI と歌詞テキストを ここにドラッグ＆ドロップ" if HAVE_DND else \
              "ドラッグ＆ドロップするには  pip install tkinterdnd2"
        ttk.Label(bf, text="   " + msg, foreground="#555").pack(side="left")

        self.log = tk.Text(root, height=9, wrap="none", font=("MS Gothic", 10))
        self.log.pack(fill="both", expand=True, **pad)

        if HAVE_DND:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", self.on_drop)
        for a in sys.argv[1:]:
            self.take(a)
        self.update_note()

    # ---------- ファイル ----------
    def on_drop(self, ev):
        for p in self.root.tk.splitlist(ev.data):
            self.take(p)

    def take(self, p):
        ext = os.path.splitext(p)[1].lower()
        if ext in (".mid", ".midi", ".smf"):
            self.set_midi(p)
        elif ext == ".txt":
            self.lyric.set(p)

    def pick_midi(self):
        p = filedialog.askopenfilename(filetypes=[("MIDI", "*.mid *.midi"), ("すべて", "*.*")])
        if p:
            self.set_midi(p)

    def pick_lyric(self):
        d = os.path.dirname(self.midi.get()) or HERE
        p = filedialog.askopenfilename(initialdir=d, filetypes=[("歌詞テキスト", "*.txt"), ("すべて", "*.*")])
        if p:
            self.lyric.set(p)

    def set_midi(self, p):
        self.save_song()
        self.midi.set(p)
        self.lyric.set("")                      # 曲を替えたら歌詞は選び直す
        saved = self.conf.get("songs", {}).get(os.path.basename(p), {})
        for ch in range(16):
            self.drop[ch].set((ch + 1) in saved.get("drop", []))
            self.poly[ch].set((ch + 1) in saved.get("poly", []))
            self.nobend[ch].set((ch + 1) in saved.get("nobend", []))
        self.vocal.set(saved.get("vocal", 0))
        self.trim.set(saved.get("trim", False))
        self.trim_sec.set(str(saved.get("trim_sec", 0.5)))
        try:
            info = channel_info(p)
        except SystemExit as e:
            messagebox.showerror("MIDI", str(e))
            info = {}
        except Exception as e:                  # 壊れたファイルなど
            messagebox.showerror("MIDI", f"読めませんでした: {e}")
            info = {}
        for ch, lb in enumerate(self.info_lb):
            if ch in info:
                d = info[ch]
                t = f"{d['n']:5d}音"
                t += " ドラム" if ch == 9 else (f" 音色{d['prog'] + 1}" if d["prog"] is not None else "")
                if d["same"] is not None:
                    t += f" CH{d['same'] + 1}と同じ音符"
                else:
                    if d["chord4"]:
                        t += f" 4音和音{d['chord4']}"
                    if d["bend"]:
                        t += f" ベンド{d['bend']}"
                lb.config(text=t, foreground="#000")
            else:
                lb.config(text="  (なし)", foreground="#999")
        self.player.stop()
        try:
            self.song = load_song(p)
        except Exception:
            self.song = None
        st = [v[0][0] for v in self.song["notes"].values()] if self.song else []
        self.head_note.config(text=f"(この MIDI は 最初の音まで {min(st):.2f} 秒)" if st else "")
        self.draw_lanes()
        self.update_note()

    def update_note(self):
        if self.lyric.get():
            self.lyric_note.config(text="→ この歌詞を入れて変換します")
        elif self.midi.get():
            base = os.path.splitext(os.path.basename(self.midi.get()))[0]
            self.lyric_note.config(text=f"→ 歌詞なしで変換し、ひな形 PMM-{base}_LYRIC.txt を作ります (既にあれば作らない)")
        else:
            self.lyric_note.config(text="")

    # ---------- 音符の表示と試聴 ----------
    COLORS = ["#d04040", "#3a7bd5", "#d08a20", "#8e44ad", "#16a085", "#c0398a", "#2c3e50", "#7f8c2a",
              "#e67e22", "#555555", "#2980b9", "#a04000", "#27ae60", "#8e2c2c", "#5d6d7e", "#b7950b"]

    def draw_lanes(self):
        song = self.song
        for ch, cv in enumerate(self.lanes):
            cv.delete("all")
            if not song or ch not in song["notes"]:
                continue
            w, h = max(cv.winfo_width(), 50), int(cv["height"])
            lo, hi = song["range"][ch]
            col = "#c8c8c8" if self.drop[ch].get() else self.COLORS[ch]
            sx = w / song["length"]
            for st, en, nn in song["notes"][ch]:
                y = h - 2 - (nn - lo) * (h - 4) / max(1, hi - lo)
                x1 = st * sx
                cv.create_line(x1, y, max(x1 + 1, en * sx), y, fill=col)
        self.draw_cursor()

    def draw_cursor(self):
        for cv in self.lanes:
            cv.delete("cursor")
        t = self.player.position()
        if t is None or not self.song:
            return
        for cv in self.lanes:
            x = t * max(cv.winfo_width(), 50) / self.song["length"]
            cv.create_line(x, 0, x, 18, fill="#ff0000", tags="cursor")
        self.root.after(60, self.draw_cursor)

    def play_click(self, ev, ch, solo):
        if not self.song:
            return
        if self.player.playing():
            self.player.stop()
            return
        if ch not in self.song["notes"] and solo:
            return
        t = ev.x * self.song["length"] / max(ev.widget.winfo_width(), 50)
        chs = {ch} if solo else {c for c in range(16) if not self.drop[c].get()}
        err = self.player.play(self.song["events"], t, chs)
        if err:
            messagebox.showwarning("試聴", err)
            return
        self.draw_cursor()

    # ---------- 設定 ----------
    def reset_adv(self):
        self.poly_n.set(DEFAULTS["poly_n"]); self.miku_early.set(DEFAULTS["miku_early"])
        self.vel.set(DEFAULTS["vel"]); self.bend_thin.set(DEFAULTS["bend_thin"])
        self.off_snap.set(DEFAULTS["off_snap"]); self.lyric_send.set(DEFAULTS["lyric_send"])
        self.plain.set(False); self.keep_sysex.set(False); self.fix_bank.set(True)

    def save_song(self):
        m = self.midi.get()
        if not m:
            return
        pick = lambda lst: [ch + 1 for ch in range(16) if lst[ch].get()]
        self.conf.setdefault("songs", {})[os.path.basename(m)] = {
            "drop": pick(self.drop), "poly": pick(self.poly), "nobend": pick(self.nobend),
            "vocal": self.num(self.vocal, 0),
            "trim": self.trim.get(), "trim_sec": self.head_sec()}

    def save_all(self):
        self.save_song()
        self.conf.update({"miku": self.miku.get(), "poly_n": self.num(self.poly_n, 3),
                          "miku_early": self.num(self.miku_early, 12), "vel": self.vel.get(),
                          "bend_thin": self.num(self.bend_thin, 0), "off_snap": self.num(self.off_snap, 3),
                          "lyric_send": self.lyric_send.get(), "plain": self.plain.get(),
                          "keep_sysex": self.keep_sysex.get(), "fix_bank": self.fix_bank.get()})
        self.conf.pop("extra", None)
        save_conf(self.conf)

    @staticmethod
    def num(var, default):
        try:
            return int(var.get())
        except (tk.TclError, ValueError):
            return default

    def head_sec(self):
        try:
            return max(0.0, min(5.0, float(self.trim_sec.get())))
        except ValueError:
            return 0.5

    def make_args(self, midi, lyric):
        chs = lambda lst: ",".join(str(ch + 1) for ch in range(16) if lst[ch].get())
        a = [midi]
        if self.miku.get().isdigit():
            a += ["--miku", self.miku.get()]
        if chs(self.drop):
            a += ["--drop", chs(self.drop)]
        if chs(self.poly):
            a += ["--poly", f"{chs(self.poly)}:{self.num(self.poly_n, 3)}"]
        if chs(self.nobend):
            a += ["--no-bend", chs(self.nobend)]
        if lyric:
            a += ["--lyric", lyric]
        if self.num(self.vocal, 0):
            a += ["--vocal", str(max(-12, min(18, self.num(self.vocal, 0))))]
        if self.trim.get():
            a += ["--trim-head", f"{self.head_sec():g}"]
        a += ["--miku-early", str(self.num(self.miku_early, 12)),
              "--vel", str(VEL_CHOICES.get(self.vel.get(), 8)),
              "--off-snap", str(self.num(self.off_snap, 3)),
              "--lyric-send", SEND_CHOICES.get(self.lyric_send.get(), "preset")]
        if self.num(self.bend_thin, 0) > 0:
            a += ["--bend", str(self.num(self.bend_thin, 0))]
        if self.plain.get():
            a.append("--plain")
        if self.keep_sysex.get():
            a.append("--keep-sysex")
        if not self.fix_bank.get():
            a.append("--keep-bank")
        return a

    # ---------- 変換 ----------
    def convert(self):
        midi = self.midi.get()
        if not midi or not os.path.exists(midi):
            messagebox.showwarning("変換", "MIDI ファイルを入れてください")
            return
        lyric = self.lyric.get()
        if lyric and not os.path.exists(lyric):
            messagebox.showwarning("変換", "歌詞テキストが見つかりません")
            return
        self.save_all()
        import time
        t_start = time.time()
        self.status.config(text="変換中…", foreground="#555")
        args = self.make_args(midi, lyric)
        self.log.delete("1.0", "end")
        self.log.insert("end", "smf2pmm " + " ".join(os.path.basename(a) if os.path.isabs(a) else a
                                                       for a in args) + "\n\n")
        out = io.StringIO()
        old_argv, old_input = sys.argv, builtins.input
        self.root.config(cursor="watch")
        self.root.update()
        try:
            smf2pmm = load_tools()              # 設定 (捨てる CH など) を毎回まっさらに
            sys.argv = ["smf2pmm"] + args
            builtins.input = lambda *a, **k: ""
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    smf2pmm.main()
                except SystemExit as e:
                    if e.code not in (None, 0):
                        print(e.code)
        except SystemExit as e:
            out.write(f"\n!! {e}\n")
        except Exception as e:
            out.write(f"\n!! エラー: {e!r}\n")
        finally:
            sys.argv, builtins.input = old_argv, old_input
            self.root.config(cursor="")
        self.log.insert("end", out.getvalue())
        self.log.see("end")
        self.report(out.getvalue(), t_start)

    def report(self, text, t_start):
        """結果を 色・音・ポップアップで知らせる
             できなかった (mzt が作られていない) → 赤 + エラー音 + ポップアップ
             できたが注意がある (!! の行)        → 橙 + 注意の音 + ポップアップ
             できた                              → 緑 (音とポップアップは無し)"""
        dst = None
        for line in text.splitlines():
            if line.startswith("出力 :"):
                dst = line.split(":", 1)[1].strip()
        ok = bool(dst) and os.path.exists(dst) and os.path.getmtime(dst) >= t_start - 1
        warns, block = [], False                 # 「!!」「注意」の行と その下の字下げした行
        for l in text.splitlines():
            if l.startswith("!!") or l.startswith("注意"):
                warns.append(l.strip()); block = True
            elif block and l.startswith("   ") and len(warns) < 16:
                warns.append("    " + l.strip())
            else:
                block = False
        if not ok:
            reason = "\n".join(warns) or (text.strip().splitlines() or ["(理由が分かりません)"])[-1]
            self.status.config(text="✖ 変換できませんでした", foreground="#c00000")
            self.beep("error")
            messagebox.showerror("変換できませんでした", f"{reason}\n\n(下の結果の欄も見てください)")
        elif warns:
            self.status.config(text=f"▲ 変換できました (注意あり): {os.path.basename(dst)}",
                               foreground="#c06000")
            self.beep("warn")
            messagebox.showwarning("注意", f"{os.path.basename(dst)} を作りましたが、注意があります:\n\n"
                                   + "\n".join(warns) + "\n\n(下の結果の欄も見てください)")
        else:
            self.status.config(text=f"● 変換できました: {os.path.basename(dst)}", foreground="#008000")

    def beep(self, kind):
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONHAND if kind == "error" else winsound.MB_ICONEXCLAMATION)
        except (ImportError, RuntimeError):
            self.root.bell()


def main():
    root = TkinterDnD.Tk() if HAVE_DND else tk.Tk()
    app = App(root)
    st = os.environ.get("PMM_GUI_SELFTEST")       # 動作確認用: 変換して結果をこのファイルに書いて終わる
    if st:
        app.convert()
        with open(st, "w", encoding="utf-8") as f:
            f.write(app.log.get("1.0", "end"))
        root.destroy()
        return
    root.protocol("WM_DELETE_WINDOW", lambda: (app.player.stop(), app.save_all(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()
