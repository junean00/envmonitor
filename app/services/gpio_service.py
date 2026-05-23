"""
app/services/gpio_service.py
RGB LED · 단색 LED · Buzzer · Switch GPIO 제어 서비스

라즈베리파이가 아닌 환경에서는 MockGPIO로 자동 대체되어
개발/테스트 시에도 에러 없이 동작합니다.
"""
import asyncio
import threading
import time
from typing import Callable

# ── GPIO 임포트 (라즈베리파이 아니면 Mock) ───────────────────
try:
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    IS_PI = True
    print("[GPIO] RPi.GPIO 로드 완료")
except (ImportError, RuntimeError):
    IS_PI = False
    print("[GPIO] 개발 환경 — MockGPIO 사용 (실제 하드웨어 없음)")

    class _MockGPIO:
        BCM = OUT = IN = HIGH = LOW = PUD_UP = FALLING = BOTH = None
        def setmode(self, *a): pass
        def setwarnings(self, *a): pass
        def setup(self, *a, **kw): pass
        def output(self, *a): pass
        def input(self, pin): return 1
        def add_event_detect(self, *a, **kw): pass
        def cleanup(self): pass
    GPIO = _MockGPIO()

# ── GPIO 핀 번호 ─────────────────────────────────────────────
PIN_LED_R  = 17   # RGB LED Red
PIN_LED_G  = 27   # RGB LED Green
PIN_LED_B  = 22   # RGB LED Blue
PIN_LED    = 18   # 단색 LED (하트비트)
PIN_BUZZER = 23   # 능동형 Buzzer
PIN_SWITCH = 24   # Switch (풀업, GND 단락 시 LOW)


# ── 초기화 ───────────────────────────────────────────────────
def setup_gpio():
    """앱 시작 시 1회 호출 — 핀 방향 설정"""
    GPIO.setup(PIN_LED_R,  GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(PIN_LED_G,  GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(PIN_LED_B,  GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(PIN_LED,    GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(PIN_BUZZER, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(PIN_SWITCH, GPIO.IN,  pull_up_down=GPIO.PUD_UP)
    print("[GPIO] 핀 설정 완료")


def cleanup_gpio():
    """앱 종료 시 호출 — 핀 리셋"""
    GPIO.cleanup()
    print("[GPIO] 정리 완료")


# ── RGB LED 제어 ──────────────────────────────────────────────

def _set_rgb(r: bool, g: bool, b: bool):
    GPIO.output(PIN_LED_R, GPIO.HIGH if r else GPIO.LOW)
    GPIO.output(PIN_LED_G, GPIO.HIGH if g else GPIO.LOW)
    GPIO.output(PIN_LED_B, GPIO.HIGH if b else GPIO.LOW)


def led_green():
    """정상 상태"""
    _set_rgb(False, True, False)

def led_yellow():
    """경고 상태 (버퍼 수집 중)"""
    _set_rgb(True, True, False)

def led_red():
    """이상 탐지 경보"""
    _set_rgb(True, False, False)

def led_off():
    _set_rgb(False, False, False)


def set_status_led(is_anomaly: bool, buffer_ready: bool):
    """
    TFLite 추론 결과에 따라 RGB LED 자동 전환
      - 버퍼 미충족: 노랑 (데이터 수집 중)
      - 정상:         초록
      - 이상:         빨강
    """
    if not buffer_ready:
        led_yellow()
    elif is_anomaly:
        led_red()
    else:
        led_green()


# ── Buzzer ────────────────────────────────────────────────────

def _buzzer_beep(times: int = 3, duration: float = 0.2, interval: float = 0.3):
    """동기 함수 — 스레드에서 호출"""
    for i in range(times):
        GPIO.output(PIN_BUZZER, GPIO.HIGH)
        time.sleep(duration)
        GPIO.output(PIN_BUZZER, GPIO.LOW)
        if i < times - 1:
            time.sleep(interval)


def buzzer_alert():
    """이상 탐지 시 비동기 호출 — 별도 스레드에서 비프 3회"""
    t = threading.Thread(target=_buzzer_beep, args=(3,), daemon=True)
    t.start()


def buzzer_off():
    GPIO.output(PIN_BUZZER, GPIO.LOW)


# ── 단색 LED 하트비트 ─────────────────────────────────────────

_heartbeat_running = False

def start_heartbeat():
    """서버 동작 중 1초 간격 깜빡임 — 백그라운드 스레드"""
    global _heartbeat_running
    _heartbeat_running = True

    def _loop():
        while _heartbeat_running:
            GPIO.output(PIN_LED, GPIO.HIGH)
            time.sleep(0.1)
            GPIO.output(PIN_LED, GPIO.LOW)
            time.sleep(0.9)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    print("[GPIO] 하트비트 LED 시작")


def stop_heartbeat():
    global _heartbeat_running
    _heartbeat_running = False
    GPIO.output(PIN_LED, GPIO.LOW)


# ── Switch 인터럽트 등록 ──────────────────────────────────────

def register_switch_callback(callback: Callable):
    """
    Switch가 눌릴 때(FALLING edge) callback을 실행합니다.
    callback은 일반 함수 또는 async 함수 모두 지원합니다.
    """
    def _handler(channel):
        # 채터링 방지: 50ms 후 재확인
        time.sleep(0.05)
        if GPIO.input(PIN_SWITCH) == GPIO.LOW:
            print("[GPIO] Switch 입력 감지 — 경보 리셋")
            if asyncio.iscoroutinefunction(callback):
                asyncio.run(callback())
            else:
                callback()

    if IS_PI:
        try:
            GPIO.add_event_detect(
                PIN_SWITCH,
                GPIO.FALLING,
                callback=_handler,
                bouncetime=300,
            )
            print("[GPIO] Switch 인터럽트 등록 완료")
        except RuntimeError as e:
            print(f"[GPIO] Switch 인터럽트 등록 실패 (폴링 없이 계속 진행): {e}")
    else:
        print("[GPIO] Mock 환경 — Switch 인터럽트 스킵")
