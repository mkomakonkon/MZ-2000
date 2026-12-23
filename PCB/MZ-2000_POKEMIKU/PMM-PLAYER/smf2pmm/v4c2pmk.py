# -*- coding: utf-8 -*-
"""
v4c2pmk.py  -  V4C-xxx.ino の歌詞を MZ-POKEMIKU 用の MZT に変換する

  使い方:  python v4c2pmk.py V4C-YAMATO.ino            (ファイルを D&D でも可)
           python v4c2pmk.py PMK-YAMATO_LYRIC.txt      (歌詞テキストからも作れる)
           python v4c2pmk.py V4C-YAMATO.ino --addr C000

  出力:    同じフォルダに PMK-<曲名>_LYRIC.mzt   (V4C-YAMATO.ino -> PMK-YAMATO_LYRIC.mzt)
           ※ 曲データと 1 つにまとめる時は cmu2bgm.py --lyric を使う (PMK-<曲名>.mzt)
           MZ で LOAD して USR($C000) を実行すると、歌詞を 9Eh に送る
           (先に "C" で歌詞を消してから "L..." を送る)

  変換の決まり (V4C の string_table 1 つ = ポケミクの 1 音):
    ・発声文字列の最初の 1 音だけを使う   "kaaaa" -> ka, "siinnn" -> si
    ・""(無音 m) は「*」= 歌わない音
    ・"n----" は ん
    ・2 音以上の文字列 ("gin" "sen" など) は最初の 1 音だけになる (ん は落ちる)
      -> 一覧を表示するので、必要なら MIDI 側で音符を分けて、歌詞も分ける
"""
import os
import re
import sys

# ファームの kana_tbl と同じ読み (長い方から一致させる)
KANA = """a i u e o ka ki ku ke ko ga gi gu ge go kya kyu kyo gya gyu gyo
sa swi su se so za zwi zu ze zo si shi sya sha syu shu sye she syo sho
zi ji di zya ja jya zyu ju jyu zye je jye zyo jo jyo
ta thi twu te to da dhi dwu de do thu dhu ti chi tya cha tyu chu tye che tyo cho
tsa tsi tu tsu du tse tso na ni nu ne no nya nyu nyo ha hi hu fu he ho
ba bi bu be bo pa pi pu pe po hya hyu hyo bya byu byo pya pyu pyo
fa fi fyu fe fo ma mi mu me mo mya myu myo ya yu yo ra ri ru re ro
rya ryu ryo wa wi we wo n""".split()
KANA.sort(key=len, reverse=True)
VOWELS = "aiueo"


# ポケミクの文字コード (ファームの kana_tbl と同じ。しゃ・じゃ・ちゃ行は「あ段」が先)
KANA_CODE = {
    "a": 0, "i": 1, "u": 2, "e": 3, "o": 4, "ka": 5, "ki": 6, "ku": 7,
    "ke": 8, "ko": 9, "ga": 10, "gi": 11, "gu": 12, "ge": 13, "go": 14, "kya": 15,
    "kyu": 16, "kyo": 17, "gya": 18, "gyu": 19, "gyo": 20, "sa": 21, "swi": 22, "su": 23,
    "se": 24, "so": 25, "za": 26, "zwi": 27, "zu": 28, "ze": 29, "zo": 30, "sya": 31,
    "sha": 31, "si": 32, "shi": 32, "syu": 33, "shu": 33, "sye": 34, "she": 34, "syo": 35,
    "sho": 35, "zya": 36, "ja": 36, "jya": 36, "zi": 37, "ji": 37, "di": 37, "zyu": 38,
    "ju": 38, "jyu": 38, "zye": 39, "je": 39, "jye": 39, "zyo": 40, "jo": 40, "jyo": 40,
    "ta": 41, "thi": 42, "twu": 43, "te": 44, "to": 45, "da": 46, "dhi": 47, "dwu": 48,
    "de": 49, "do": 50, "thu": 51, "dhu": 52, "tya": 53, "cha": 53, "ti": 54, "chi": 54,
    "tyu": 55, "chu": 55, "tye": 56, "che": 56, "tyo": 57, "cho": 57, "tsa": 58, "tsi": 59,
    "tu": 60, "tsu": 60, "du": 28, "tse": 61, "tso": 62, "na": 63, "ni": 64, "nu": 65,
    "ne": 66, "no": 67, "nya": 68, "nyu": 69, "nyo": 70, "ha": 71, "hi": 72, "hu": 73,
    "fu": 73, "he": 74, "ho": 75, "ba": 76, "bi": 77, "bu": 78, "be": 79, "bo": 80,
    "pa": 81, "pi": 82, "pu": 83, "pe": 84, "po": 85, "hya": 86, "hyu": 87, "hyo": 88,
    "bya": 89, "byu": 90, "byo": 91, "pya": 92, "pyu": 93, "pyo": 94, "fa": 95, "fi": 96,
    "fyu": 97, "fe": 98, "fo": 99, "ma": 100, "mi": 101, "mu": 102, "me": 103, "mo": 104,
    "mya": 105, "myu": 106, "myo": 107, "ya": 108, "yu": 109, "yo": 110, "ra": 111, "ri": 112,
    "ru": 113, "re": 114, "ro": 115, "rya": 116, "ryu": 117, "ryo": 118, "wa": 119, "wi": 120,
    "we": 121, "wo": 4, "n": 123
}
VOWEL_CODE = {"a": 0, "i": 1, "u": 2, "e": 3, "o": 4}


