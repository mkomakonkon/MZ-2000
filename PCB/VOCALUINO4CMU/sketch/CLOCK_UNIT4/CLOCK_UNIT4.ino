/*
============================================================
  VOCALUINO4CMU - Serial Tempo Clock & Long Text Speech & CH8 Command

  ファイル名 : CLOCK_UNIT4.ino   (旧 CLOCK_UNIT_VOICE_EXINT3_ACK.ino から改名)
  作成日     : 2026-12-02
  更新日     : 2026-12-03  MZのRESET(D12)検出を、設定スイッチ USE_MZRESET で無効にできるようにした(既定=0:使わない)。
               Rev.1.0基板は D12 を未接続のため。未接続の入力ピンを読むと、ノイズでEXINTが勝手にOFFになるおそれがある。
  背景       : 割り込み基板対応の演奏ルーチン bgm_cmu800_v2.2.z80 と組み合わせる版。
               v2.2 は割り込みのたびに ACK(CH8 CV=2) を送る。
               EXINT3_ACK から、loop() 内のデバッグ出力(EV type=...)を削除しただけで、動作は同じ。

【機能】
  1. D9ピンからのハードウェア・テンポクロック出力
     - PCのシリアルモニタ（115200bps）から数値入力でBPM変更
  2. CH8 (Q7) のゲート立ち下がり時、VD[5:0] (CV) をコマンド番号として実行
     CV=0      : 何もしない
     CV=1      : BPM=0 (テンポクロック停止)
     CV=2      : 受け取りの知らせ(ACK)。MZの割り込み処理が、割り込みのたびに送る
     CV=3〜60  : BPM = CV x 4 (12〜240BPM)
     CV=61     : EXINT ON  (シリアルの E1 と同じ)
     CV=62     : EXINT OFF (シリアルの E0 と同じ)
     CV=63     : 長文を順番に発声 (atp1 単体使用)
  3. EXINT の「保持モード」 (CLOCK_UNIT_VOICE_EXINT3_ACK で追加)
     - 起動時・EXINT ON直後は、従来どおり短いLOWパルス(パルスモード)
     - MZから ACK(CV=2) が1回届くと保持モードに切り替わり、ACKが来るまで LOW を保つ。
       MZが割り込みを禁止していても、許可された瞬間に必ず受け付けられる(取りこぼさない)
     - ACKが来る前に次のテンポが来たら、その数を数えておき(最大 PENDING_MAX)、
       ACKのたびにすぐ LOW に戻して、遅れた分を取り戻させる
     - HOLD_TIMEOUT 周期のあいだ ACK が来なければ、パルスモードに戻る(古いルーチンや暴走対策)
     - EXINT OFF・BPM=0・MZのリセット(USE_MZRESET=1 の時のみ)で、保持モードは解除される
     - ACK は割り込みの中で処理する(キューに入れない。シリアル表示もしない)
     - 従来の演奏ルーチン(ACKを送らない)は、パルスモードのまま、今までどおり動く
============================================================
*/

#include <AquesTalk.h>
#include <Wire.h>
#include <avr/pgmspace.h>

// AquesTalk (atp1) インスタンス
AquesTalk atp1(AQTK_I2C_ADDR); // デフォルトI2Cアドレス(0x2E)

// ------------------------------------------------------------
// VD[5:0] = 1 用の長文メッセージテーブル (PROGMEM)
// ------------------------------------------------------------
const char long_text_0[] PROGMEM = "yosen/suta'-todesu.";

const char * const long_text_table[] PROGMEM = {
  long_text_0,
};

int longTextIndex = 0; // 長文メッセージのカウンタ

// ---------- Pins ----------
#define CLK_PIN 9 // TEMPO CLOCK 出力ピン (Timer1 OC1A)

