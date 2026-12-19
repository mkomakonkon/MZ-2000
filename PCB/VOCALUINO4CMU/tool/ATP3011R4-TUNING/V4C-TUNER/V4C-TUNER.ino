/*
 * V4C-TUNER.ino
 *   VOCALUINO4CMU用 ATP3011R4-PU チューニング（EEPROM書き換え）スケッチ
 *
 *   ATP3011がI2Cでつながっている方のNano（V4C-xxx.inoを書いている方）に書き込み、
 *   シリアルモニタ（115200bps、改行コードはCR/LFどちらでも可）からコマンドを打つ。
 *   発声（SetAccent/SetPitch/Synthe/Break）はAquesTalkライブラリ、EEPROMの読み書きはWireで直接行う。
 *
 *   チューニングの流れ（2018年当時のチューニングメモの手順を再現）
 *     1) ADR 2E          … 調整するATPを選ぶ（2E or 2F）
 *     2) DUMP            … 現在のEEPROM値を表示（I2Cで#Rの値が返るかの確認も兼ねる）
 *     3) PREP            … SPEED=100, ACCENT=00, PITCH=基準値(既定00) を書く
 *     4) TL              … 基準音「n----」を連続発声。チューナーで見る（何か打つと止まる）
 *     5) OSC 84          … OSCCALを書く（0x03Fには反転値を自動で書く）
 *        OSC+ / OSC-     … 前回値から1つ上げる／下げる
 *     6) リセットボタン(RST1)を押す … OSCCALはATPのリセット後に有効
 *     7) 4)〜6)を繰り返し、合ったら次のチップへ
 *     ※ 元の工場クロックに戻すときは RESTORE（0x03E/0x03F を FF/FF に戻す）
 *
 *   I2Cアドレスの変更（新品は2E。2個目を2Fにする）
 *     1) 基板にATPを1個だけ挿す（2個とも2Eだと衝突するため）
 *     2) SETADR 2F       … 確認メッセージが出る
 *     3) YES             … 0x006に書き込む（YES以外を打つと中止）
 *     4) リセットボタン(RST1)を押す … 新アドレスはATPのリセット後に有効
 *     5) SCAN で 0x2F に出てくることを確認、ADR 2F で以後の操作対象にする
 *
 *   それ以外の入力（#R03E、#W03D40、konnitiwa. など）はそのままATPへ送る。
 *   #W006/#W007 の直接入力は事故防止のため受け付けない（SETADRを使う）。
 *
 *   2026-12-19 作成
 *   2026-12-19 I2Cアドレス変更(SETADR)を追加
 *   2026-12-20 反映方法の案内を「リセットボタン(RST1)」に変更（ATPのRESETはN_RESETのみ）
 *   2026-12-20 書き込み後の読み戻しを再試行付きにし、読めなかった時も表示する
 *   2026-12-20 基準音を nnn…(29文字) に変更。停止・EEPROM読み書きの前にBreak()で発声を止める
 *   2026-12-20 基準音は歌のスケッチと同じくAquesTalkライブラリ(SetAccent/SetPitch/Synthe)で鳴らす
 */
#include <AquesTalk.h>
#include <Wire.h>

#define SERIAL_BPS   115200
#define POLL_MS      10      // 状態ポーリング間隔
#define READY_TO_MS  10000   // '>'待ちタイムアウト（Break後は即座に'>'になる）
#define MAX_MSG      30      // ATPへ一度に送れる文字数（+CRで31バイト。Wireバッファ32以内）

uint8_t atpAdr   = 0x2E;     // 対象ATPのI2Cアドレス
uint8_t refPitch = 0x00;     // 基準音のPITCH（当時のメモは #W03D00）
int     lastOsc  = -1;       // 最後に書いた/読んだOSCCAL（-1:不明）
bool    toneLoop = false;    // 基準音の連続発声中
int     pendAdr  = -1;       // SETADRの確認待ちアドレス（-1:なし）

//                        123456789012345678901234567890
const char REF_TONE[] = "uuuuuuuuuuuuuuuuuuuuuuuuuuuuu";  // 29文字

