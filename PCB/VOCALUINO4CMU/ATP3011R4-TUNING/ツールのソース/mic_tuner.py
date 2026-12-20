# -*- coding: utf-8 -*-
"""
MIC-TUNER マイク内蔵チューナー（ATP3011 OSCCAL調整用）

  マイクで測る : チップの声をPCのマイクで拾い、音名・ずれ・OSCCALの提案値を出す
  耳で合わせる : 音階を選んで［視聴］でPCから音を鳴らし、近い音階で［設定］

単体でも起動できます（COMポートは使いません）。
ATP-TUNERから開く場合:
    import mic_tuner
    mic_tuner.open_window(parent, get_osccal=..., on_apply=...)
詳しくは README.md を参照。
"""
import math
import queue
import collections
import tkinter as tk
from tkinter import ttk

import numpy as np

SR = 44100          # サンプリング周波数
FRAME = 4096        # 解析フレーム長 (約93ms)
FMIN, FMAX = 80.0, 2000.0
CENT_PER_STEP = 7.5  # OSCCAL 1段あたりのセント
SOUND_DB = -70.0     # これより大きければ「何か音が入っている」とみなす
ADVISE_SEC = 8.0     # 音が入っているのに判定が出ない状態がこの秒数続いたら案内を出す
ADVISE_TEXT = ("音は届いていますが、音程を判定できません。\n"
               "・「オーディオの強化」がオンだと、チップの声が消されることがあります。\n"
               "　［設定］→［システム］→［サウンド］→ 使っているマイク →「オーディオの強化」を「オフ」にして、"
               "［停止］→［開始］を押し直してください。\n"
               "・チップをマイクに近づけるか、音量しきい値を左へ下げてみてください。")
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


# ---------------------------------------------------------------- 音程検出(MPM)
def detect_pitch(x, sr=SR, fmin=FMIN, fmax=FMAX, k=0.88):
    """McLeod Pitch Method。周波数(Hz)と明瞭度(0-1)を返す。検出できなければ (None, 0)"""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    # 電源ハム(50/60Hz)と直流を除く（70Hz以下をカット）
    X = np.fft.rfft(x - x.mean())
    X[: int(70.0 * n / sr) + 1] = 0
    x = np.fft.irfft(X, n)
    tau_min = max(2, int(sr / fmax))
    tau_max = min(n // 2, int(sr / fmin) + 1)

    nfft = 1 << (2 * n).bit_length()
    spec = np.fft.rfft(x, nfft)
    r = np.fft.irfft(spec * np.conj(spec), nfft)[:tau_max + 2]
    cs = np.concatenate(([0.0], np.cumsum(x * x)))
    taus = np.arange(tau_max + 2)
    m = cs[n - taus] + (cs[n] - cs[taus])
    with np.errstate(divide="ignore", invalid="ignore"):
        nsdf = np.where(m > 0, 2.0 * r / m, 0.0)

    # 正の山ごとに一番高い点（キー極大）を集める
    peaks = []
    t = 1
    while t <= tau_max and nsdf[t] > 0:       # 最初の正の山(遅れ0付近)は飛ばす
        t += 1
    while t <= tau_max:
        while t <= tau_max and nsdf[t] <= 0:
            t += 1
        best = None
        while t <= tau_max and nsdf[t] > 0:
            if best is None or nsdf[t] > nsdf[best]:
                best = t
            t += 1
        if best is not None and best >= tau_min and best < tau_max + 1:
            peaks.append(best)
    if not peaks:
        return None, 0.0

    top = max(nsdf[p] for p in peaks)
    tau = next(p for p in peaks if nsdf[p] >= k * top)   # 一番高い山の88%以上で最初の山＝基本周期

    a, b, c = nsdf[tau - 1], nsdf[tau], nsdf[tau + 1]
    den = a - 2 * b + c
    shift = 0.5 * (a - c) / den if den != 0 else 0.0
    return sr / (tau + shift), float(b)


def describe(freq):
    """周波数 -> (音名, 最寄り音からのセント, Aからのセント)"""
    semi = 12.0 * math.log2(freq / 440.0)          # A4からの半音数
    nearest = round(semi)
    cents_near = (semi - nearest) * 100.0
    midi = 69 + nearest
    name = f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"
    rel_a = ((semi + 6.0) % 12.0) - 6.0             # オクターブ無視でAからのずれ
    return name, cents_near, rel_a * 100.0


# ---------------------------------------------------------------- 視聴用の音
def _make_tone(k, octave, dur, sr=44100):
    """音階k(0=C..11=B)の波形（倍音入りで声に近い音色）。float32 の numpy 配列"""
    midi = 12 * (octave + 1) + k
    f = 440.0 * 2 ** ((midi - 69) / 12)
    t = np.arange(int(sr * dur)) / sr
    y = sum((0.55 ** (h - 1)) * np.sin(2 * np.pi * f * h * t) for h in range(1, 7))
    env = np.minimum(1, np.minimum(t / 0.03, (dur - t) / 0.08))
    return (0.25 * y / np.max(np.abs(y)) * env).astype(np.float32)


def play_note(k, octave=4, dur=1.2):
    """音階k(0=C..11=B)をPCから鳴らす。
    Windows では標準の winsound で「既定のスピーカー」に出す（sounddevice より確実）。
    それ以外や winsound が使えないときは sounddevice で鳴らす。
    成功なら None、失敗ならエラーの文字列を返す（ATP-TUNER本体からも使う）"""
    sr = 44100
    y = _make_tone(k, octave, dur, sr)
    try:
        import winsound
        import wave
        import tempfile
        import os
        path = os.path.join(tempfile.gettempdir(), "atp_tuner_listen.wav")
        pcm = (y * 32767).astype("<i2").tobytes()
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm)
        winsound.PlaySound(None, 0)   # 鳴っている途中なら止める
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return None
    except Exception:
        pass                          # Windows 以外、または winsound で失敗 → sounddevice で鳴らす
    try:
        import sounddevice as sd
        sd.play(y, sr)
        return None
    except ImportError:
        return "sounddevice が未インストールです"
    except Exception as e:
        return f"再生できません: {e}"


