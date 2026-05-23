"""
app/services/sensor_service.py
DHT11 온습도 수집 + TFLite 추론 + DB 저장 + WebSocket 브로드캐스트

APScheduler로 2초마다 collect_and_process()를 실행합니다.
"""
import asyncio
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler

# ── DHT11 임포트 (라즈베리파이 아니면 Mock) ──────────────────
try:
    import board
    import adafruit_dht
    _dht = adafruit_dht.DHT11(board.D4)
    IS_REAL_SENSOR = True
    print("[Sensor] DHT11 초기화 완료 (GPIO 4)")
except Exception as e:
    IS_REAL_SENSOR = False
    print(f"[Sensor] Mock 센서 사용 ({e})")
    _dht = None

import numpy as np

from app.models.database import SessionLocal, save_reading, create_alert
from app.services.gpio_service import set_status_led, buzzer_alert
from app.services.tflite_service import TFLiteAnomalyDetector
from app.services.ws_manager import ws_manager

_scheduler: AsyncIOScheduler | None = None

# 직전 이상 상태 (중복 buzzer 방지)
_prev_anomaly = False


def _read_dht11() -> tuple[float, float]:
    """
    DHT11에서 온습도 읽기.
    실패 시 최대 3회 재시도 후 Mock 값 반환.
    """
    if not IS_REAL_SENSOR:
        # 개발 환경: 정상 범위 시뮬레이션
        temp = 24.0 + np.random.normal(0, 0.3)
        hum  = 55.0 + np.random.normal(0, 1.0)
        return round(float(temp), 1), round(float(hum), 1)

    for attempt in range(3):
        try:
            temp = _dht.temperature
            hum  = _dht.humidity
            if temp is not None and hum is not None:
                return round(float(temp), 1), round(float(hum), 1)
        except Exception:
            pass
        asyncio.sleep(0.5)

    # 3회 모두 실패 → 이전 값 유지 또는 기본값
    return 0.0, 0.0


async def collect_and_process():
    """
    2초마다 실행되는 메인 수집 루프:
    1. DHT11 읽기
    2. TFLite 추론
    3. GPIO 상태 갱신
    4. DB 저장
    5. WebSocket 브로드캐스트
    """
    global _prev_anomaly

    temperature, humidity = _read_dht11()

    # 0,0 은 센서 오류 → 스킵
    if temperature == 0.0 and humidity == 0.0:
        return

    # TFLite 추론
    detector      = TFLiteAnomalyDetector()
    score, is_anomaly = detector.predict(temperature, humidity)
    buffer_ready  = detector.get_buffer_fill_ratio() >= 1.0

    # GPIO 상태 갱신
    set_status_led(is_anomaly, buffer_ready)

    # 이상 신규 감지 → Buzzer + DB 경보 기록
    if is_anomaly and not _prev_anomaly:
        buzzer_alert()
        db = SessionLocal()
        try:
            create_alert(db, temperature, humidity, score)
        finally:
            db.close()

    _prev_anomaly = is_anomaly

    # DB 저장
    db = SessionLocal()
    try:
        reading = save_reading(db, temperature, humidity, is_anomaly, score)
        reading_dict = reading.to_dict()
    finally:
        db.close()

    # WebSocket 브로드캐스트
    payload = {
        **reading_dict,
        "buffer_fill": round(detector.get_buffer_fill_ratio(), 2),
        "status": "anomaly" if is_anomaly else ("warming" if not buffer_ready else "normal"),
    }
    await ws_manager.broadcast(payload)


def start_sensor_loop():
    """FastAPI lifespan에서 호출 — 스케줄러 시작"""
    global _scheduler
    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        collect_and_process,
        "interval",
        seconds=2,
        id="sensor_collect",
        max_instances=1,           # 이전 작업이 끝나지 않으면 스킵
        misfire_grace_time=5,
    )
    _scheduler.start()
    print("[Sensor] 수집 스케줄러 시작 (2초 간격)")


def stop_sensor_loop():
    """FastAPI lifespan 종료 시 호출"""
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        print("[Sensor] 수집 스케줄러 중지")
