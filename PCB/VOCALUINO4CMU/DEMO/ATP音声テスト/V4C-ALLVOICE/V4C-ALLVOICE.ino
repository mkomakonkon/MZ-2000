/*
============================================================
  VOCALUINO4CMU - ATP3011 読み記号 発音チェック

  ファイル名 : V4C-ALLVOICE.ino  (V4C = VOCALUINO4CMU)
  作成日     : 2026-12-09
  目的       : ATP3011 データシート 14.4「読み記号表」の読み記号を、1つずつ発音させて確認する。
  ハード     : VOCALUINO4CMU 基板そのまま。CMU-800 の接続は不要。
               ATP3011 (atp1, I2C 0x2E) と D13(*ATP_RST) だけを使う。

【使い方】 シリアルモニタ 115200bps、改行あり(LF または CR+LF)
  起動すると、全ての読み記号を順番に自動で発音する(オートモード)。
  発音するたびに「番号 記号 かな 結果」をシリアルに表示する。
  最後に、ATP3011 がエラーを返した記号(=使えない記号)の一覧を表示する。

  入力              動作
  ---------------   -------------------------------------------
  (空行・Enterのみ)  次の記号を発音 (オートモードは止まる)
  B                  1つ前の記号を発音
  R                  今の記号をもう一度発音
  A                  オートモード 開始/停止 (今の位置から続ける)
  数字 (例 25)       その番号の記号へ移動して発音
  S                  発音形式の切り替え
                       歌形式  : 歌唱スケッチと同じ設定。母音を伸ばす (例 ti → tiiiiiii)
                       話形式  : セリフ(CV=63)と同じ設定。記号の後に "." を付けて普通に話す
  V数字 (例 V24)     歌形式の音の高さを VD 値 (0〜63) で指定 (既定 24 = C4)
  L                  記号の一覧を表示
  小文字の文字列     その文字列をそのまま発音 (例 chi, tsu, u'tinarase.)
                     歌形式なら最後の母音を伸ばす。話形式なら "." が無ければ付ける
============================================================
*/

#include <AquesTalk.h>
#include <Wire.h>
#include <avr/pgmspace.h>

AquesTalk atp1(AQTK_I2C_ADDR);   // デフォルトI2Cアドレス(0x2E)
#define ATP_ADDR 0x2E

const int PIN_ATP_RST = 13;      // *ATP_RST

// ---------- 設定 ----------
#define AUTO_GAP_MS     400      // オートモードで次の記号までの間
#define SING_EXTEND     10       // 歌形式で伸ばす母音の数
#define DEFAULT_VD      24       // 歌形式の音の高さ (VD値。24 = C4)
#define WAIT_TIMEOUT_MS 5000     // 発音完了待ちの上限

// ------------------------------------------------------------
// VD + 36 (MIDI NoteNo) から Aquestalk のピッチに変換 (V4C-SEISYUN と同じ)
// ------------------------------------------------------------
const uint16_t m2t[127] PROGMEM = {
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
230, //NOTE_C3,No_48
216, //NOTE_CS3,No_49
203, //NOTE_D3,No_50
190, //NOTE_DS3,No_51
179, //NOTE_E3,No_52
168, //NOTE_F3,No_53
157, //NOTE_FS3,No_54
147, //NOTE_G3,No_55
138, //NOTE_GS3,No_56
129, //NOTE_A3,No_57
121, //NOTE_AS3,No_58
113, //NOTE_B3,No_59
106, //NOTE_C4,No_60
98, //NOTE_CS4,No_61
92, //NOTE_D4,No_62
86, //NOTE_DS4,No_63
81, //NOTE_E4,No_64
75, //NOTE_F4,No_65
69, //NOTE_FS4,No_66
65, //NOTE_G4,No_67
60, //NOTE_GS4,No_68
55, //NOTE_A4,No_69
51, //NOTE_AS4,No_70
47, //NOTE_B4,No_71
44, //NOTE_C5,No_72
40, //NOTE_CS5,No_73
37, //NOTE_D5,No_74
34, //NOTE_DS5,No_75
31, //NOTE_E5,No_76
28, //NOTE_F5,No_77
25, //NOTE_FS5,No_78
23, //NOTE_G5,No_79
21, //NOTE_GS5,No_80
18, //NOTE_A5,No_81
16, //NOTE_AS5,No_82
14, //NOTE_B5,No_83
13, //NOTE_C6,No_84
11, //NOTE_CS6,No_85
9, //NOTE_D6,No_86
8, //NOTE_DS6,No_87
6, //NOTE_E6,No_88
5, //NOTE_F6,No_89
3, //NOTE_FS6,No_90
2, //NOTE_G6,No_91
1, //NOTE_GS6,No_92
0, //NOTE_A6,No_93
16, //NOTE_AS6,No_94
14, //NOTE_B6,No_95
13, //NOTE_C7,No_96
11, //NOTE_CS7,No_97
9, //NOTE_D7,No_98
8, //NOTE_DS7,No_99
6, //NOTE_E7,No_100
5, //NOTE_F7,No_101
3, //NOTE_FS7,No_102
2, //NOTE_G7,No_103
1, //NOTE_GS7,No_104
0, //NOTE_A7,No_105
16, //NOTE_AS7,No_106
14, //NOTE_B7,No_107
13, //NOTE_C8,No_108
11, //NOTE_CS8,No_109
9, //NOTE_D8,No_110
8, //NOTE_DS8,No_111
};