# ---------------------------------------------------------------- GUI
class App:
    def __init__(self, root, get_osccal=None, on_apply=None):
        """get_osccal(): 今のOSCCAL(16進文字列)を返す関数（ATP-TUNERから渡す）
           on_apply(hex): 提案値を受け取る関数（ATP-TUNERの「新しい値」に入れる）"""
        self.root = root
        self.get_osccal = get_osccal
        self.on_apply = on_apply
        self.last_new = None
        root.title("MIC-TUNER マイク内蔵チューナー")
        root.minsize(700, 640)
        self.q = queue.Queue()
        self.buf = np.zeros(FRAME, dtype=np.float32)
        self.stream = None
        self.voiced = []          # 今の発声中の周波数
        self.silent_frames = 0
        self.history = collections.deque(maxlen=10)
        self.blocks = 0           # 受け取ったブロック数（診断用）
        self.peak = 0.0
        self.cb_status = ""
        self.started_at = 0.0     # ［開始］した時刻
        self.ok_seen = False      # 一度でも「OK」判定が出たか
        self.sound_frames = 0     # 音が入っていたフレーム数

        # --- マイク選択
        top = ttk.Frame(root, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="マイク").pack(side="left")
        self.dev_var = tk.StringVar()
        self.dev_combo = ttk.Combobox(top, textvariable=self.dev_var, width=45, state="readonly")
        self.dev_combo.pack(side="left", padx=4)
        ttk.Button(top, text="開始", command=self.start).pack(side="left", padx=2)
        ttk.Button(top, text="停止", command=self.stop).pack(side="left", padx=2)
        self.status = ttk.Label(top, text="停止中")
        self.status.pack(side="left", padx=8)

        # --- 共通: 今のOSCCAL
        cur = ttk.Frame(root, padding=(8, 0))
        cur.pack(fill="x")
        ttk.Label(cur, text="今のOSCCAL(16進)  ※ATP-TUNERの「今の値」を入れる").pack(side="left")
        self.cur_var = tk.StringVar(value="BF")
        ttk.Entry(cur, textvariable=self.cur_var, width=5).pack(side="left", padx=4)

        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        mic = ttk.Frame(nb)
        ear = ttk.Frame(nb, padding=8)
        nb.add(mic, text="  マイクで測る  ")
        nb.add(ear, text="  耳で合わせる（視聴）  ")

        # --- 感度
        sens = ttk.Frame(mic, padding=(8, 0))
        sens.pack(fill="x")
        ttk.Label(sens, text="音量しきい値").pack(side="left")
        self.gate_db = tk.DoubleVar(value=-50.0)
        ttk.Scale(sens, from_=-80, to=-10, variable=self.gate_db, length=160,
                  command=lambda v: self.gate_lbl.config(text=f"{float(v):.0f} dB")).pack(side="left", padx=4)
        self.gate_lbl = ttk.Label(sens, text="-50 dB", width=7)
        self.gate_lbl.pack(side="left")
        ttk.Label(sens, text="入力レベル").pack(side="left", padx=(12, 0))
        self.level = ttk.Progressbar(sens, length=160, maximum=80)
        self.level.pack(side="left", padx=4)
        self.level_lbl = ttk.Label(sens, text="-- dB", width=8)
        self.level_lbl.pack(side="left")

        sens2 = ttk.Frame(mic, padding=(8, 2))
        sens2.pack(fill="x")
        ttk.Label(sens2, text="明瞭度しきい値").pack(side="left")
        self.clar = tk.DoubleVar(value=0.5)
        ttk.Scale(sens2, from_=0.2, to=0.95, variable=self.clar, length=160,
                  command=lambda v: self.clar_lbl.config(text=f"{float(v):.2f}")).pack(side="left", padx=4)
        self.clar_lbl = ttk.Label(sens2, text="0.50", width=7)
        self.clar_lbl.pack(side="left")
        self.why = ttk.Label(sens2, text="", foreground="#606060")
        self.why.pack(side="left", padx=12)

        self.diag = ttk.Label(mic, text="", foreground="#a00000", padding=(8, 2), wraplength=660,
                              justify="left")
        self.diag.pack(fill="x")

        # --- リアルタイム表示
        live = ttk.LabelFrame(mic, text="リアルタイム", padding=8)
        live.pack(fill="x", padx=8, pady=6)
        self.live_lbl = ttk.Label(live, text="-- Hz", font=("", 20, "bold"))
        self.live_lbl.pack()
        self.canvas = tk.Canvas(live, width=420, height=60, bg="white")
        self.canvas.pack(pady=4)
        self.draw_meter(None)

        # --- 判定結果
        res = ttk.LabelFrame(mic, text="判定結果（1回の発声ごと）", padding=8)
        res.pack(fill="x", padx=8, pady=6)
        self.res_lbl = ttk.Label(res, text="チップで「ラ」の音を出してください", font=("", 14, "bold"))
        self.res_lbl.pack(anchor="w")
        row = ttk.Frame(res)
        row.pack(anchor="w", pady=4)
        self.sug_lbl = ttk.Label(row, text="→ 提案値: --", font=("", 12, "bold"))
        self.sug_lbl.pack(side="left", padx=8)
        self.apply_btns = []
        self.add_apply_btn(row)

        # --- 履歴
        hist = ttk.LabelFrame(mic, text="履歴（ばらつき確認用）", padding=8)
        hist.pack(fill="both", expand=True, padx=8, pady=6)
        self.hist_txt = tk.Text(hist, height=8, width=60)
        self.hist_txt.pack(fill="both", expand=True)
        self.stat_lbl = ttk.Label(hist, text="")
        self.stat_lbl.pack(anchor="w")

        self.build_ear_tab(ear)

        self.load_devices()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(50, self.tick)

    # ---------- オーディオ
    def load_devices(self):
        try:
            import sounddevice as sd
        except ImportError:
            self.status.config(text="sounddevice が未インストールです (pip install sounddevice)")
            return
        self.devices = []
        names = []
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0:
                self.devices.append(i)
                names.append(f"{i}: {d['name']}")
        self.dev_combo["values"] = names
        try:
            default_in = sd.default.device[0]
            if default_in in self.devices:
                self.dev_combo.current(self.devices.index(default_in))
            elif names:
                self.dev_combo.current(0)
        except Exception:
            if names:
                self.dev_combo.current(0)

    def start(self):
        import sounddevice as sd
        self.stop()
        if not self.dev_var.get():
            return
        dev = int(self.dev_var.get().split(":")[0])
        self.blocks, self.peak, self.cb_status = 0, 0.0, ""
        import time
        self.started_at = time.time()
        self.ok_seen = False
        self.sound_frames = 0
        self.buf[:] = 0
        global SR
        tried = []
        for rate in (44100, int(sd.query_devices(dev)["default_samplerate"]), 48000):
            if rate in tried:
                continue
            tried.append(rate)
            try:
                self.stream = sd.InputStream(device=dev, channels=1, samplerate=rate,
                                             blocksize=1024, dtype="float32",
                                             callback=self.audio_cb)
                self.stream.start()
                SR = rate
                self.status.config(text=f"聞き取り中 ({rate} Hz)")
                self.diag.config(text="")
                return
            except Exception as e:
                self.stream = None
                err = e
        self.status.config(text="開始できません")
        self.diag.config(text=f"マイクを開けません: {err}")

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.status.config(text="停止中")

    def audio_cb(self, indata, frames, time_info, status):
        if status:
            self.cb_status = str(status)
        self.q.put(indata[:, 0].copy())

    def check_input(self):
        """音が届いているかを画面に出す"""
        if self.blocks == 0:
            self.diag.config(text="マイクからデータが来ていません。別のマイクを選んで［開始］を押し直してください。", foreground="#a00000")
        elif self.blocks > 80 and self.peak == 0.0:
            self.diag.config(text="マイクの音が完全に0です。Windowsの［設定］→［プライバシーとセキュリティ］→［マイク］で"
                                  "「デスクトップ アプリにマイクへのアクセスを許可する」をオンにしてください。", foreground="#a00000")
        elif self.need_advice():
            self.diag.config(text=ADVISE_TEXT, foreground="#a00000")
        elif self.cb_status:
            self.diag.config(text=f"受信 {self.blocks} ブロック / 最大 {self.peak:.4f} / 警告: {self.cb_status}", foreground="#a00000")
        else:
            self.diag.config(text=f"受信 {self.blocks} ブロック / 最大 {self.peak:.4f}", foreground="#606060")

    def need_advice(self):
        """音は入っているのに、しばらく一度も判定が出ないか"""
        import time
        if self.ok_seen or self.started_at == 0.0:
            return False
        if time.time() - self.started_at < ADVISE_SEC:
            return False
        return self.sound_frames >= 20      # 約1秒ぶん以上、音が入っていた

    def add_apply_btn(self, parent):
        """ATP-TUNERから開いたときだけ「新しい値に入れる」ボタンを出す"""
        if self.on_apply is None:
            return
        b = ttk.Button(parent, text="ATP-TUNERの新しい値に入れる", command=self.do_apply)
        b.pack(side="left", padx=8)
        b.state(["disabled"])
        self.apply_btns.append(b)

    def do_apply(self):
        if self.last_new is not None and self.on_apply is not None:
            self.on_apply(f"{self.last_new:02X}")

    # ---------- 耳で合わせる（視聴・設定）
    def build_ear_tab(self, ear):
        self.sel_note = None
        self.playing_until = 0.0

        ttk.Label(ear, text="① ATP-TUNERの［ラの音を出す］でチップの声を聞く\n"
                            "② 音階を選んで［視聴］ → PCから同じ高さの音が鳴るので聞き比べる\n"
                            "③ チップの声に一番近い音階で［設定］ → 提案値をATP-TUNERの「新しい値」に入れて［書く］",
                  justify="left", wraplength=620).pack(anchor="w")

        octf = ttk.Frame(ear)
        octf.pack(anchor="w", pady=(8, 2))
        ttk.Label(octf, text="オクターブ").pack(side="left")
        self.oct_var = tk.IntVar(value=4)
        for o, lab in ((3, "低い(3)"), (4, "標準(4)"), (5, "高い(5)")):
            ttk.Radiobutton(octf, text=lab, value=o, variable=self.oct_var).pack(side="left", padx=4)
        ttk.Label(octf, text="（聞き比べやすい高さを選ぶ。計算には影響しません）",
                  foreground="#606060").pack(side="left", padx=6)

        kb = ttk.Frame(ear)
        kb.pack(anchor="w", pady=6)
        self.note_btns = {}
        black = {1: 0, 3: 1, 6: 3, 8: 4, 10: 5}     # 黒鍵: 白鍵の何番目の右上か
        white = [0, 2, 4, 5, 7, 9, 11]
        for i, n in black.items():
            b = tk.Button(kb, text=NOTE_NAMES[i], width=4, command=lambda k=i: self.select_note(k))
            b.grid(row=0, column=n * 2 + 1, columnspan=2, padx=1, pady=1)
            self.note_btns[i] = b
        for j, i in enumerate(white):
            b = tk.Button(kb, text=NOTE_NAMES[i], width=4, command=lambda k=i: self.select_note(k))
            b.grid(row=1, column=j * 2, columnspan=2, padx=1, pady=1)
            self.note_btns[i] = b
        self.btn_bg = self.note_btns[0].cget("bg")

        side = ttk.Frame(kb)
        side.grid(row=0, column=16, rowspan=2, padx=(12, 0))
        ttk.Button(side, text="視聴", width=8, command=self.listen).pack(pady=1)
        ttk.Button(side, text="設定", width=8, command=self.apply_note).pack(pady=1)

        self.ear_lbl = ttk.Label(ear, text="音階を選んでください", font=("", 13, "bold"))
        self.ear_lbl.pack(anchor="w", pady=(6, 2))
        sugrow = ttk.Frame(ear)
        sugrow.pack(anchor="w")
        self.ear_sug = ttk.Label(sugrow, text="→ 提案値: --", font=("", 12, "bold"))
        self.ear_sug.pack(side="left")
        self.add_apply_btn(sugrow)

        fin = ttk.LabelFrame(ear, text="仕上げ（Aになったあと）", padding=6)
        fin.pack(fill="x", pady=(10, 0))
        ttk.Label(fin, text="A(440Hz)とチップの声を交互に聞いて、うなりや高低で1段ずつ調整します。\n"
                            "耳では数段の誤差が出ます。気になる人はマイクで測る方法を使ってください。",
                  justify="left", wraplength=620).pack(anchor="w")
        ttk.Button(fin, text="A を鳴らす", command=lambda: self.play_tone(9)).pack(anchor="w", pady=4)

    def select_note(self, k):
        self.sel_note = k
        for i, b in self.note_btns.items():
            b.config(bg="#7fc97f" if i == k else self.btn_bg)
        self.ear_lbl.config(text=f"選択中: {NOTE_NAMES[k]}　［視聴］で音を確認、近ければ［設定］")

    def listen(self):
        if self.sel_note is None:
            self.ear_lbl.config(text="先に音階を選んでください")
            return
        self.play_tone(self.sel_note)

    def play_tone(self, k, dur=1.2):
        """音階k(0=C..11=B)を選択オクターブで鳴らす"""
        err = play_note(k, self.oct_var.get(), dur)
        if err:
            self.ear_lbl.config(text=err)
            return
        # 自分の音をマイクが拾って判定しないよう、鳴らしている間は判定を止める
        import time
        self.playing_until = time.time() + dur + 0.3

    def apply_note(self):
        if self.sel_note is None:
            self.ear_lbl.config(text="先に音階を選んでください")
            return
        k = self.sel_note
        rel = ((k - 9 + 6) % 12) - 6          # Aから何半音か (-6..+5)
        steps = -rel * 100.0 / CENT_PER_STEP
        if rel == 0:
            self.ear_lbl.config(text="A に合っています。仕上げは下の［A を鳴らす］で聞き比べ")
        else:
            self.ear_lbl.config(text=f"チップは {NOTE_NAMES[k]}（Aから {rel:+d}半音）")
        self.ear_sug.config(text=self.suggest_text(steps))

    def suggest_text(self, steps):
        if self.get_osccal is not None:
            try:
                v = self.get_osccal()
                if v:
                    self.cur_var.set(v)
            except Exception:
                pass
        try:
            cur = int(self.cur_var.get(), 16)
        except ValueError:
            return "→ 提案値: 今のOSCCALを16進で入れてください"
        if cur == 0xFF:
            cur = 0xBF                          # FF(未設定)は工場値=BF相当として計算
        new = int(round(cur + steps))
        clamp = ""
        if new < 0x80:
            new, clamp = 0x80, "（下限。書いてもう一度確認）"
        elif new > 0xFE:
            new, clamp = 0xFE, "（上限。書いてもう一度確認）"
        self.last_new = new
        if self.on_apply is not None:
            for b in self.apply_btns:
                b.state(["!disabled"])
        return f"→ 提案値: {new:02X}  ({steps:+.0f}段){clamp}"

    # ---------- 解析ループ
    def tick(self):
        got = False
        while True:
            try:
                blk = self.q.get_nowait()
            except queue.Empty:
                break
            self.buf = np.concatenate((self.buf, blk))[-FRAME:]
            self.blocks += 1
            self.peak = max(self.peak, float(np.max(np.abs(blk))))
            got = True
        if self.stream is not None:
            self.check_input()
        try:
            if got:
                self.analyze()
        except Exception as e:
            self.diag.config(text=f"解析エラー: {type(e).__name__}: {e}", foreground="#a00000")
        self.root.after(50, self.tick)

    def analyze(self):
        rms = float(np.sqrt(np.mean(self.buf ** 2)))
        db = 20 * math.log10(rms) if rms > 1e-9 else -120.0
        self.level["value"] = max(0.0, db + 80)
        self.level_lbl.config(text=f"{db:.0f} dB")
        if db > SOUND_DB:
            self.sound_frames += 1
        freq, conf = (None, 0.0)
        import time
        if time.time() < self.playing_until:
            self.why.config(text="PCの音を再生中（判定停止）", foreground="#606060")
            self.voiced = []
        elif db >= self.gate_db.get():
            freq, conf = detect_pitch(self.buf, sr=SR)
            if freq is None:
                self.why.config(text="音程が見つからない", foreground="#a00000")
            elif conf < self.clar.get():
                self.why.config(text=f"明瞭度不足 {conf:.2f}（{freq:.0f} Hz?）", foreground="#a00000")
            else:
                self.why.config(text=f"OK 明瞭度 {conf:.2f}", foreground="#008000")
                self.ok_seen = True
        else:
            self.why.config(text="音量不足（しきい値以下）", foreground="#606060")

        if freq and conf >= self.clar.get():
            name, cn, _ = describe(freq)
            self.live_lbl.config(text=f"{freq:7.1f} Hz   {name}  {cn:+.0f}¢")
            self.draw_meter(cn)
            self.voiced.append(freq)
            self.silent_frames = 0
        else:
            self.live_lbl.config(text="-- Hz")
            self.draw_meter(None)
            self.silent_frames += 1
            # 約0.3秒無音が続いたら1回分の発声として確定
            if self.silent_frames >= 6 and self.voiced:
                self.finish_utterance()

    def finish_utterance(self):
        v = self.voiced
        self.voiced = []
        if len(v) < 3:
            return
        # 出だしと語尾の揺れを除いて、真ん中60%の中央値
        n = len(v)
        core = v[int(n * 0.2): max(int(n * 0.8), int(n * 0.2) + 1)]
        f = float(np.median(core))
        name, cn, ca = describe(f)
        steps = -ca / CENT_PER_STEP
        self.res_lbl.config(text=f"{f:.1f} Hz  ／ {name}  ／ Aから {ca:+.0f}¢")
        self.sug_lbl.config(text=self.suggest_text(steps))

        self.history.append(ca)
        self.hist_txt.insert("end", f"{f:8.1f} Hz  {name:4s}  Aから {ca:+6.1f}¢  ({len(v)}フレーム)\n")
        self.hist_txt.see("end")
        if len(self.history) >= 2:
            arr = np.array(self.history)
            self.stat_lbl.config(text=f"直近{len(arr)}回  平均 {arr.mean():+.1f}¢  "
                                      f"ばらつき(標準偏差) {arr.std():.1f}¢  "
                                      f"= 約{arr.std() / CENT_PER_STEP:.1f}段")

    # ---------- メーター
    def draw_meter(self, cents):
        c = self.canvas
        c.delete("all")
        W, H = 420, 60
        c.create_rectangle(W / 2 - 21, 5, W / 2 + 21, H - 20, fill="#d8f5d8", outline="")
        for k in range(-50, 51, 10):
            x = W / 2 + k * 4
            c.create_line(x, H - 25, x, H - 18 if k % 50 else H - 30)
            if k % 25 == 0:
                c.create_text(x, H - 8, text=f"{k:+d}" if k else "0", font=("", 8))
        if cents is not None:
            x = W / 2 + max(-50, min(50, cents)) * 4
            color = "green" if abs(cents) <= 5 else "red"
            c.create_line(x, 3, x, H - 20, width=4, fill=color)

    def on_close(self):
        self.stop()
        self.root.destroy()


def open_window(parent, get_osccal=None, on_apply=None):
    """ATP-TUNERなど別のtkinterアプリから、子ウィンドウとして開く"""
    win = tk.Toplevel(parent)
    App(win, get_osccal=get_osccal, on_apply=on_apply)
    return win


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
