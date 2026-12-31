/*
============================================================
  TIME LIMIT X のセリフ (VOCALUINO4CMU 用)

  ファイル名 : V4C-TLX.ino
  作成日     : 2026-12-31
  ピン配置   : V4C-SEISYUN.ino と同じ

  MZ-2000 から CMU-800 の CH8 (Q7) に「セリフの番号」が来たら、その文を話す。
    ゲート立ち下がりの時の VD[5:0] = 番号
      1-31  : ナビ KURUMI (女性の声)
      32-61 : 監督        (男性の声)
      62    : 黙る
      0,63  : 何もしない
    ※ 歌やテンポのコマンドは入っていない (曲と歌はポケミクが受け持つ)

  ATP3011 を 2 個使う (I2C アドレスは下の設定)
    1 個しか無い時は、残っている方が両方のセリフを話す

  シリアルモニタ (115200bps) での確認
    番号  : そのセリフを話す          例: 2
    A     : 全部のセリフを順番に話す
    S     : 止める
    K数字 : KURUMI の速さを試す    例: K85   (電源を切ると SPEED_KURUMI に戻る)
    D数字 : 監督の速さを試す        例: D150  (電源を切ると SPEED_KANTOKU に戻る)
============================================================
*/
#include <AquesTalk.h>
#include <Wire.h>
#include <avr/pgmspace.h>

// ============================================================
//  設定 (差してあるチップに合わせて書き換える)
// ============================================================
#define ADDR_KURUMI  0x2E   // 女性の声 (ATP3011F4 など) の I2C アドレス
#define ADDR_KANTOKU 0x2F   // 男性の声 (ATP3011M6 など) の I2C アドレス
#define SPEED_KURUMI  130   // KURUMI の話す速さ (100 = 標準。小さいほどゆっくり)
#define SPEED_KANTOKU 145   // 監督の話す速さ (100 = 標準。大きいほど速い)
// ============================================================

AquesTalk atpK(ADDR_KURUMI);
AquesTalk atpD(ADDR_KANTOKU);
bool haveK = false, haveD = false;      // チップが付いているか (起動時に調べる)

// ------------------------------------------------------------
// セリフ (AquesTalk の音声記号列、ローマ字)
//   ' = アクセント   / = 区切り   , = 短い間   . = 文の終わり   ? = 質問
//   - = のばす       xtu = 小さい「っ」
// ------------------------------------------------------------
struct Line { uint8_t no; const char *text; };

