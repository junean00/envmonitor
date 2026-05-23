"""
app/models/database.py
SQLite 데이터베이스 모델 및 세션 관리
"""
from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    Boolean, Column, DateTime, Float, Integer, String,
    create_engine, event, text
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ── DB 경로 설정 ──────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH  = BASE_DIR / "data" / "envmonitor.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)

# WAL 모드 활성화 (동시 읽기/쓰기 성능 향상)
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, _):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


# ── 테이블 정의 ───────────────────────────────────────────────

class SensorReading(Base):
    """센서 수집 데이터 — 2초 간격으로 저장"""
    __tablename__ = "sensor_readings"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    timestamp     = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    temperature   = Column(Float, nullable=False)
    humidity      = Column(Float, nullable=False)
    is_anomaly    = Column(Boolean, default=False, nullable=False)
    anomaly_score = Column(Float, default=0.0)

    def to_dict(self):
        return {
            "id":            self.id,
            "timestamp":     self.timestamp.isoformat(),
            "temperature":   round(self.temperature, 2),
            "humidity":      round(self.humidity, 2),
            "is_anomaly":    self.is_anomaly,
            "anomaly_score": round(self.anomaly_score or 0, 6),
        }


class Alert(Base):
    """이상 탐지 경보 이력"""
    __tablename__ = "alerts"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False)
    temperature = Column(Float)
    humidity    = Column(Float)
    score       = Column(Float)
    resolved    = Column(Boolean, default=False, nullable=False, index=True)
    resolved_at = Column(DateTime, nullable=True)

    def to_dict(self):
        return {
            "id":          self.id,
            "created_at":  self.created_at.isoformat(),
            "temperature": round(self.temperature or 0, 2),
            "humidity":    round(self.humidity or 0, 2),
            "score":       round(self.score or 0, 6),
            "resolved":    self.resolved,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }


# ── 테이블 생성 ───────────────────────────────────────────────
def init_db():
    """앱 시작 시 1회 실행 — 테이블이 없으면 생성"""
    Base.metadata.create_all(bind=engine)
    print(f"[DB] 초기화 완료: {DB_PATH}")


# ── DB 세션 의존성 (FastAPI Depends용) ───────────────────────
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── CRUD 헬퍼 ─────────────────────────────────────────────────

def save_reading(
    db: Session,
    temperature: float,
    humidity: float,
    is_anomaly: bool,
    anomaly_score: float,
) -> SensorReading:
    reading = SensorReading(
        temperature=temperature,
        humidity=humidity,
        is_anomaly=is_anomaly,
        anomaly_score=anomaly_score,
    )
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return reading


def create_alert(
    db: Session,
    temperature: float,
    humidity: float,
    score: float,
) -> Alert:
    alert = Alert(temperature=temperature, humidity=humidity, score=score)
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def resolve_active_alerts(db: Session) -> int:
    """Switch 눌렸을 때 미확인 경보 전체 해제"""
    now = datetime.utcnow()
    updated = (
        db.query(Alert)
        .filter(Alert.resolved == False)
        .all()
    )
    for a in updated:
        a.resolved    = True
        a.resolved_at = now
    db.commit()
    return len(updated)


def get_recent_readings(db: Session, limit: int = 100):
    return (
        db.query(SensorReading)
        .order_by(SensorReading.timestamp.desc())
        .limit(limit)
        .all()
    )


def get_alerts(db: Session, resolved: bool | None = None, limit: int = 50):
    q = db.query(Alert)
    if resolved is not None:
        q = q.filter(Alert.resolved == resolved)
    return q.order_by(Alert.created_at.desc()).limit(limit).all()