def syllable_code(syl):
    """ローマ字 1 音 -> ポケミクの文字コード"""
    return KANA_CODE[syl]


def vowel_code(syl):
    """「-」で伸ばす時の母音のコード (ん は ん)"""
    return VOWEL_CODE.get(syl[-1], KANA_CODE["n"])


def first_syllable(s):
    """発声文字列の最初の 1 音 (ローマ字) と、残りを返す。読めなければ None"""
    s = s.lower()
    if not s:
        return "*", ""
    if s[0] == "n" and (len(s) == 1 or not (s[1] in VOWELS or s[1] == "y")):
        return "n", s[1:]
    for k in KANA:
        if s.startswith(k):
            return k, s[len(k):]
    return None, s


def strip_tail(syl, rest):
    """伸ばし (同じ母音の繰り返し / - / _ ) を除いた残り。空なら 1 音だけの文字列"""
    v = syl[-1] if syl not in ("*",) else ""
    t = rest.lstrip(v + "-_") if v else rest
    return t.strip("-_")


def split_syllables(s):
    """ローマ字を音節に分ける ("gin" -> [gi, n])。' は区切り。読めなければ None"""
    out = []
    s = s.lower()
    while s:
        if s[0] == "'":
            s = s[1:]; continue
        syl, rest = first_syllable(s)
        if syl is None or syl == "*":
            return None
        out.append(syl)
        s = rest
    return out


def join_syllables(syls):
    """音節をつなぐ。ん の次が母音か y の時だけ ' を入れる (n'a = ん あ)"""
    r = ""
    for x in syls:
        if r.endswith("n") and x[0] in VOWELS + "y":
            r += "'"
        r += x
    return r


def parse_compound(tok):
    """'2gin' -> (2, [gi, n])。1 つの音符を N 等分し、前から音節を当てる
       (最後の音節は余りを全部伸ばす)。分割の表記でなければ None"""
    m = re.fullmatch(r"([234])([a-z']+)", tok.lower())
    if not m:
        return None
    syls = split_syllables(m.group(2))
    n = int(m.group(1))
    if not syls or len(syls) < 2 or len(syls) > n:
        return None
    return n, syls


def content_syllables(s):
    """V4C の発声文字列を音節に分ける (伸ばしを除く) "kaaiiii" -> [ka, i]"""
    out = []
    s = s.lower()
    while s:
        syl, rest = first_syllable(s)
        if syl is None or syl == "*":
            return out, s
        out.append(syl)
        s = strip_tail(syl, rest) if syl != "n" else rest.lstrip("n-_")
        s = s.lstrip("-_")
    return out, ""


def parse_ino(path):
    src = open(path, encoding="utf-8", errors="replace").read()
    src_nc = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    defs = {}
    for m in re.finditer(r'const\s+char\s+(\w+)\s*\[\s*\]\s*PROGMEM\s*=\s*"([^"]*)"\s*;', src_nc):
        defs[m.group(1)] = m.group(2)
    m = re.search(r"string_table\s*\[\s*\]\s*PROGMEM\s*=\s*\{(.*?)\};", src_nc, flags=re.S)
    if not m:
        raise SystemExit("string_table が見つかりません")
    body = re.sub(r"//[^\n]*", "", m.group(1))
    names = [x.strip() for x in body.split(",") if x.strip()]
    bpm = None
    b = re.search(r"#define\s+DEFAULT_BPM\s+([0-9.]+)", src_nc)
    if b:
        bpm = float(b.group(1))
    return defs, names, bpm


def sender_code(load):
    """9Eh に 00 まで送る Z80 ルーチン (11 バイト)。直後に送るデータを置く"""
    return bytes([
        0x21, (load + 11) & 0xFF, (load + 11) >> 8,   # LD HL,DATA
        0x7E,                                         # LOOP: LD A,(HL)
        0xB7,                                         # OR A
        0xC8,                                         # RET Z
        0xD3, 0x9E,                                   # OUT (9Eh),A
        0x23,                                         # INC HL
        0x18, 0xF8,                                   # JR LOOP
    ])