// ---- KURUMI ----
const char k01[] PROGMEM = "suta'-to.";                         // スタート
const char k02[] PROGMEM = "migika'-bu,bure'-ki.";              // 右カーブ、ブレーキ
const char k03[] PROGMEM = "hidarika'-bu,bure'-ki.";            // 左カーブ、ブレーキ
const char k04[] PROGMEM = "na'isu.";                           // ナイス
const char k05[] PROGMEM = "yaxtutane.";                         // やったね
const char k06[] PROGMEM = "sonocho-si.";                      // その調子
const char k07[] PROGMEM = "kiotuke'te.";                       // 気をつけて
const char k08[] PROGMEM = "daijo'-bu?";                       // 大丈夫?
const char k09[] PROGMEM = "nokori,sen'me-toru.";               // 残り、1000メートル
const char k10[] PROGMEM = "go'-ru. yaxtuta-.";                  // ゴール。やったー
const char k11[] PROGMEM = "mo-itido,ganbarima'syo-.";          // もう一度、がんばりましょう
const char k12[] PROGMEM = "omedeto-gozaima'su.";               // おめでとうございます
const char k13[] PROGMEM = "taimurimi'xtuto,e'xtukusu.";          // タイムリミット、エックス
const char k14[] PROGMEM = "migika'-bu.";                       // 右カーブ (ゆるいカーブ)
const char k15[] PROGMEM = "hidarika'-bu.";                     // 左カーブ (ゆるいカーブ)
const char k16[] PROGMEM = "a',sumimase'n.";                    // あっ、すみません
const char k17[] PROGMEM = "ehehe,tu'i.";                        // えへへ、つい
const char k18[] PROGMEM = "ha-i.";                             // はーい
// ---- 監督 ----
const char d33[] PROGMEM = "daiiti,ra'undo. ju'nbiwa/i'ika?";   // 第1ラウンド。準備はいいか
const char d34[] PROGMEM = "daini,ra'undo. bure-kio,tuka'e.";   // 第2ラウンド。ブレーキを使え
const char d35[] PROGMEM = "daisan,ra'undo. yudansuru'na.";    // 第3ラウンド。油断するな
const char d36[] PROGMEM = "saisyu-,ra'undo. kimeteko'i.";      // 最終ラウンド。決めてこい
const char d37[] PROGMEM = "do'komiteru.";                    // どこ見てる
const char d38[] PROGMEM = "na'niyaxtuterunda.";                // 何やってるんだ
const char d39[] PROGMEM = "ko'-suni,modo're.";                 // コースに戻れ
const char d40[] PROGMEM = "nokori,ju'-byo-. iso'ge.";         // 残り10秒。急げ
const char d41[] PROGMEM = "yo'si. yo'kuyaxtuta.";                // よし。よくやった
const char d42[] PROGMEM = "zikangi'reda.";                     // 時間切れだ
const char d43[] PROGMEM = "zenkuri'a. omaewa,saiko-da'.";      // 全クリア。お前は最高だ
const char d44[] PROGMEM = "kurumi. utaxtuteru/baaika'.";      // くるみ! 歌ってる場合か!
const char d45[] PROGMEM = "ko'ra. sigoto/siro'.";             // こら! 仕事しろ!
const char d46[] PROGMEM = "i'-koeda. i'ya,sigoto/siro'.";      // いい声だ…いや、仕事しろ!

const Line lines[] PROGMEM = {
  { 1, k01}, { 2, k02}, { 3, k03}, { 4, k04}, { 5, k05}, { 6, k06}, { 7, k07},
  { 8, k08}, { 9, k09}, {10, k10}, {11, k11}, {12, k12}, {13, k13}, {14, k14}, {15, k15},
  {16, k16}, {17, k17}, {18, k18},
  {33, d33}, {34, d34}, {35, d35}, {36, d36}, {37, d37}, {38, d38}, {39, d39},
  {40, d40}, {41, d41}, {42, d42}, {43, d43}, {44, d44}, {45, d45}, {46, d46},
};
const uint8_t LINE_N = sizeof(lines) / sizeof(lines[0]);

#define NO_STOP 62

// ---------- ピン (V4C-SEISYUN.ino と同じ) ----------
const int CLK_PIN     = 9;    // テンポクロック出力 (このスケッチでは使わない。LOW のまま)
const int PIN_S0      = A0;   // CHA
const int PIN_S1      = A1;   // CHB
const int PIN_S2      = A2;   // CHC
const int PIN_G       = A3;   // CHD = /G
const int PIN_D       = 8;    // GATE = D
const int PIN_ATP_RST = 13;   // *ATP_RST
const uint8_t CMD_Q   = 7;    // CH8

// ---------- 割り込みで受け取った番号 ----------
//   間に合わない時は新しい方だけ話せばよいので、最後の 1 つだけ覚える
volatile uint8_t qLatch = 0xFF;
volatile uint8_t gotNo  = 0;
volatile bool    gotNew = false;

ISR(PCINT1_vect) { ls259(); }
ISR(PCINT0_vect) { ls259(); }

// 74LS259 と同じ動き: /G が L の間、選んだ Q に D が入る。Q7 が 1->0 になった時に VD を読む
void ls259() {
  uint8_t pc = PINC, pb = PINB;
  if (pc & 0x08) return;                          // /G = H
  uint8_t bit = (uint8_t)(1 << (pc & 7));
  if (pb & 0x01) { qLatch |= bit; return; }
  if ((bit & (1 << CMD_Q)) && (qLatch & bit)) {
    uint8_t vd = (PIND >> 2) & 0x3F;
    if (vd != 0 && vd != 63) { gotNo = vd; gotNew = true; }
  }
  qLatch &= (uint8_t)~bit;
}