AquesTalk atp2E(0x2E);   // 発声中断(Break)用
AquesTalk atp2F(0x2F);

char    line[48];
uint8_t lineLen = 0;

// ---------------------------------------------------------------- I2C下回り
// 状態バイトを1つ読む。'>':待機中 '*':発声/処理中 'E':エラー 0:応答なし
uint8_t atpStatus() {
  if (Wire.requestFrom(atpAdr, (uint8_t)1) != 1) return 0;
  return Wire.read();
}

// 対象ATPのAquesTalkライブラリ・オブジェクト
AquesTalk &atpLib() {
  return (atpAdr == 0x2F) ? atp2F : atp2E;
}

// 発声中なら止める
void atpBreak() {
  atpLib().Break();
  delay(POLL_MS);
}

// 基準音の準備：歌のスケッチと同じくライブラリでACCENT=0, PITCH=基準値にする
void toneSetup() {
  atpLib().SetAccent(0x00);
  atpLib().SetPitch(refPitch);
}

// 基準音を1回鳴らす（待機中の時だけ。ライブラリのSyntheで送る）
void toneOnce() {
  if (atpStatus() == '>') atpLib().Synthe(REF_TONE);
}

// 処理中('*'/0xFF)でなくなるまで待つ。戻り値は最後に読んだ状態バイト
uint8_t atpWait(uint16_t toMs = READY_TO_MS) {
  uint32_t t0 = millis();
  uint8_t s;
  do {
    delay(POLL_MS);
    s = atpStatus();
    if (s != '*' && s != 0xFF) return s;
  } while (millis() - t0 < toMs);
  return s;
}

// 応答を最大n文字読んで表示し、bufにも返す（#Rの値確認用）
void atpReadResp(char *buf, uint8_t n) {
  uint8_t got = Wire.requestFrom(atpAdr, n);
  uint8_t k = 0;
  for (uint8_t i = 0; i < got; i++) {
    char c = Wire.read();
    if (c >= 0x20 && c < 0x7F && k < n) buf[k++] = c;
  }
  buf[k] = 0;
}

// 文字列+CRを送る
bool atpSend(const char *s) {
  if (strlen(s) > MAX_MSG) {
    Serial.println(F("! 30文字を超えています"));
    return false;
  }
  uint8_t st = atpWait();
  if (st == 0) {
    Serial.println(F("! ATPの応答がありません（アドレス・電源を確認）"));
    return false;
  }
  Wire.beginTransmission(atpAdr);
  Wire.write((const uint8_t *)s, strlen(s));
  Wire.write('\r');
  return Wire.endTransmission() == 0;
}

// 送って、終わりまで待って、状態を表示
bool atpCmd(const char *s, bool echo = true) {
  if (echo) { Serial.print(F("> ")); Serial.println(s); }
  if (!atpSend(s)) { Serial.println(F("! 送信失敗")); return false; }
  uint8_t st = atpWait();
  if (st == 'E') {
    char r[9]; atpReadResp(r, 8);
    Serial.print(F("! エラー応答: ")); Serial.println(r);
    return false;
  }
  return true;
}

// EEPROM書き込み（発声中なら先に止める）
bool eepWrite(uint16_t a, uint8_t v) {
  atpBreak();
  char b[12];
  sprintf(b, "#W%03X%02X", a, v);
  return atpCmd(b);
}

// EEPROM読み出し（I2Cで値が返れば0〜255、返らなければ-1）
int eepRead(uint16_t a, bool show = true) {
  char b[8], r[9];
  uint8_t st = atpStatus();
  if (st == '*' || st == 0xFF) atpBreak();
  sprintf(b, "#R%03X", a);
  if (!atpSend(b)) return -1;
  delay(30);
  atpReadResp(r, 8);
  if (show) {
    Serial.print(F("  ")); Serial.print(b);
    Serial.print(F(" -> [")); Serial.print(r); Serial.println(F("]"));
  }
  // 先頭2文字が16進なら値とみなす
  if (isxdigit(r[0]) && isxdigit(r[1])) {
    char h[3] = { r[0], r[1], 0 };
    return (int)strtol(h, NULL, 16);
  }
  return -1;
}