// ---------- EXINT (MZ-2000 拡張I/Oポートの /EXINT へ) ----------
// D10 (PB2) を、テンポクロック1周期ごとの短いLOWパルスにする。
// HIGHは絶対に出さない: DDRで「LOW出力」と「ハイインピーダンス(INPUT)」を切り替える(MZ側のプルアップでHIGH)
// 接続: Rev.1.0基板の実機は、D10 -> /EXINT の直結(抵抗なし)、GND共通
// 【メモ(再設計時)】 D10と/EXINTの間に、330ohm程度の直列抵抗を入れると、MZ側との出力の衝突や、配線ミス時の保護になる
#define EXINT_BIT          PB2   // D10
#define EXINT_PULSE_TICKS  3     // LOWの長さ(1tick=4us、割り込み処理の遅れを含めて約15us)
volatile bool exintPhase = false;
volatile bool exintEnabled = false;   // 起動時はOFF。シリアルから E1 でON、E0でOFF
volatile bool resetSeen = false;      // MZのリセットを検出した(メッセージ表示用)
// ---- 保持モード (ACK) ----
#define ACK_CV        2      // 受け取りの知らせ
#define PENDING_MAX   8      // 数えておくテンポの最大
#define HOLD_TIMEOUT  6      // この周期数 ACK が来なければ、パルスモードに戻る
volatile bool holdMode = false;       // true: ACKが来るまで LOW を保つ
volatile uint8_t pending = 0;         // まだ受け付けられていないテンポの数
volatile uint8_t lowPeriods = 0;      // LOWのまま過ぎた周期数
volatile bool ackSeen = false;        // 保持モードに入った(メッセージ表示用)
volatile bool holdTimeout = false;    // タイムアウトでパルスモードに戻った(メッセージ表示用)
volatile bool skipQ7Rise = false;     // ACKの後のQ7立ち上がりをキューに入れない
#define MZRESET_BIT        PB4        // D12 <- MZのRESET(正論理: リセット中=HIGH)。/EXRESETは使わない
// MZのRESETを検出して、EXINTを自動でOFFにする機能。
//   0 = 使わない(既定)  Rev.1.0基板は D12 が未接続。この場合に 1 にすると、浮いたピンを読んで、誤動作する
//   1 = 使う            J1のRST(b17, 正論理)を D12 に配線した時だけ 1 にする
#define USE_MZRESET        0
#define MZ_IN_RESET()      (USE_MZRESET && (PINB & _BV(MZRESET_BIT)))

const int PIN_S0   = A0;   // CHA
const int PIN_S1   = A1;   // CHB
const int PIN_S2   = A2;   // CHC
const int PIN_G    = A3;   // CHD = /G
const int PIN_D    = 8;    // GATE = D
const int PIN_ATP_RST = 13; // *ATP_RST

const uint8_t V_CH = 8;
const uint8_t V_Q  = V_CH - 1;       // CH8 (Q7): コマンド(発声含む)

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
float bpm = 120.0;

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
  if (next == eventTail) return;
  eventQueue[eventHead].type = type;
  eventQueue[eventHead].q = q;
  eventQueue[eventHead].vd = vd;
  eventHead = next;
}

static inline void exintLow()  { DDRB |= _BV(EXINT_BIT); }    // LOW出力 = 割り込み要求
static inline void exintRelease() { DDRB &= ~_BV(EXINT_BIT); } // Hi-Z

static inline void holdReset() {      // 保持モードを解除して、EXINTを離す
  holdMode = false;
  pending = 0;
  lowPeriods = 0;
  exintRelease();
}

// MZからACK(CV=2)が届いた: EXINTを離し、遅れた分があればすぐ次を出す
static inline void exintAck() {
  if (!holdMode) ackSeen = true;
  holdMode = true;
  lowPeriods = 0;
  exintRelease();
  if (pending > 0) pending--;
  if (pending > 0 && exintEnabled) exintLow();
}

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
      if (!(falling & (uint8_t)(1u << q))) continue;
      if (q == V_Q && vd == ACK_CV) {          // ACKは、ここで処理する(キューに入れない)
        exintAck();
        skipQ7Rise = true;
        continue;
      }
      pushEventFromISR(EVENT_Q_FALL, q, vd);
    }
  }

  if (rising) {
    for (uint8_t q = 0; q < 8; q++) {
      if (!(rising & (uint8_t)(1u << q))) continue;
      if (q == V_Q && skipQ7Rise) {            // ACKの後のゲート戻し
        skipQ7Rise = false;
        continue;
      }
      pushEventFromISR(EVENT_Q_RISE, q, 0);
    }
  }
}

ISR(PCINT1_vect) { ls259ISR_fast(); }

// ---- EXINT パルス (Timer1 比較割り込み) ----
ISR(TIMER1_COMPA_vect) {            // OC1Aのトグルと同時(半周期ごと)
  if (MZ_IN_RESET()) {                       // MZがリセット中: EXINTを止めて、OFFに戻す
    if (exintEnabled) resetSeen = true;
    exintEnabled = false;
    holdReset();
    return;
  }
  exintPhase = !exintPhase;
  if (!exintPhase || !exintEnabled) return;
  if (holdMode) {                            // 保持モード: ACKが来るまでLOWを保つ
    if (pending < PENDING_MAX) pending++;
    if (DDRB & _BV(EXINT_BIT)) {             // まだACKが来ていない
      if (++lowPeriods >= HOLD_TIMEOUT) {    // 長く来ない: パルスモードに戻る
        holdReset();
        holdTimeout = true;
      }
    } else {
      lowPeriods = 0;
      exintLow();
    }
  } else {
    exintLow();                              // パルスモード: COMPBで離す
  }
}
ISR(TIMER1_COMPB_vect) {            // パルスを終える(パルスモードのときだけ)
  if (!holdMode) exintRelease();             // Hi-Z に戻す
}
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
    noInterrupts();
    holdReset();               // EXINTを離す(保持モードも解除)
    interrupts();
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
// EXINT ON/OFF (シリアル E1/E0 と CH7 コマンドで共通)
// ------------------------------------------------------------
void setExint(bool on) {
  if (on) {
    if (MZ_IN_RESET()) {
      Serial.println("MZがリセット中のため、EXINTをONにできません");
      return;
    }
    exintEnabled = true;
    Serial.println("EXINT ON");
  } else {
    noInterrupts();
    exintEnabled = false;
    holdReset();               // 保持モードも解除
    interrupts();
    Serial.println("EXINT OFF");
  }
}