bool probe(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

void stopAll() {
  if (haveK) atpK.Break();
  if (haveD) atpD.Break();
}

void speak(uint8_t no) {
  if (no == NO_STOP) { stopAll(); return; }
  for (uint8_t i = 0; i < LINE_N; i++) {
    if (pgm_read_byte(&lines[i].no) != no) continue;
    const char *t = (const char *)pgm_read_ptr(&lines[i].text);
    bool useK = (no < 32) ? haveK : !haveD;       // 相手がいなければ、いる方が話す
    if (!haveK && !haveD) return;
    stopAll();                                    // 話している途中なら止めて、新しい方を話す
    Serial.print(no);
    Serial.print(no < 32 ? F(" KURUMI: ") : F(" KANTOKU: "));
    Serial.println((const __FlashStringHelper *)t);
    if (useK) atpK.SyntheP(t);
    else      atpD.SyntheP(t);
    return;
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(20);

  pinMode(CLK_PIN, OUTPUT);
  digitalWrite(CLK_PIN, LOW);
  pinMode(PIN_ATP_RST, OUTPUT);
  digitalWrite(PIN_ATP_RST, HIGH);

  pinMode(PIN_S0, INPUT);
  pinMode(PIN_S1, INPUT);
  pinMode(PIN_S2, INPUT);
  pinMode(PIN_G, INPUT_PULLUP);
  pinMode(PIN_D, INPUT_PULLUP);
  for (int p = 2; p <= 7; p++) pinMode(p, INPUT);  // VD0-VD5

  Wire.begin();
  Wire.setClock(100000L);
  delay(300);                                      // ATP3011 の起動を待つ
  haveK = probe(ADDR_KURUMI);
  haveD = probe(ADDR_KANTOKU);
  if (haveK) atpK.SetSpeed(SPEED_KURUMI);
  if (haveD) atpD.SetSpeed(SPEED_KANTOKU);

  PCICR  |= _BV(PCIE1) | _BV(PCIE0);
  PCMSK1 |= _BV(PCINT8) | _BV(PCINT9) | _BV(PCINT10) | _BV(PCINT11);   // A0-A3
  PCMSK0 |= _BV(PCINT0);                                               // D8

  Serial.println(F("--- V4C-TLX (TIME LIMIT X) ---"));
  Serial.print(F("KURUMI  : ")); Serial.println(haveK ? F("OK") : F("--"));
  Serial.print(F("KANTOKU : ")); Serial.println(haveD ? F("OK") : F("--"));
}

void loop() {
  if (gotNew) {
    noInterrupts();
    uint8_t no = gotNo;
    gotNew = false;
    interrupts();
    speak(no);
  }

  if (Serial.available() > 0) {
    String in = Serial.readStringUntil('\n');
    in.trim();
    in.toUpperCase();
    if (in == "A") {
      for (uint8_t i = 0; i < LINE_N && Serial.available() == 0; i++) {
        speak(pgm_read_byte(&lines[i].no));
        delay(3500);
      }
    } else if (in == "S") {
      stopAll();
    } else if (in.charAt(0) == 'K') {
      int v = in.substring(1).toInt();
      if (haveK && v >= 50 && v <= 300) {
        stopAll();
        atpK.SetSpeed(v);
        Serial.print(F("KURUMI SPEED ")); Serial.println(v);
        speak(2);
      }
    } else if (in.charAt(0) == 'D') {
      int v = in.substring(1).toInt();
      if (haveD && v >= 50 && v <= 300) {
        stopAll();
        atpD.SetSpeed(v);
        Serial.print(F("KANTOKU SPEED ")); Serial.println(v);
        speak(33);
      }
    } else if (in.length() > 0) {
      speak((uint8_t)in.toInt());
    }
  }
}
