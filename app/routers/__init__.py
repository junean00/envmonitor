"""
app/routers/sensors.py  — 센서 데이터 API
app/routers/alerts.py   — 경보 이력 API
app/routers/ws.py       — WebSocket 실시간 스트림
"""

# ══════════════════════════════════════════════════════════════
# sensors.py
# ══════════════════════════════════════════════════════════════
# from app.routers.sensors import router as sensors_router

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.models.database import (
    get_db, get_recent_readings,
    get_alerts, resolve_active_alerts,
)
from app.services.tflite_service import TFLiteAnomalyDetector

sensors_router = APIRouter(prefix="/api/sensors", tags=["sensors"])

@sensors_router.get("/latest")
def latest_sensor(db: Session = Depends(get_db)):
    """가장 최신 센서 데이터 1건"""
    rows = get_recent_readings(db, limit=1)
    if not rows:
        return {"message": "데이터 없음 — 수집 대기 중"}
    return rows[0].to_dict()


@sensors_router.get("")
def sensor_history(
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """최근 N개 센서 데이터 (기본 100개, 최대 1000개)"""
    rows = get_recent_readings(db, limit=limit)
    return [r.to_dict() for r in reversed(rows)]  # 오래된 것 먼저 (차트용)


# ══════════════════════════════════════════════════════════════
# alerts.py
# ══════════════════════════════════════════════════════════════

alerts_router = APIRouter(prefix="/api/alerts", tags=["alerts"])

@alerts_router.get("")
def get_alert_history(
    resolved: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """경보 이력 조회. resolved=false 이면 미확인만"""
    rows = get_alerts(db, resolved=resolved, limit=limit)
    return [a.to_dict() for a in rows]


@alerts_router.post("/reset")
def reset_alerts(db: Session = Depends(get_db)):
    """활성 경보 전체 해제 (Switch 눌림 또는 웹에서 수동 리셋)"""
    count = resolve_active_alerts(db)
    return {"resolved_count": count, "message": f"{count}개 경보가 해제되었습니다."}


# ══════════════════════════════════════════════════════════════
# inference.py
# ══════════════════════════════════════════════════════════════

inference_router = APIRouter(prefix="/api/inference", tags=["inference"])

@inference_router.get("/status")
def inference_status():
    """TFLite 모델 상태 및 버퍼 충전율"""
    try:
        detector = TFLiteAnomalyDetector()
        return {
            "model_loaded":  True,
            "threshold":     round(detector.threshold, 6),
            "seq_len":       detector.seq_len,
            "buffer_fill":   round(detector.get_buffer_fill_ratio(), 2),
            "buffer_ready":  detector.get_buffer_fill_ratio() >= 1.0,
        }
    except Exception as e:
        return {"model_loaded": False, "error": str(e)}


# ══════════════════════════════════════════════════════════════
# ws.py  — WebSocket 엔드포인트
# ══════════════════════════════════════════════════════════════

from fastapi import WebSocket, WebSocketDisconnect
from app.services.ws_manager import ws_manager

ws_router = APIRouter(tags=["websocket"])

@ws_router.websocket("/ws/realtime")
async def websocket_realtime(websocket: WebSocket):
    """
    실시간 센서 + 이상 탐지 데이터 스트림.
    센서 수집(2초)마다 broadcast_manager가 자동으로 메시지를 보냅니다.
    """
    await ws_manager.connect(websocket)
    try:
        while True:
            # 클라이언트 메시지 수신 대기 (연결 유지 목적)
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
