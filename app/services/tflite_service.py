"""
app/services/tflite_service.py
라즈베리파이에서 실행되는 TFLite 추론 서비스

사용법:
    from services.tflite_service import TFLiteAnomalyDetector
    detector = TFLiteAnomalyDetector()
    score, is_anomaly = detector.predict(temperature=25.3, humidity=58.0)
"""

import json
import os
import threading
from collections import deque
from pathlib import Path

import numpy as np

# tflite-runtime → ai-edge-litert (라즈베리파이) → tensorflow.lite (로컬 개발)
try:
    import tflite_runtime.interpreter as tflite
except ImportError:
    try:
        import ai_edge_litert.interpreter as tflite
    except ImportError:
        import tensorflow.lite as tflite

# ──────────────────────────────────────────────
# 경로 설정
# ──────────────────────────────────────────────
BASE_DIR    = Path(__file__).resolve().parent.parent.parent
MODEL_PATH  = BASE_DIR / "ml" / "model.tflite"
CONFIG_PATH = BASE_DIR / "ml" / "model_config.json"


class TFLiteAnomalyDetector:
    """
    LSTM Autoencoder TFLite 이상 탐지기 (싱글턴 패턴)

    - 최근 SEQ_LEN 개 데이터를 deque로 유지
    - 데이터가 쌓이기 전까지는 (0.0, False) 반환
    - 스레드 안전 (Lock 사용)
    """

    _instance = None
    _lock      = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._infer_lock  = threading.Lock()

        # ── 설정 파일 로드 ──
        if not CONFIG_PATH.exists():
            raise FileNotFoundError(
                f"model_config.json 없음: {CONFIG_PATH}\n"
                "Colab에서 train_and_convert.py 실행 후 파일을 복사하세요."
            )
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)

        self.threshold  = cfg["threshold"]
        self.seq_len    = cfg["seq_len"]       # 30
        self.temp_scale = cfg["temp_scale"]    # 50.0
        self.hum_scale  = cfg["hum_scale"]     # 100.0

        # ── 데이터 버퍼 ──
        self._buffer: deque = deque(maxlen=self.seq_len)

        # ── TFLite 인터프리터 로드 ──
        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"model.tflite 없음: {MODEL_PATH}\n"
                "Colab에서 train_and_convert.py 실행 후 파일을 복사하세요."
            )
        self._interpreter = tflite.Interpreter(model_path=str(MODEL_PATH))
        self._interpreter.allocate_tensors()

        details = self._interpreter.get_input_details()
        self._input_idx  = details[0]["index"]
        self._output_idx = self._interpreter.get_output_details()[0]["index"]

        print(f"[TFLiteAnomalyDetector] 모델 로드 완료")
        print(f"  임계값  : {self.threshold:.6f}")
        print(f"  버퍼 크기: {self.seq_len}")
        print(f"  모델 경로: {MODEL_PATH}")
        self._initialized = True

    # ──────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────
    def predict(self, temperature: float, humidity: float) -> tuple[float, bool]:
        """
        새로운 센서 값을 받아 이상 여부를 판단한다.

        Args:
            temperature: 온도 (°C)
            humidity:    습도 (%)

        Returns:
            (anomaly_score, is_anomaly)
            - anomaly_score : MSE 복원 오차 (낮을수록 정상)
            - is_anomaly    : score > threshold 이면 True
        """
        # 버퍼에 추가
        self._buffer.append([
            temperature / self.temp_scale,
            humidity    / self.hum_scale,
        ])

        # 버퍼가 아직 충분히 쌓이지 않았으면 추론 보류
        if len(self._buffer) < self.seq_len:
            return 0.0, False

        # 추론 (스레드 안전)
        with self._infer_lock:
            seq = np.array(self._buffer, dtype=np.float32)[np.newaxis]  # (1, 30, 2)

            self._interpreter.set_tensor(self._input_idx, seq)
            self._interpreter.invoke()
            recon = self._interpreter.get_tensor(self._output_idx)      # (1, 30, 2)

        score = float(np.mean((seq - recon) ** 2))
        return score, score > self.threshold

    def get_buffer_fill_ratio(self) -> float:
        """버퍼가 얼마나 찼는지 반환 (0.0 ~ 1.0)"""
        return len(self._buffer) / self.seq_len

    def reset_buffer(self):
        """버퍼 초기화 (재시작 또는 테스트 시 사용)"""
        self._buffer.clear()
        print("[TFLiteAnomalyDetector] 버퍼 초기화")


# ──────────────────────────────────────────────
# 모듈 직접 실행 시 간단한 동작 테스트
# ──────────────────────────────────────────────
if __name__ == "__main__":
    print("=== TFLite 추론 서비스 단위 테스트 ===\n")

    detector = TFLiteAnomalyDetector()

    # 정상 데이터 30개 넣기
    print("── 정상 시퀀스 (30개) ──")
    for i in range(30):
        temp = 24.0 + np.random.normal(0, 0.3)
        hum  = 55.0 + np.random.normal(0, 1.0)
        score, is_anomaly = detector.predict(temp, hum)
        if i >= 29:
            print(f"  temp={temp:.1f}°C  hum={hum:.1f}%  "
                  f"score={score:.6f}  anomaly={is_anomaly}")

    # 이상 데이터 5개 넣기 (온도 급등)
    print("\n── 이상 시퀀스 (온도 급등) ──")
    for i in range(5):
        temp = 35.0 + i * 2.0   # 급등
        hum  = 55.0
        score, is_anomaly = detector.predict(temp, hum)
        print(f"  temp={temp:.1f}°C  hum={hum:.1f}%  "
              f"score={score:.6f}  anomaly={is_anomaly}")