// EEPROM書き込み直後の読み戻し（書き込み完了待ちのため数回試す。読めなければ-1）
int eepReadBack(uint16_t a) {
  for (uint8_t i = 0; i < 5; i++) {
    delay(50);
    int v = eepRead(a, false);
    if (v >= 0) return v;
  }
  return -1;
}

// ---------------------------------------------------------------- コマンド
void cmdHelp() {
  Serial.println(F("---- V4C-TUNER コマンド ----"));
  Serial.println(F(" SCAN       I2Cバスを走査"));
  Serial.println(F(" ADR 2E|2F  対象ATPを選ぶ"));
  Serial.println(F(" DUMP       EEPROM(002-006,03C-03F)を読む"));
  Serial.println(F(" PREP       SPEED=100, ACCENT=00, PITCH=基準値 を書く"));
  Serial.println(F(" REF xx     基準音のPITCHを変える(16進, 既定00)"));
  Serial.println(F(" T          基準音を1回発声"));
  Serial.println(F(" STOP       発声を止める"));
  Serial.println(F(" TL         基準音を連続発声（何か入力で停止）"));
  Serial.println(F(" OSC xx     OSCCAL=xx(01-FE)を書く（反転値も自動）"));
  Serial.println(F(" OSC+/OSC-  OSCCALを1つ上げる/下げる"));
  Serial.println(F(" RESTORE    OSCCALを工場値(FF/FF)に戻す"));
  Serial.println(F(" SETADR 2E|2F 対象ATPのI2Cアドレスを変更（YESで確定）"));
  Serial.println(F(" その他     そのままATPへ送る（例: #R03E, konnitiwa.）"));
  Serial.println(F(" ※OSC変更はリセットボタンを押した後に有効"));
}

void cmdScan() {
  Serial.println(F("I2C走査:"));
  for (uint8_t a = 0x08; a < 0x78; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.print(F("  0x")); Serial.print(a, HEX);
      if (a == 0x2E || a == 0x2F) Serial.print(F("  (ATP?)"));
      Serial.println();
    }
  }
}

void cmdDump() {
  Serial.print(F("ATP 0x")); Serial.print(atpAdr, HEX); Serial.println(F(" のEEPROM:"));
  const uint16_t list[] = { 0x002, 0x003, 0x004, 0x005, 0x006, 0x03C, 0x03D, 0x03E, 0x03F };
  bool anyVal = false;
  for (uint8_t i = 0; i < sizeof(list) / sizeof(list[0]); i++) {
    int v = eepRead(list[i]);
    if (v >= 0) anyVal = true;
    if (list[i] == 0x03E && v >= 0) lastOsc = v;
  }
  if (!anyVal) {
    Serial.println(F("  ※I2Cでは#Rの値が返らないようです。"));
    Serial.println(F("    OSC+/- は、このスケッチで最後に書いた値から計算します。"));
  }
}

void cmdPrep() {
  eepWrite(0x002, 0x64);      // SPEED 100
  eepWrite(0x003, 0x00);
  eepWrite(0x03C, 0x00);      // ACCENT 0（音程一定）
  eepWrite(0x03D, refPitch);  // 基準PITCH
  Serial.println(F("準備OK。T または TL で基準音を出してください。"));
}

void cmdTone() {
  toneSetup();
  toneOnce();
}

void writeOsc(int v) {
  if (v < 0x01 || v > 0xFE) {
    Serial.println(F("! OSCCALは01〜FEの範囲で指定してください"));
    return;
  }
  uint8_t inv = (uint8_t)(~v);
  Serial.print(F("OSCCAL 0x")); Serial.print(v, HEX);
  Serial.print(F(" / 反転 0x")); Serial.println(inv, HEX);
  if (eepWrite(0x03E, (uint8_t)v) && eepWrite(0x03F, inv)) {
    lastOsc = v;
    int r1 = eepReadBack(0x03E), r2 = eepReadBack(0x03F);
    if (r1 < 0 || r2 < 0)            Serial.println(F("※ 読み戻しできませんでした。DUMPで確認してください"));
    else if (r1 == v && r2 == inv)   Serial.println(F("  読み戻し一致"));
    else {
      Serial.print(F("! 読み戻し不一致 03E=")); Serial.print(r1, HEX);
      Serial.print(F(" 03F=")); Serial.println(r2, HEX);
      return;
    }
    Serial.println(F("→ リセットボタンを押すと有効になります"));
  }
}

