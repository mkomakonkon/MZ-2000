/*
============================================================
  VOCALUINO4CMU - Serial Tempo Clock & CH8 Command (歌唱なし)

  ファイル名 : V4C-NOVOICE.ino  (V4C = VOCALUINO4CMU + 曲名)
  作成日     : 2026-12-08
  ベース     : V4C-SEISYUN.ino から、歌唱ルーチンと歌詞データを外したもの
  用途       : 歌(音声データ)の無い曲を演奏するとき
               CH1〜CH7 はすべて楽器パートに使ってよい(何も発声しない)

【機能】
  1. D9ピンからのハードウェア・テンポクロック出力
     - 起動時は DEFAULT_BPM
     - PCのシリアルモニタ（115200bps）から数値入力でBPM変更
  2. CH8 (Q7) のゲート立ち下がり時、VD[5:0] (CV) をコマンド番号として実行
     CV=0      : 何もしない
     CV=1      : BPM=0 (テンポクロック停止)
     CV=2      : 何もしない (V4C-SEISYUN では歌詞リセット。互換のため受け流す)
     CV=3〜60  : BPM = CV x 4 (12〜240BPM)
     CV=61     : テンポ直接指定。続けて2つの値を送る
                   CV=61 → CV=上の桁(0〜63) → CV=1の位(0〜9)
                   BPM = 上の桁 x 10 + 1の位  (0〜639BPM、1BPM刻み)
                   例: 135BPM → 61, 13, 5    120BPM → 61, 12, 0
                 ・CV=61 の後の2つは「数値」として受け取る(2や63でもコマンドにならない)
                 ・1の位が10以上なら、その指定は取り消す
                 ・値が BPM_ARG_TIMEOUT_MS 以上来なければ、その指定は取り消す
     CV=62     : 何もしない (予約)
     CV=63     : 長文(セリフ)を順番に発声 (ATP3011 atp1 を使用)
============================================================
*/

#include <AquesTalk.h>
#include <Wire.h>
#include <avr/pgmspace.h>

// ============================================================
//  曲ごとの設定 (別の曲を作るときは、ここを書き換える)
// ============================================================
// 起動時のテンポ。楽曲データでテンポ指定を省略できる
#define DEFAULT_BPM 120.0   // 曲に合わせて書き換える
// セリフ (CV=63) は、下の「長文メッセージ(セリフ)テーブル」に書く
// ============================================================

// AquesTalk (atp1) インスタンス
AquesTalk atp1(AQTK_I2C_ADDR); // デフォルトI2Cアドレス(0x2E)

// ------------------------------------------------------------
// CV=63 用の長文メッセージ(セリフ)テーブル (PROGMEM)
//   CV=63 が来るたびに、上から順番に1つずつ話す。最後まで行ったら先頭に戻る
//   曲に合わせて long_text_1, long_text_2 ... を追加して、テーブルに並べる
// ------------------------------------------------------------
const char long_text_0[] PROGMEM = "yosen/suta'-todesu.";

const char * const long_text_table[] PROGMEM = {
  long_text_0,
};

const int LONG_TEXT_COUNT = (int)(sizeof(long_text_table) / sizeof(long_text_table[0]));
int longTextIndex = 0; // 長文メッセージのカウンタ

// ---------- Pins ----------
#define CLK_PIN 9      // TEMPO CLOCK 出力ピン (Timer1 OC1A)

const int PIN_S0   = A0;   // CHA
const int PIN_S1   = A1;   // CHB
const int PIN_S2   = A2;   // CHC
const int PIN_G    = A3;   // CHD = /G
const int PIN_D    = 8;    // GATE = D
const int PIN_ATP_RST = 13; // *ATP_RST

// コマンド用CH
const uint8_t CMD_CH = 8;
const uint8_t CMD_Q  = CMD_CH - 1;   // CH8 (Q7)

// CH8 コマンド番号
#define CMD_NOP         0
#define CMD_STOP        1
#define CMD_LYRIC_RESET 2       // NOVOICE では何もしない
#define CMD_BPM_MIN     3
#define CMD_BPM_MAX     60
#define CMD_BPM_DIRECT  61
#define CMD_SPEAK       63