// ------------------------------------------------------------
// 長文発声処理 (CV=63)
// ------------------------------------------------------------
void startVoice() {
  {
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
    if (longTextIndex >= (int)(sizeof(long_text_table) / sizeof(long_text_table[0]))) {
      longTextIndex = 0;
    }
  }
}

// ------------------------------------------------------------
// CH8 (Q7) コマンド処理
//   CV=0     : 何もしない
//   CV=1     : BPM=0 (停止)
//   CV=2     : ACK (割り込みの中で処理済み。ここには来ない)
//   CV=3〜60 : BPM = CV x 4
//   CV=61    : EXINT ON
//   CV=62    : EXINT OFF
//   CV=63    : 長文発声
// ------------------------------------------------------------
void handleCommand(uint8_t q, uint8_t cv) {
  if (q != V_Q) return;

  if (cv == 0) {
    return;
  } else if (cv == 1) {
    applyBPM(0.0);
  } else if (cv == ACK_CV) {
    return;
  } else if (cv <= 60) {
    applyBPM((float)cv * 4.0);
  } else if (cv == 61) {
    setExint(true);
  } else if (cv == 62) {
    setExint(false);
  } else if (cv == 63) {
    startVoice();
  }
}

// ------------------------------------------------------------
// setup()
// ------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(100);

  // ピン設定
  pinMode(CLK_PIN, OUTPUT);
  pinMode(12, INPUT);                // MZのRESET(正論理)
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

  // 初期BPM (120) 適用
  applyBPM(bpm);

  // EXINT: テンポクロック(OC1A)の比較一致ごとに割り込み。2回に1回(=1周期に1回)LOWパルスを出す
  PORTB &= ~_BV(EXINT_BIT);          // 出力ラッチはLOW固定(DDRで出力/Hi-Zを切り替える)
  OCR1B = EXINT_PULSE_TICKS;         // カウンタがこの値になった時にパルスを終える
  TIMSK1 |= _BV(OCIE1A) | _BV(OCIE1B);

  // ピン割り込み初期化
  uint8_t pc = PINC;
  uint8_t pb = PINB;
  uint8_t s0 = (pc >> 0) & 1;
  uint8_t s1 = (pc >> 1) & 1;
  uint8_t s2 = (pc >> 2) & 1;
  uint8_t g  = (pc >> 3) & 1;
  uint8_t d  = (pb >> 0) & 1;

  qLatch = calculateQ(s0, s1, s2, g, d);

  PCICR |= _BV(PCIE1);
  PCMSK1 |= _BV(PCINT8) | _BV(PCINT9) | _BV(PCINT10) | _BV(PCINT11);

  PCICR |= _BV(PCIE0);
  PCMSK0 |= _BV(PCINT0);

  (void)PINC;
  (void)PINB;

  Serial.println("--- VOCALUINO4CMU Ready (CLOCK_UNIT4) ---");
}

// ------------------------------------------------------------
// loop()
// ------------------------------------------------------------
void loop() {
  // 1. USBシリアルからのBPM変更入力の受け取り
  if (Serial.available() > 0) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    if (input.length() > 0) {
      String u = input; u.toUpperCase();
      if (u == "E1" || u == "ON" || u == "EXINT ON") {            // EXINTを出し始める
        setExint(true);
      } else if (u == "E0" || u == "OFF" || u == "EXINT OFF") {   // EXINTを止める
        setExint(false);
      } else {
        float newBpm = input.toFloat();
        applyBPM(newBpm);
      }
    }
  }

  if (ackSeen) {
    ackSeen = false;
    Serial.println("ACKを受信: EXINT 保持モード");
  }
  if (holdTimeout) {
    holdTimeout = false;
    Serial.println("ACKが来ないため、EXINT パルスモードに戻りました");
  }

  if (resetSeen) {
    resetSeen = false;
    Serial.println("MZのリセットを検出: EXINT OFF (MZが起動したら E1 でONにする)");
  }

  // 2. LS259イベントキューの処理
  //    CH8(Q7): VDをコマンドとして実行 (CV=63で発声)
  QEvent ev;
  while (popEvent(ev)) {
    if (ev.type == EVENT_Q_FALL) {
      handleCommand(ev.q, ev.vd);
    }
  }
}