void cmdOscStep(int d) {
  if (lastOsc < 0 || lastOsc == 0xFF) {
    Serial.println(F("! 現在値が不明（または工場値FF）です。まず OSC xx で値を指定してください"));
    return;
  }
  int v = lastOsc + d;
  // ATmega328のOSCCALは 00-7F と 80-FF の2レンジ。境目をまたぐと周波数が飛ぶ
  if ((lastOsc == 0x7F && v == 0x80) || (lastOsc == 0x80 && v == 0x7F)) {
    Serial.println(F("! 7F/80の境目はレンジが変わり周波数が飛びます。OSC xx で直接指定してください"));
    return;
  }
  writeOsc(v);
}

void cmdRestore() {
  Serial.println(F("OSCCALを工場値(FF/FF)に戻します"));
  if (eepWrite(0x03E, 0xFF) && eepWrite(0x03F, 0xFF)) {
    lastOsc = 0xFF;
    Serial.println(F("→ リセットボタンを押すと有効になります"));
  }
}

// I2Cアドレス変更（1段目：確認）
void cmdSetAdrAsk(int na) {
  // ADRで選べるのは2E/2Fだけなので、書き込みも2E/2Fに限る（戻せなくなる事故を防ぐ）
  if (na != 0x2E && na != 0x2F) {
    Serial.println(F("! SETADR 2E または SETADR 2F"));
    return;
  }
  if (na == atpAdr) {
    Serial.println(F("! 今の対象アドレスと同じです"));
    return;
  }
  // 対象ATPがいるか
  Wire.beginTransmission(atpAdr);
  if (Wire.endTransmission() != 0) {
    Serial.print(F("! 0x")); Serial.print(atpAdr, HEX);
    Serial.println(F(" にATPがいません。ADR で対象を選んでください"));
    return;
  }
  // 変更先に別のデバイスがいないか
  Wire.beginTransmission((uint8_t)na);
  if (Wire.endTransmission() == 0) {
    Serial.print(F("! 0x")); Serial.print(na, HEX);
    Serial.println(F(" には既に別のデバイスがいます。中止します"));
    return;
  }
  pendAdr = na;
  Serial.print(F("0x")); Serial.print(atpAdr, HEX);
  Serial.print(F(" のATPを 0x")); Serial.print(na, HEX);
  Serial.println(F(" に変更します。"));
  Serial.println(F("※基板に挿しているATPは1個だけですか？（同じアドレスのATPが複数あると両方書き換わります）"));
  Serial.println(F("よければ YES、やめるなら他の何かを入力してください"));
}

// I2Cアドレス変更（2段目：書き込み）
void cmdSetAdrDo() {
  uint8_t na = (uint8_t)pendAdr;
  pendAdr = -1;
  if (!eepWrite(0x006, na)) {
    Serial.println(F("! 書き込みに失敗しました"));
    return;
  }
  int r = eepReadBack(0x006);
  if (r < 0)        Serial.println(F("※ 読み戻しできませんでした。DUMPで確認してください"));
  else if (r != na) {
    Serial.print(F("! 読み戻し不一致 006=")); Serial.println(r, HEX);
    return;
  }
  else              Serial.println(F("  読み戻し一致"));
  Serial.println(F("→ リセットボタンを押すと新しいアドレスになります"));
  Serial.print(F("  リセット後、SCAN で 0x")); Serial.print(na, HEX);
  Serial.print(F(" を確認し、ADR ")); Serial.print(na, HEX);
  Serial.println(F(" で対象にしてください"));
}

// 16進文字列 → 値（失敗時-1）
int parseHex(const char *p) {
  while (*p == ' ') p++;
  if (!isxdigit(p[0])) return -1;
  return (int)strtol(p, NULL, 16);
}