// ------------------------------------------------------------
// 読み記号表 (ATP3011 データシート 14.4)
// ※データシートの表は「ば行」と「ぱ行」の記号が入れ替わって印刷されているので、正しい組み合わせにしてある
// ------------------------------------------------------------
// 1行 = "記号 かな グループ"。SRAM を使わないよう、全部 PROGMEM に置く
const char PH_DATA[] PROGMEM =
  "a あ 母音・ん\n"
  "i い 母音・ん\n"
  "u う 母音・ん\n"
  "e え 母音・ん\n"
  "o お 母音・ん\n"
  "n ん 母音・ん\n"
  "nn ん 母音・ん\n"
  "ka か か行\n"
  "ki き か行\n"
  "ku く か行\n"
  "ke け か行\n"
  "ko こ か行\n"
  "kya きゃ か行\n"
  "kyu きゅ か行\n"
  "kye きぇ か行\n"
  "kyo きょ か行\n"
  "sa さ さ行\n"
  "si し さ行\n"
  "shi し さ行\n"
  "su す さ行\n"
  "se せ さ行\n"
  "so そ さ行\n"
  "sya しゃ さ行\n"
  "sha しゃ さ行\n"
  "syu しゅ さ行\n"
  "shu しゅ さ行\n"
  "sye しぇ さ行\n"
  "she しぇ さ行\n"
  "syo しょ さ行\n"
  "sho しょ さ行\n"
  "ta た た行\n"
  "ti ち た行\n"
  "chi ち た行\n"
  "tu つ た行\n"
  "tsu つ た行\n"
  "te て た行\n"
  "to と た行\n"
  "tya ちゃ た行\n"
  "cha ちゃ た行\n"
  "cya ちゃ た行\n"
  "tyu ちゅ た行\n"
  "chu ちゅ た行\n"
  "cyu ちゅ た行\n"
  "tye ちぇ た行\n"
  "che ちぇ た行\n"
  "cye ちぇ た行\n"
  "tyo ちょ た行\n"
  "cho ちょ た行\n"
  "cyo ちょ た行\n"
  "na な な行\n"
  "ni に な行\n"
  "nu ぬ な行\n"
  "ne ね な行\n"
  "no の な行\n"
  "nya にゃ な行\n"
  "nyu にゅ な行\n"
  "nye にぇ な行\n"
  "nyo にょ な行\n"
  "ha は は行\n"
  "hi ひ は行\n"
  "hu ふ は行\n"
  "fu ふ は行\n"
  "he へ は行\n"
  "ho ほ は行\n"
  "hya ひゃ は行\n"
  "hyu ひゅ は行\n"
  "hye ひぇ は行\n"
  "hyo ひょ は行\n"
  "ma ま ま行\n"
  "mi み ま行\n"
  "mu む ま行\n"
  "me め ま行\n"
  "mo も ま行\n"
  "mya みゃ ま行\n"
  "myu みゅ ま行\n"
  "mye みぇ ま行\n"
  "myo みょ ま行\n"
  "ya や や行\n"
  "yu ゆ や行\n"
  "ye いぇ や行\n"
  "yo よ や行\n"
  "ra ら ら行\n"
  "ri り ら行\n"
  "ru る ら行\n"
  "re れ ら行\n"
  "ro ろ ら行\n"
  "rya りゃ ら行\n"
  "ryu りゅ ら行\n"
  "rye りぇ ら行\n"
  "ryo りょ ら行\n"
  "wa わ わ行\n"
  "wi うぃ わ行\n"
  "we うぇ わ行\n"
  "wo を わ行\n"
  "ga が が行\n"
  "gi ぎ が行\n"
  "gu ぐ が行\n"
  "ge げ が行\n"
  "go ご が行\n"
  "gya ぎゃ が行\n"
  "gyu ぎゅ が行\n"
  "gye ぎぇ が行\n"
  "gyo ぎょ が行\n"
  "za ざ ざ行\n"
  "zi じ ざ行\n"
  "ji じ ざ行\n"
  "zu ず ざ行\n"
  "ze ぜ ざ行\n"
  "zo ぞ ざ行\n"
  "ja じゃ ざ行\n"
  "jya じゃ ざ行\n"
  "ju じゅ ざ行\n"
  "jyu じゅ ざ行\n"
  "je じぇ ざ行\n"
  "jye じぇ ざ行\n"
  "jo じょ ざ行\n"
  "jyo じょ ざ行\n"
  "da だ だ行\n"
  "di ぢ だ行\n"
  "du づ だ行\n"
  "de で だ行\n"
  "do ど だ行\n"
  "zya ぢゃ だ行\n"
  "dya ぢゃ だ行\n"
  "zyu ぢゅ だ行\n"
  "dyu ぢゅ だ行\n"
  "zye ぢぇ だ行\n"
  "dye ぢぇ だ行\n"
  "zyo ぢょ だ行\n"
  "dyo ぢょ だ行\n"
  "ba ば ば行\n"
  "bi び ば行\n"
  "bu ぶ ば行\n"
  "be べ ば行\n"
  "bo ぼ ば行\n"
  "bya びゃ ば行\n"
  "byu びゅ ば行\n"
  "bye びぇ ば行\n"
  "byo びょ ば行\n"
  "pa ぱ ぱ行\n"
  "pi ぴ ぱ行\n"
  "pu ぷ ぱ行\n"
  "pe ぺ ぱ行\n"
  "po ぽ ぱ行\n"
  "pya ぴゃ ぱ行\n"
  "pyu ぴゅ ぱ行\n"
  "pye ぴぇ ぱ行\n"
  "pyo ぴょ ぱ行\n"
  "va ヴァ ヴ\n"
  "vi ヴィ ヴ\n"
  "vu ヴ ヴ\n"
  "ve ヴェ ヴ\n"
  "vo ヴォ ヴ\n"
  "tsa つぁ 外来音1\n"
  "tsi つぃ 外来音1\n"
  "tse つぇ 外来音1\n"
  "tso つぉ 外来音1\n"
  "swi すぃ 外来音1\n"
  "thi てぃ 外来音1\n"
  "twu とぅ 外来音1\n"
  "thu てゅ 外来音1\n"
  "fa ふぁ 外来音2\n"
  "fi ふぃ 外来音2\n"
  "fe ふぇ 外来音2\n"
  "fo ふぉ 外来音2\n"
  "zwi ずぃ 外来音2\n"
  "dhi でぃ 外来音2\n"
  "dwu どぅ 外来音2\n"
  "dhu でゅ 外来音2\n"
  "_ki キ 無声化\n"
  "_ku ク 無声化\n"
  "_hi ヒ 無声化\n"
  "_fu フ 無声化\n"
  "_hu フ 無声化\n"
  "_fi フィ 無声化\n"
  "_si シ 無声化\n"
  "_shi シ 無声化\n"
  "_syu シュ 無声化\n"
  "_shu シュ 無声化\n"
  "_su ス 無声化\n"
  "_swi スィ 無声化\n"
  "_thi ティ 無声化\n"
  "_twu トゥ 無声化\n"
  "_pi ピ 無声化\n"
  "_pu プ 無声化\n"
  "_ti チ 無声化\n"
  "_chi チ 無声化\n"
  "_tyu チュ 無声化\n"
  "_cyu チュ 無声化\n"
  "_chu チュ 無声化\n"
  "_tu ツ 無声化\n"
  "_tsu ツ 無声化\n"
  "_tsi ツィ 無声化\n";