# 歌詞テキストのひな形に入れる 書き方の一覧 (PMK / PMM 共通)
LYRIC_REFERENCE = [
    "# ================= 書き方 =================",
    "# 1 音符に 1 つ。区切りは スペース か カンマ ( , 、 )。行の分け方は自由 (音の順番だけが意味を持つ)",
    "# あ a i u e o    か ka ki ku ke ko    さ sa si(shi) su se so    た ta ti(chi) tu(tsu) te to",
    "# な na ni nu ne no    は ha hi fu(hu) he ho    ま ma mi mu me mo    や ya yu yo",
    "# ら ra ri ru re ro    わ wa  を wo (お と同じ音)    ん n",
    "# が ga gi gu ge go    ざ za zi(ji) zu ze zo    だ da di du de do    ば ba bi bu be bo    ぱ pa pi pu pe po",
    "# きゃ kya kyu kyo    しゃ sya(sha) syu(shu) syo(sho)  しぇ sye(she)    ちゃ tya(cha) tyu(chu) tyo(cho)  ちぇ tye(che)",
    "# にゃ nya nyu nyo    ひゃ hya hyu hyo    みゃ mya myu myo    りゃ rya ryu ryo",
    "# ぎゃ gya gyu gyo    じゃ ja(jya zya) ju jo  じぇ je(jye zye)    びゃ bya byu byo    ぴゃ pya pyu pyo",
    "# ふぁ fa fi fe fo  ふゅ fyu    てぃ thi  てゅ thu  とぅ twu    でぃ dhi  でゅ dhu  どぅ dwu",
    "# つぁ tsa tsi tse tso    すぃ swi  ずぃ zwi    うぃ wi  うぇ we",
    "# *     歌わない (その音を鳴らさない)",
    "# -     前の音の母音を伸ばす (前が ん なら ん)",
    "# 2gin  1 つの音符を 2 等分して ぎ・ん    3tain = 3 分割で た・い・ん",
    "# 3gin  3 分割して前に詰め 残りを伸ばす (ぎ・ん—)    4gin = 4 分割 (ぎ・ん——)",
    "# 2n'a  ん の次が母音の時は ' で区切る (ん・あ)",
    "# 「# 小節 | 音符」の行は消さない (音符と歌詞の数を比べる)。# から行末はコメント",
    "# ==========================================",
]

def read_lyric_txt(path):
    """歌詞テキスト (PMK-xxx_LYRIC.txt) を読む
         1 行 = 1 小節 (行の区切りは自由。音の順番だけが意味を持つ)
         区切り: 空白・カンマ (, 、 全角スペースも可)   * = 歌わない音   - = 前の音を伸ばす   # から行末はコメント
         「# 12 | ...」の行は小節の見出し (音符の数と歌詞の数を比べるのに使う)
         「# BPM 144」でテンポ
    -> (音のリスト, 読めない, [(小節, 歌詞の数)], BPM)"""
    tokens, unknown, bars, bpm = [], [], [], None
    cur = None
    for ln, line in enumerate(open(path, encoding="utf-8-sig"), 1):
        line = line.rstrip("\n")
        m = re.match(r"\s*#\s*(\d+)\s*\|", line)
        if m:
            cur = [int(m.group(1)), 0]
            bars.append(cur)
            continue
        m = re.match(r"\s*#\s*BPM\s+(\d+)", line, re.I)
        if m:
            bpm = float(m.group(1))
            continue
        line = line.split("#", 1)[0]
        for c in ",、，\u3000":                 # カンマ・読点・全角スペースも区切り
            line = line.replace(c, " ")
        for t in line.split():
            t = t.lower()
            if t in ("*", "-") or t in KANA or parse_compound(t):
                tokens.append(t)
            else:
                unknown.append((ln, t, "(読めない)"))
                tokens.append("*")
            if cur is not None:
                cur[1] += 1
    return tokens, unknown, [tuple(b) for b in bars], bpm


def lyric_tokens(path):
    """.ino か .txt から (音のリスト, 読めない, 短縮, BPM, 小節ごとの数) を作る"""
    if path.lower().endswith(".txt"):
        tokens, unknown, bars, bpm = read_lyric_txt(path)
        return tokens, unknown, [], bpm, bars
    defs, names, bpm = parse_ino(path)
    tokens, unknown, shortened = [], [], []
    for idx, nm in enumerate(names):
        if nm not in defs:
            unknown.append((idx + 1, nm, "(定義なし)")); tokens.append("*"); continue
        syl, rest = first_syllable(defs[nm])
        if syl is None:
            unknown.append((idx + 1, nm, defs[nm])); tokens.append("*"); continue
        if strip_tail(syl, rest):
            syls, left = content_syllables(defs[nm])
            if 2 <= len(syls) <= 4 and not left:
                tok = f"{len(syls)}" + join_syllables(syls)   # 等分 (あとで 3gin などに直せる)
                shortened.append((nm, defs[nm], tok))
                tokens.append(tok)
                continue
            shortened.append((nm, defs[nm], syl + " (最初の 1 音だけ)"))
        tokens.append(syl)
    return tokens, unknown, shortened, bpm, None


