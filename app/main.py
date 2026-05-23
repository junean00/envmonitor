"""
app/main.py
FastAPI 서버 진입점

실행:
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.models.database import init_db
from app.routers import (
    sensors_router, alerts_router,
    inference_router, ws_router,
)
from app.services.gpio_service import (
    setup_gpio, cleanup_gpio,
    start_heartbeat, stop_heartbeat,
    register_switch_callback,
)
from app.services.sensor_service import start_sensor_loop, stop_sensor_loop


# ── Switch 콜백 (경보 리셋) ───────────────────────────────────
async def on_switch_pressed():
    """라즈베리파이 Switch → 미확인 경보 전체 해제"""
    from app.models.database import SessionLocal, resolve_active_alerts
    db = SessionLocal()
    try:
        count = resolve_active_alerts(db)
        print(f"[Switch] 경보 {count}개 해제")
    finally:
        db.close()


# ── FastAPI 앱 생명주기 ───────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── 시작 ────────────────────────────────────────────────
    print("=" * 50)
    print("  EnvMonitor FastAPI 서버 시작")
    print("=" * 50)

    init_db()                                      # DB 테이블 생성
    setup_gpio()                                   # GPIO 핀 초기화
    start_heartbeat()                              # LED 하트비트
    register_switch_callback(on_switch_pressed)   # Switch 인터럽트
    start_sensor_loop()                            # 2초 수집 루프

    yield  # ← 서버 실행 중

    # ── 종료 ────────────────────────────────────────────────
    stop_sensor_loop()
    stop_heartbeat()
    cleanup_gpio()
    print("  EnvMonitor 서버 종료")


# ── FastAPI 인스턴스 ──────────────────────────────────────────
app = FastAPI(
    title="EnvMonitor API",
    description="스마트 환경 모니터링 & TFLite 이상 탐지 시스템",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS (React 개발 서버 + Vercel 허용)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # 배포 시 실제 도메인으로 교체
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 라우터 등록 ───────────────────────────────────────────────
app.include_router(sensors_router)
app.include_router(alerts_router)
app.include_router(inference_router)
app.include_router(ws_router)


# ── 헬스체크 ─────────────────────────────────────────────────
@app.get("/health", tags=["system"])
def health():
    from app.services.ws_manager import ws_manager
    return {
        "status":      "ok",
        "ws_clients":  ws_manager.count,
        "version":     "1.0.0",
    }


@app.get("/", tags=["system"])
def root():
    return {
        "message": "EnvMonitor API",
        "docs":    "/docs",
        "health":  "/health",
    }