int PH_COUNT = 0;   // setup() で数える

// ------------------------------------------------------------
// 状態
// ------------------------------------------------------------
int  cur = 0;                 // 今の記号の番号
bool autoMode = true;         // 起動時はオートモード
bool singStyle = true;        // true: 歌形式  false: 話形式
uint8_t singVD = DEFAULT_VD;

int errCount = 0;
int errIndex[40];             // エラーになった記号の番号 (一覧表示用)
int errCode[40];

char buf[48];

// ------------------------------------------------------------
// PROGMEM から idx 番目の記号・かな・グループ名を取り出す
// ------------------------------------------------------------
void getEntry(int idx, char *sym, char *kana, char *group) {
  sym[0] = kana[0] = group[0] = '\0';
  // idx 番目の行の先頭まで進む
  const char *p = PH_DATA;
  for (int n = 0; n < idx; n++) {
    char c;
    while ((c = pgm_read_byte(p++)) != '\n') {
      if (c == '\0') return;
    }
  }
  // 空白で区切られた3つの項目を取り出す
  char *out[3] = { sym, kana, group };
  uint8_t maxLen[3] = { 7, 15, 23 };
  for (uint8_t f = 0; f < 3; f++) {
    uint8_t k = 0;
    char c;
    while ((c = pgm_read_byte(p)) != '\0' && c != ' ' && c != '\n') {
      if (k < maxLen[f]) out[f][k++] = c;
      p++;
    }
    out[f][k] = '\0';
    if (c == ' ') p++;
    else break;
  }
}