// ---------- テンポ直接指定 (CV=61) の受け取り状態 ----------
#define BPM_ARG_TIMEOUT_MS 500  // 続きの値がこの時間来なければ取り消す
uint8_t bpmArgStep = 0;         // 0:通常 1:上の桁待ち 2:1の位待ち
uint8_t bpmArgHi = 0;           // 受け取った上の桁
unsigned long bpmArgTime = 0;   // 最後に CV=61 か値を受け取った時刻

// ---------- VD input ----------
const int PIN_VD0 = 2;
const int PIN_VD1 = 3;
const int PIN_VD2 = 4;
const int PIN_VD3 = 5;
const int PIN_VD4 = 6;
const int PIN_VD5 = 7;

// ---------- Event queue ----------
enum EventType : uint8_t {
  EVENT_Q_FALL = 0,
  EVENT_Q_RISE = 1
};

struct QEvent {
  uint8_t type;
  uint8_t q;
  uint8_t vd;
};

const uint8_t EVENT_QUEUE_SIZE = 32;
volatile QEvent eventQueue[EVENT_QUEUE_SIZE];
volatile uint8_t eventHead = 0;
volatile uint8_t eventTail = 0;

// ---------- LS259 state ----------
volatile uint8_t qLatch = 0;

// ---------- Clock Variables ----------
float bpm = DEFAULT_BPM;

// ------------------------------------------------------------
// LS259 / VD 処理関数
// ------------------------------------------------------------
static inline uint8_t readVD() {
  return (uint8_t)((PIND >> 2) & 0x3F);
}

static inline uint8_t calculateQ(uint8_t s0, uint8_t s1, uint8_t s2, uint8_t g, uint8_t d) {
  uint8_t q = qLatch;
  if (!g) {
    uint8_t address = s0 | (s1 << 1) | (s2 << 2);
    if (d) q |= (uint8_t)(1u << address);
    else   q &= (uint8_t)~(1u << address);
  }
  return q;
}

static inline void pushEventFromISR(uint8_t type, uint8_t q, uint8_t vd) {
  uint8_t next = (uint8_t)((eventHead + 1) % EVENT_QUEUE_SIZE);
  if (next == eventTail) return;    // キュー満杯: 捨てる
  eventQueue[eventHead].type = type;
  eventQueue[eventHead].q = q;
  eventQueue[eventHead].vd = vd;
  eventHead = next;
}

// I2C はここでは絶対に実行しない (キューに入れるだけ)
static inline void ls259ISR_fast() {
  uint8_t pc = PINC;
  uint8_t pb = PINB;
  uint8_t s0 = (pc >> 0) & 1;
  uint8_t s1 = (pc >> 1) & 1;
  uint8_t s2 = (pc >> 2) & 1;
  uint8_t g  = (pc >> 3) & 1;
  uint8_t d  = (pb >> 0) & 1;

  uint8_t oldQ = qLatch;
  uint8_t newQ = calculateQ(s0, s1, s2, g, d);
  if (newQ == oldQ) return;

  qLatch = newQ;
  uint8_t falling = oldQ & (uint8_t)~newQ;
  uint8_t rising  = (uint8_t)~oldQ & newQ;

  if (falling) {
    uint8_t vd = readVD();
    for (uint8_t q = 0; q < 8; q++) {
      if (falling & (uint8_t)(1u << q)) pushEventFromISR(EVENT_Q_FALL, q, vd);
    }
  }

  if (rising) {
    for (uint8_t q = 0; q < 8; q++) {
      if (rising & (uint8_t)(1u << q)) pushEventFromISR(EVENT_Q_RISE, q, 0);
    }
  }
}

ISR(PCINT1_vect) { ls259ISR_fast(); }
ISR(PCINT0_vect) { ls259ISR_fast(); }