void doLine(char *s) {
  // 前後の空白を除く
  while (*s == ' ') s++;
  for (int i = strlen(s) - 1; i >= 0 && s[i] == ' '; i--) s[i] = 0;
  if (*s == 0) return;

  // 内部コマンドは大文字小文字を区別しない（ATPへ送る文字列はそのまま）
  char u[48];
  uint8_t i = 0;
  for (; s[i] && i < sizeof(u) - 1; i++) u[i] = toupper(s[i]);
  u[i] = 0;

  // SETADRの確認待ち：YESなら実行、それ以外は中止
  if (pendAdr >= 0) {
    if (!strcmp(u, "YES")) cmdSetAdrDo();
    else { pendAdr = -1; Serial.println(F("アドレス変更を中止しました")); }
    return;
  }

  if (!strcmp(u, "?") || !strcmp(u, "HELP"))   cmdHelp();
  else if (!strncmp(u, "SETADR", 6))           cmdSetAdrAsk(parseHex(u + 6));
  else if (!strcmp(u, "SCAN"))                 cmdScan();
  else if (!strncmp(u, "ADR", 3)) {
    int a = parseHex(u + 3);
    if (a == 0x2E || a == 0x2F) {
      atpAdr = a; lastOsc = -1;
      Serial.print(F("対象ATP = 0x")); Serial.println(atpAdr, HEX);
    } else Serial.println(F("! ADR 2E または ADR 2F"));
  }
  else if (!strcmp(u, "DUMP"))                 cmdDump();
  else if (!strcmp(u, "PREP"))                 cmdPrep();
  else if (!strncmp(u, "REF", 3)) {
    int p = parseHex(u + 3);
    if (p >= 0 && p <= 0xFE) {
      refPitch = p;
      eepWrite(0x03D, refPitch);
      Serial.print(F("基準PITCH = 0x")); Serial.println(refPitch, HEX);
    } else Serial.println(F("! REF 00〜FE"));
  }
  else if (!strcmp(u, "TL")) {
    toneSetup();
    toneLoop = true;
    Serial.println(F("連続発声中…（何か入力すると停止）"));
  }
  else if (!strcmp(u, "T"))                    cmdTone();
  else if (!strcmp(u, "STOP"))                 { atpBreak(); Serial.println(F("停止")); }
  else if (!strcmp(u, "OSC+"))                 cmdOscStep(+1);
  else if (!strcmp(u, "OSC-"))                 cmdOscStep(-1);
  else if (!strncmp(u, "OSC", 3))              writeOsc(parseHex(u + 3));
  else if (!strcmp(u, "RESTORE"))              cmdRestore();
  else {
    // I2Cアドレス(0x006/0x007)の書き換えは受け付けない
    if (!strncmp(u, "#W006", 5) || !strncmp(u, "#W007", 5)) {
      Serial.println(F("! I2Cアドレスの変更は SETADR xx を使ってください"));
      return;
    }
    if (!strncmp(u, "#R", 2)) {
      eepRead((uint16_t)strtol(u + 2, NULL, 16));
    } else {
      if (atpCmd(s)) Serial.println(F("  OK"));
    }
  }
}

// ---------------------------------------------------------------- 本体
void setup() {
  Serial.begin(SERIAL_BPS);
  Wire.begin();
  delay(100);   // ATP起動待ち（データシート上は80ms程度）
  Serial.println();
  Serial.println(F("V4C-TUNER  ATP3011R4-PU チューニング"));
  cmdScan();
  cmdHelp();
  Serial.print(F("対象ATP = 0x")); Serial.println(atpAdr, HEX);
}

void loop() {
  // 連続発声：何か入力が来たら止める
  if (toneLoop) {
    if (Serial.available()) {
      toneLoop = false;
      atpBreak();                 // 歌い終わりを待たずに止める
      while (Serial.available()) { Serial.read(); delay(2); }
      lineLen = 0;
      Serial.println(F("停止"));
      return;
    }
    toneOnce();
    delay(POLL_MS);
    return;
  }

  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r' || c == '\n') {
      if (lineLen) {
        line[lineLen] = 0;
        doLine(line);
        lineLen = 0;
      }
    } else if (lineLen < sizeof(line) - 1) {
      line[lineLen++] = c;
    }
  }
}