int countEntries() {
  int n = 0;
  const char *p = PH_DATA;
  char c;
  while ((c = pgm_read_byte(p++)) != '\0') {
    if (c == '\n') n++;
  }
  return n;
}

// ------------------------------------------------------------
// 発音完了を待つ (データシート 9.2: I2C は応答をポーリングで確認。間隔 10ms 以上)
//   戻り値:  0 = 正常終了 ('>')
//           >0 = エラーコード ("E105>" なら 105)
//           -1 = タイムアウト
// ------------------------------------------------------------
int waitDone() {
  unsigned long t0 = millis();
  while (millis() - t0 < WAIT_TIMEOUT_MS) {
    delay(20);
    char r[9];
    uint8_t k = 0;
    Wire.requestFrom((uint8_t)ATP_ADDR, (uint8_t)8);
    while (Wire.available() && k < 8) r[k++] = (char)Wire.read();
    r[k] = '\0';
    if (k == 0) continue;
    if (r[0] == '*' || (uint8_t)r[0] == 0xFF) continue;    // 発声中 (Busy)
    if (r[0] == 'E') return atoi(r + 1);                 // エラー
    return 0;                                            // '>' = Ready
  }
  return -1;
}

// ------------------------------------------------------------
// 発音用の文字列を作る
//   歌形式 : 最後の母音 (または n) を SING_EXTEND 個伸ばす。無声化記号 (_xx) は伸ばさない
//   話形式 : 最後に "." が無ければ付ける
// ------------------------------------------------------------
void makeText(const char *src, char *dst) {
  strcpy(dst, src);
  size_t len = strlen(dst);
  if (len == 0) return;
  char last = dst[len - 1];
  if (singStyle) {
    if (src[0] == '_') return;
    if (strchr("aiueon", last) == NULL) return;
    for (int i = 0; i < SING_EXTEND && len < sizeof(buf) - 2; i++) {
      dst[len++] = last;
    }
    dst[len] = '\0';
  } else {
    if (strchr(".?", last) == NULL && len < sizeof(buf) - 2) {
      dst[len++] = '.';
      dst[len] = '\0';
    }
  }
}

// ------------------------------------------------------------
// 文字列を発音して、結果を返す
// ------------------------------------------------------------
int speakText(const char *src) {
  makeText(src, buf);

  if (singStyle) {
    atp1.SetAccent(0x00);
    atp1.SetSpeed(190);
    atp1.SetPitch(pgm_read_word(&m2t[singVD + 36]));
  } else {
    atp1.SetPitch(0x0);
    atp1.SetAccent(0xff);
    atp1.SetSpeed(130);
  }
  atp1.Synthe(buf);
  return waitDone();
}

void printResult(int r) {
  if (r == 0)       Serial.println("OK");
  else if (r < 0)   Serial.println("タイムアウト");
  else {
    Serial.print("エラー E");
    Serial.print(r);
    if (r == 105)      Serial.println(" (未定義の読み記号)");
    else if (r == 200) Serial.println(" (長すぎる)");
    else if (r == 255) Serial.println(" (中断された)");
    else               Serial.println();
  }
}

// ------------------------------------------------------------
// 番号 idx の記号を発音
// ------------------------------------------------------------
void speakIndex(int idx) {
  char sym[8], kana[16], group[24];
  getEntry(idx, sym, kana, group);

  Serial.print(idx);
  Serial.print("\t");
  Serial.print(group);
  Serial.print("\t");
  Serial.print(sym);
  Serial.print("\t");
  Serial.print(kana);
  Serial.print("\t[");
  makeText(sym, buf);
  Serial.print(buf);
  Serial.print("]\t");

  int r = speakText(sym);
  printResult(r);

  if (r != 0 && errCount < 40) {
    // 同じ番号を重複して記録しない
    bool dup = false;
    for (int i = 0; i < errCount; i++) if (errIndex[i] == idx) dup = true;
    if (!dup) {
      errIndex[errCount] = idx;
      errCode[errCount] = r;
      errCount++;
    }
  }
}