bool popEvent(QEvent &ev) {
  noInterrupts();
  if (eventTail == eventHead) {
    interrupts();
    return false;
  }
  ev.type = eventQueue[eventTail].type;
  ev.q    = eventQueue[eventTail].q;
  ev.vd   = eventQueue[eventTail].vd;
  eventTail = (uint8_t)((eventTail + 1) % EVENT_QUEUE_SIZE);
  interrupts();
  return true;
}

// ------------------------------------------------------------
// BPM設定 & Timer1 更新処理
// ------------------------------------------------------------
void applyBPM(float newBpm){
  if(newBpm < 0.0) newBpm = 0.0;
  if(newBpm > 999.0) newBpm = 999.0;

  bpm = newBpm;

  if(bpm == 0.0){
    TCCR1B &= ~((1 << CS12) | (1 << CS11) | (1 << CS10));
    digitalWrite(CLK_PIN, LOW);
    Serial.println("BPM = 0 -> Clock STOP");
    return;
  }

  float freq = bpm / 2.5;

  const float F_CPU_F = 16000000.0;
  const float N = 64.0;

  float ocr_f = (F_CPU_F / (2.0 * N * freq)) - 1.0;
  if(ocr_f < 0) ocr_f = 0;
  if(ocr_f > 65535) ocr_f = 65535;

  uint16_t ocr = (uint16_t)(ocr_f + 0.5);

  // OCR1Aを書き換える。TCNT1が新しいOCR1A以上だと、カウンタが65535まで
  // 数えて一周してしまい最大約262ms欠落するので、その場合は0に戻す。
  noInterrupts();
  OCR1A = ocr;
  if (TCNT1 >= ocr) TCNT1 = 0;
  interrupts();

  TCCR1B &= ~((1 << CS12) | (1 << CS11) | (1 << CS10));
  TCCR1B |= (1 << CS11) | (1 << CS10);

  Serial.print("BPM updated: ");
  Serial.print(bpm, 1);
  Serial.print("  Tempo Clock Freq: ");
  Serial.print(freq, 2);
  Serial.println(" Hz");
}

// ------------------------------------------------------------
// 長文発声処理 (CV=63)
// ------------------------------------------------------------
void speakLongText() {
  atp1.Break(); // 発音中ならBreak

  // PROGMEMから長文文字列のポインタを取得
  const char *ptr = (const char *)pgm_read_word(&long_text_table[longTextIndex]);

  atp1.SetPitch(0x0);
  atp1.SetAccent(0xff);
  atp1.SetSpeed(130);
  Serial.println("speak begin");
  atp1.SyntheP(ptr); // PROGMEM上の文字列を直接送信
  Serial.println("speak end");
  atp1.SetAccent(0x00);
  atp1.SetSpeed(190); // 速度を190に復帰

  // インデックスを進める
  longTextIndex++;
  if (longTextIndex >= LONG_TEXT_COUNT) longTextIndex = 0;
}

// ------------------------------------------------------------
// CH8 (Q7) コマンド処理
//   CV=0      : 何もしない
//   CV=1      : BPM=0 (停止)
//   CV=2      : 何もしない (SEISYUN の歌詞リセットと互換)
//   CV=3〜60  : BPM = CV x 4
//   CV=61     : テンポ直接指定 (続く2つの値: 上の桁, 1の位)
//   CV=62     : 何もしない (予約)
//   CV=63     : 長文(セリフ)発声
// ------------------------------------------------------------
void handleCommand(uint8_t cv) {
  // CV=61 の続き: コマンドではなく数値として受け取る
  if (bpmArgStep == 1) {
    bpmArgHi = cv;
    bpmArgStep = 2;
    bpmArgTime = millis();
    return;
  }
  if (bpmArgStep == 2) {
    bpmArgStep = 0;
    if (cv > 9) {
      Serial.print("BPM direct: 1の位が不正 (");
      Serial.print(cv);
      Serial.println(") -> 取り消し");
      return;
    }
    applyBPM((float)((uint16_t)bpmArgHi * 10 + cv));
    return;
  }

  if (cv == CMD_NOP) {
    return;
  } else if (cv == CMD_STOP) {
    applyBPM(0.0);
  } else if (cv == CMD_LYRIC_RESET) {
    return;                      // 歌詞が無いので何もしない
  } else if (cv >= CMD_BPM_MIN && cv <= CMD_BPM_MAX) {
    applyBPM((float)cv * 4.0);
  } else if (cv == CMD_BPM_DIRECT) {
    bpmArgStep = 1;              // 次の2つの値を待つ
    bpmArgTime = millis();
  } else if (cv == CMD_SPEAK) {
    speakLongText();
  }
  // 62 : 予約
}