def lyric_bytes(tokens):
    """9Eh に送るバイト列 ("C" CR, "L ..." CR, ..., 00)"""
    out = bytearray(b"C\r")
    line = "L"
    flat = []
    for t in tokens:
        c = parse_compound(t)
        flat += c[1] if c else [t]
    for t in flat:
        if len(line) + 1 + len(t) > 250:
            out += line.encode("ascii") + b"\r"; line = "L"
        line += (" " if len(line) > 1 else "") + t
    if len(line) > 1:
        out += line.encode("ascii") + b"\r"
    out += b"\x00"
    return bytes(out)


def make_lyric(path):
    """V4C-xxx.ino / PMK-xxx_LYRIC.txt -> (9Eh に送るバイト列, 音のリスト, 読めない, 短縮, BPM)"""
    tokens, unknown, shortened, bpm, _ = lyric_tokens(path)
    return lyric_bytes(tokens), tokens, unknown, shortened, bpm


def print_lyric_info(tokens, unknown, shortened):
    print(f"歌詞 : {len(tokens)} 音 (うち歌わない音 * = {tokens.count('*')})"
          f"   ファームの上限 2048 音")
    if len(tokens) > 2048:
        print("!! 2048 音を超えています。後ろが入りません")
    if unknown:
        print(f"!! 読めなかった {len(unknown)} 個 (歌わない音にしました):")
        for idx, nm, v in unknown:
            print(f"   {idx:4d} 番目(行)  {nm}  {v}")
    if shortened:
        print(f"注意: 2 音以上の文字列 (2xxx = 音符を 2 等分して歌う。3xxx/4xxx に直すと前に詰めて残りを伸ばす):")
        for nm, v, syl in dict.fromkeys(shortened):
            print(f"   {nm} = \"{v}\" -> {syl}")


def bpm_basic(b):
    if b % 4 == 0 and 12 <= b <= 240:
        return f"POKE $A018,{b // 4}:USR($A00F)"
    return (f"POKE $A018,61:USR($A00F):POKE $A018,{b // 10}:USR($A00F)"
            f":POKE $A018,{b % 10}:USR($A00F)")


def song_name(path):
    """ファイル名から曲名 (V4C- / PMK- / _BGM などを除く)"""
    stem = os.path.splitext(os.path.basename(path))[0]
    for pre in ("V4C-", "PMK-"):
        if stem.upper().startswith(pre):
            stem = stem[len(pre):]
    for suf in ("_LYRIC", "-BAS", "_BGM"):
        if stem.upper().endswith(suf):
            stem = stem[:-len(suf)]
    return stem


def build_mzt(name, load, data):
    body = sender_code(load) + data
    hdr = bytearray(128)
    hdr[0] = 0x01                                     # OBJ
    nm = name.encode("ascii", "replace")[:16] + b"\x0d"
    hdr[1:1 + len(nm)] = nm
    for i in range(1 + len(nm), 18):
        hdr[i] = 0x20
    hdr[0x12] = len(body) & 0xFF; hdr[0x13] = len(body) >> 8
    hdr[0x14] = load & 0xFF;      hdr[0x15] = load >> 8
    # 実行アドレスは 0000 (0 以外だと LOAD 後に実行されて暴走する)
    return bytes(hdr) + body


def main():
    args = [a for a in sys.argv[1:]]
    load = 0xC000
    if "--addr" in args:
        i = args.index("--addr")
        load = int(args[i + 1], 16)
        del args[i:i + 2]
    if not args:
        print(__doc__)
        input("Enter で終了")
        return
    path = args[0]
    data, tokens, unknown, shortened, bpm = make_lyric(path)
    name = "PMK-" + song_name(path) + "_LYRIC"
    dst = os.path.join(os.path.dirname(os.path.abspath(path)), name + ".mzt")
    mzt = build_mzt(name.upper(), load, data)
    open(dst, "wb").write(mzt)
    end = load + len(mzt) - 128 - 1
    print(f"入力 : {path}")
    print(f"出力 : {dst}")
    print_lyric_info(tokens, unknown, shortened)
    print(f"番地 : {load:04X}-{end:04X}   実行: USR(${load:04X})")
    if bpm:
        print(f"テンポ: スケッチの DEFAULT_BPM = {bpm:g}")
        print("   BASIC: " + bpm_basic(int(round(bpm))))
    if len(sys.argv) <= 2:
        input("Enter で終了")


if __name__ == "__main__":
    main()
