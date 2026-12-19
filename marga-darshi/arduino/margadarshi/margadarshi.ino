/*
 * Marga-Darshi — Non-Blocking Differential Drive Firmware
 * Hardware: Arduino Uno / Nano + L298N Motor Driver + 2/4 DC Motors
 * Serial Protocol (115200 baud, newline-terminated):
 *   Pi -> Arduino:
 *     F:<ms>:<pwm>   Move forward for <ms> at <pwm> (0..255)
 *     B:<ms>:<pwm>   Move backward (reverse) for <ms> at <pwm> (0..255)
 *     L:<ms>[:<pwm>] Spin left in place for <ms> (optional <pwm>, default 190)
 *     R:<ms>[:<pwm>] Spin right in place for <ms> (optional <pwm>, default 190)
 *     PAUSE          Freeze motors immediately, keep remaining time
 *     RESUME         Continue remaining time at previous PWM
 *     S              Emergency stop & clear active segment
 *   Arduino -> Pi:
 *     READY          Sent once after setup()
 *     DONE           Sent when active movement segment finishes
 */

const int PIN_ENA = 5;   // Left motor PWM (remove jumper cap on L298N)
const int PIN_ENB = 6;   // Right motor PWM (remove jumper cap on L298N)
const int PIN_IN1 = 7;   // Left direction A
const int PIN_IN2 = 8;   // Left direction B
const int PIN_IN3 = 9;   // Right direction A
const int PIN_IN4 = 10;  // Right direction B
const int PIN_LED = 13;  // Built-in status LED

enum DriveMode {
  MODE_IDLE,
  MODE_FWD,
  MODE_BACK,
  MODE_LEFT,
  MODE_RIGHT
};

DriveMode activeMode = MODE_IDLE;
bool isPaused = false;
long remainingMs = 0;
int activePwm = 180;
unsigned long lastTickMs = 0;

String cmdBuffer = "";

void applyOutputs(DriveMode mode, int pwm) {
  if (mode == MODE_IDLE || pwm <= 0) {
    analogWrite(PIN_ENA, 0);
    analogWrite(PIN_ENB, 0);
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, LOW);
    digitalWrite(PIN_IN4, LOW);
    return;
  }

  if (mode == MODE_FWD) {
    digitalWrite(PIN_IN1, HIGH);
    digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, HIGH);
    digitalWrite(PIN_IN4, LOW);
  } else if (mode == MODE_BACK) {
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, LOW);
    digitalWrite(PIN_IN4, HIGH);
  } else if (mode == MODE_LEFT) {
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, HIGH);
    digitalWrite(PIN_IN4, LOW);
  } else if (mode == MODE_RIGHT) {
    digitalWrite(PIN_IN1, HIGH);
    digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, LOW);
    digitalWrite(PIN_IN4, HIGH);
  }

  analogWrite(PIN_ENA, pwm);
  analogWrite(PIN_ENB, pwm);
}

void stopAll() {
  activeMode = MODE_IDLE;
  isPaused = false;
  remainingMs = 0;
  applyOutputs(MODE_IDLE, 0);
  digitalWrite(PIN_LED, LOW);
}

void handleCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;

  if (cmd == "S") {
    stopAll();
    return;
  }

  if (cmd == "PAUSE") {
    if (activeMode != MODE_IDLE && !isPaused) {
      isPaused = true;
      applyOutputs(MODE_IDLE, 0);
    }
    return;
  }

  if (cmd == "RESUME") {
    if (activeMode != MODE_IDLE && isPaused) {
      isPaused = false;
      lastTickMs = millis();
      applyOutputs(activeMode, activePwm);
      digitalWrite(PIN_LED, HIGH);
    }
    return;
  }

  if (cmd.startsWith("F:") || cmd.startsWith("B:")) {
    int firstColon = cmd.indexOf(':');
    int secondColon = cmd.indexOf(':', firstColon + 1);
    long msVal = 0;
    int pwmVal = 175;
    if (secondColon > 0) {
      msVal = cmd.substring(firstColon + 1, secondColon).toInt();
      pwmVal = constrain(cmd.substring(secondColon + 1).toInt(), 0, 255);
    } else {
      msVal = cmd.substring(firstColon + 1).toInt();
    }
    if (msVal <= 0) {
      stopAll();
      Serial.println("DONE");
      return;
    }
    activeMode = cmd.startsWith("F:") ? MODE_FWD : MODE_BACK;
    isPaused = false;
    remainingMs = msVal;
    activePwm = pwmVal;
    lastTickMs = millis();
    applyOutputs(activeMode, activePwm);
    digitalWrite(PIN_LED, HIGH);
    return;
  }

  if (cmd.startsWith("L:") || cmd.startsWith("R:")) {
    int firstColon = cmd.indexOf(':');
    int secondColon = cmd.indexOf(':', firstColon + 1);
    long msVal = 0;
    int pwmVal = 190;
    if (secondColon > 0) {
      msVal = cmd.substring(firstColon + 1, secondColon).toInt();
      pwmVal = constrain(cmd.substring(secondColon + 1).toInt(), 0, 255);
    } else {
      msVal = cmd.substring(firstColon + 1).toInt();
    }
    if (msVal <= 0) {
      stopAll();
      Serial.println("DONE");
      return;
    }
    activeMode = cmd.startsWith("L:") ? MODE_LEFT : MODE_RIGHT;
    isPaused = false;
    remainingMs = msVal;
    activePwm = pwmVal;
    lastTickMs = millis();
    applyOutputs(activeMode, activePwm);
    digitalWrite(PIN_LED, HIGH);
    return;
  }
}

void setup() {
  pinMode(PIN_ENA, OUTPUT);
  pinMode(PIN_ENB, OUTPUT);
  pinMode(PIN_IN1, OUTPUT);
  pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_IN3, OUTPUT);
  pinMode(PIN_IN4, OUTPUT);
  pinMode(PIN_LED, OUTPUT);

  stopAll();
  Serial.begin(115200);
  delay(100);
  Serial.println("READY");
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      handleCommand(cmdBuffer);
      cmdBuffer = "";
    } else if (c != '\r') {
      cmdBuffer += c;
    }
  }

  unsigned long now = millis();

  if (activeMode != MODE_IDLE) {
    if (isPaused) {
      // Blink LED while paused on simulated obstacle or visitor far
      digitalWrite(PIN_LED, ((now / 250) % 2) == 0 ? HIGH : LOW);
      lastTickMs = now;
    } else {
      unsigned long dt = now - lastTickMs;
      lastTickMs = now;
      remainingMs -= (long)dt;
      if (remainingMs <= 0) {
        stopAll();
        Serial.println("DONE");
      }
    }
  }
}