// ------------------------------------------------------------
// setup()
// ------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  Serial.setTimeout(20);   // 改行なしの入力で loop が長く止まらないようにする
  delay(100);

  // ピン設定
  pinMode(CLK_PIN, OUTPUT);
  digitalWrite(CLK_PIN, LOW);

  pinMode(PIN_ATP_RST, OUTPUT);
  digitalWrite(PIN_ATP_RST, HIGH);

  pinMode(PIN_S0, INPUT);
  pinMode(PIN_S1, INPUT);
  pinMode(PIN_S2, INPUT);
  pinMode(PIN_G,  INPUT_PULLUP);
  pinMode(PIN_D,  INPUT_PULLUP);

  pinMode(PIN_VD0, INPUT);
  pinMode(PIN_VD1, INPUT);
  pinMode(PIN_VD2, INPUT);
  pinMode(PIN_VD3, INPUT);
  pinMode(PIN_VD4, INPUT);
  pinMode(PIN_VD5, INPUT);

  // I2C設定
  Wire.begin();
  Wire.setClock(100000L);

  atp1.SetAccent(0x00);
  atp1.SetSpeed(190);

  // Timer1 設定 (16MHz / プリスケーラ64 / CTC / OC1Aトグル)
  TCCR1A = 0;
  TCCR1B = 0;
  TCCR1B |= (1 << WGM12);
  TCCR1A |= (1 << COM1A0);

  // 初期BPM (DEFAULT_BPM) 適用
  applyBPM(bpm);

  // ピン割り込み初期化 (現在の入力状態から LS259 の初期状態を作る)
  uint8_t pc = PINC;
  uint8_t pb = PINB;
  uint8_t s0 = (pc >> 0) & 1;
  uint8_t s1 = (pc >> 1) & 1;
  uint8_t s2 = (pc >> 2) & 1;
  uint8_t g  = (pc >> 3) & 1;
  uint8_t d  = (pb >> 0) & 1;

  qLatch = calculateQ(s0, s1, s2, g, d);

  PCICR |= _BV(PCIE1);   // PCINT8〜11 = A0〜A3
  PCMSK1 |= _BV(PCINT8) | _BV(PCINT9) | _BV(PCINT10) | _BV(PCINT11);

  PCICR |= _BV(PCIE0);   // PCINT0 = D8
  PCMSK0 |= _BV(PCINT0);

  (void)PINC;
  (void)PINB;

  Serial.println("--- VOCALUINO4CMU Ready (V4C-NOVOICE) ---");
}

// ------------------------------------------------------------
// loop()
// ------------------------------------------------------------
void loop() {
  // 1. USBシリアルからの入力 (数値 : BPM変更)
  if (Serial.available() > 0) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    if (input.length() > 0) {
      applyBPM(input.toFloat());
    }
  }

  // 2. LS259イベントキューの処理 (届いた順に処理する)
  QEvent ev;
  while (popEvent(ev)) {
    if (ev.q == CMD_Q) {
      if (ev.type == EVENT_Q_FALL) handleCommand(ev.vd);
    }
    // CH1〜CH7 は楽器パートなので何もしない
  }

  // 3. テンポ直接指定の取り消し (キューが空の時だけ判定する)
  //    キューに値が残っているうちは、処理が遅れているだけなので取り消さない
  if (bpmArgStep != 0 && (millis() - bpmArgTime) >= BPM_ARG_TIMEOUT_MS) {
    bpmArgStep = 0;
    Serial.println("BPM direct: 値が来ないため取り消し");
  }
}