void printErrors() {
  Serial.println("------------------------------------------");
  if (errCount == 0) {
    Serial.println("エラーになった記号はありません");
  } else {
    Serial.print("エラーになった記号: ");
    Serial.print(errCount);
    Serial.println(" 個");
    for (int i = 0; i < errCount; i++) {
      char sym[8], kana[16], group[24];
      getEntry(errIndex[i], sym, kana, group);
      Serial.print("  ");
      Serial.print(errIndex[i]);
      Serial.print("\t");
      Serial.print(sym);
      Serial.print("\t");
      Serial.print(kana);
      Serial.print("\tE");
      Serial.println(errCode[i]);
    }
  }
  Serial.println("------------------------------------------");
}

void printList() {
  char sym[8], kana[16], group[24];
  for (int i = 0; i < PH_COUNT; i++) {
    getEntry(i, sym, kana, group);
    Serial.print(i);
    Serial.print("\t");
    Serial.print(group);
    Serial.print("\t");
    Serial.print(sym);
    Serial.print("\t");
    Serial.println(kana);
  }
}

void printStyle() {
  Serial.print("発音形式: ");
  if (singStyle) {
    Serial.print("歌形式 (VD=");
    Serial.print(singVD);
    Serial.println(")");
  } else {
    Serial.println("話形式");
  }
}

// ------------------------------------------------------------
// シリアル入力の処理
// ------------------------------------------------------------
void handleSerial() {
  String in = Serial.readStringUntil('\n');
  in.trim();

  if (in.length() == 0) {                     // Enter のみ: 次へ
    autoMode = false;
    cur++;
    if (cur >= PH_COUNT) cur = 0;
    speakIndex(cur);
    return;
  }

  char c = in.charAt(0);

  if (in == "B") {
    autoMode = false;
    cur--;
    if (cur < 0) cur = PH_COUNT - 1;
    speakIndex(cur);
  } else if (in == "R") {
    autoMode = false;
    speakIndex(cur);
  } else if (in == "A") {
    autoMode = !autoMode;
    Serial.println(autoMode ? "オートモード 開始" : "オートモード 停止");
  } else if (in == "S") {
    singStyle = !singStyle;
    printStyle();
  } else if (in == "L") {
    printList();
  } else if (c == 'V') {
    int v = in.substring(1).toInt();
    if (v < 0) v = 0;
    if (v > 63) v = 63;
    singVD = (uint8_t)v;
    printStyle();
  } else if (c >= '0' && c <= '9') {
    int n = in.toInt();
    if (n >= 0 && n < PH_COUNT) {
      autoMode = false;
      cur = n;
      speakIndex(cur);
    } else {
      Serial.print("番号は 0〜");
      Serial.println(PH_COUNT - 1);
    }
  } else {                                    // 文字列をそのまま発音
    autoMode = false;
    in.toCharArray(buf, sizeof(buf) - SING_EXTEND - 2);
    char text[48];
    strcpy(text, buf);
    Serial.print("入力\t[");
    makeText(text, buf);
    Serial.print(buf);
    Serial.print("]\t");
    printResult(speakText(text));
  }
}

// ------------------------------------------------------------
// setup()
// ------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  Serial.setTimeout(20);

  pinMode(PIN_ATP_RST, OUTPUT);
  digitalWrite(PIN_ATP_RST, HIGH);
  delay(200);                       // ATP3011 はリセット後 80ms 以上待つ (データシート 4章)

  Wire.begin();
  Wire.setClock(100000L);

  PH_COUNT = countEntries();

  Serial.println();
  Serial.println("--- VOCALUINO4CMU ATP3011 読み記号チェック (V4C-ALLVOICE) ---");
  Serial.print("記号の数: ");
  Serial.println(PH_COUNT);
  printStyle();
  Serial.println("Enter:次  B:前  R:もう一度  A:オート開始/停止  S:形式切替  V数字:高さ  L:一覧  数字:番号へ  小文字:そのまま発音");
  Serial.println("番号\tグループ\t記号\tかな\t[送った文字列]\t結果");
  Serial.println("------------------------------------------");

  cur = 0;
}

// ------------------------------------------------------------
// loop()
// ------------------------------------------------------------
void loop() {
  if (Serial.available() > 0) {
    handleSerial();
  }

  if (autoMode) {
    speakIndex(cur);
    delay(AUTO_GAP_MS);
    cur++;
    if (cur >= PH_COUNT) {
      cur = 0;
      autoMode = false;
      Serial.println("全ての記号を発音しました");
      printErrors();
    }
  }
}
