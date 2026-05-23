"""
============================================================
 스마트 환경 모니터링 — Autoencoder 학습 & TFLite 변환
 Google Colab에서 실행하세요 (런타임 > GPU 불필요, CPU OK)
 실행 순서: 위에서 아래로 셀 전체 실행
============================================================
"""

# ─────────────────────────────────────────
# CELL 1 : 라이브러리 설치 & 임포트
# ─────────────────────────────────────────
# !pip install tensorflow numpy matplotlib  # Colab은 이미 설치되어 있음

import numpy as np
import tensorflow as tf
import matplotlib.pyplot as plt
import json, os

print(f"TensorFlow 버전: {tf.__version__}")


# ─────────────────────────────────────────
# CELL 2 : 합성 데이터 생성
# ─────────────────────────────────────────
np.random.seed(42)

N_NORMAL   = 5000   # 정상 샘플 수
N_ANOMALY  = 300    # 이상 샘플 수 (검증용)
SEQ_LEN    = 30     # 시퀀스 길이 (30개 = 60초치 데이터, 2초 간격)
N_FEATURES = 2      # [온도, 습도]

# ── 정상 범위 정의 ──────────────────────────
# 기숙사/연구실 기준
TEMP_MEAN, TEMP_STD = 24.0, 1.5   # 20~28°C
HUM_MEAN,  HUM_STD  = 55.0, 5.0   # 40~70%


def make_normal_sequence(n: int) -> np.ndarray:
    """정상 온습도 시퀀스 생성 (천천히 변화하는 시계열)"""
    seqs = []
    for _ in range(n):
        # 온도: 기저값 주변에서 ±0.1°C 씩 랜덤워크
        temp_base = np.random.normal(TEMP_MEAN, TEMP_STD * 0.5)
        temp = np.cumsum(np.random.normal(0, 0.1, SEQ_LEN)) + temp_base
        temp = np.clip(temp, 18, 30)

        # 습도: 기저값 주변에서 ±0.5% 씩 랜덤워크
        hum_base = np.random.normal(HUM_MEAN, HUM_STD * 0.5)
        hum = np.cumsum(np.random.normal(0, 0.5, SEQ_LEN)) + hum_base
        hum = np.clip(hum, 30, 80)

        seqs.append(np.stack([temp, hum], axis=-1))  # (30, 2)
    return np.array(seqs, dtype=np.float32)          # (N, 30, 2)


def make_anomaly_sequence(n: int) -> np.ndarray:
    """이상 온습도 시퀀스 생성 (3가지 패턴)"""
    seqs = []
    for i in range(n):
        pattern = i % 3
        temp_base = np.random.normal(TEMP_MEAN, TEMP_STD * 0.5)
        hum_base  = np.random.normal(HUM_MEAN,  HUM_STD  * 0.5)

        if pattern == 0:
            # 온도 급등 (에어컨 고장)
            temp = np.linspace(temp_base, temp_base + 15, SEQ_LEN)
            hum  = np.cumsum(np.random.normal(0, 0.5, SEQ_LEN)) + hum_base
        elif pattern == 1:
            # 습도 급변 (배관 누수)
            temp = np.cumsum(np.random.normal(0, 0.1, SEQ_LEN)) + temp_base
            hum  = np.linspace(hum_base, hum_base + 30, SEQ_LEN)
        else:
            # 온도+습도 동시 이상 (화재 전조)
            temp = np.linspace(temp_base, temp_base + 10, SEQ_LEN) \
                   + np.random.normal(0, 1, SEQ_LEN)
            hum  = np.linspace(hum_base, hum_base - 20, SEQ_LEN) \
                   + np.random.normal(0, 1, SEQ_LEN)

        temp = np.clip(temp, 0, 60)
        hum  = np.clip(hum,  0, 100)
        seqs.append(np.stack([temp, hum], axis=-1))
    return np.array(seqs, dtype=np.float32)


X_normal  = make_normal_sequence(N_NORMAL)
X_anomaly = make_anomaly_sequence(N_ANOMALY)

print(f"정상 데이터 shape : {X_normal.shape}")   # (5000, 30, 2)
print(f"이상 데이터 shape : {X_anomaly.shape}")  # (300, 30, 2)

# ── 정규화: 온도 /50, 습도 /100 → 0~1 범위 ──
X_normal_n  = X_normal  / np.array([50.0, 100.0])
X_anomaly_n = X_anomaly / np.array([50.0, 100.0])

# ── 데이터 분할 ──
split = int(N_NORMAL * 0.9)
X_train = X_normal_n[:split]   # 4500개 학습
X_val   = X_normal_n[split:]   # 500개 검증

print(f"\n학습 셋: {X_train.shape}, 검증 셋: {X_val.shape}")


# ─────────────────────────────────────────
# CELL 3 : 데이터 시각화 (선택)
# ─────────────────────────────────────────
fig, axes = plt.subplots(2, 2, figsize=(12, 6))
fig.suptitle("합성 데이터 샘플 시각화", fontsize=14)

for i, ax in enumerate(axes[0]):
    ax.plot(X_normal[i, :, 0], label="온도 (°C)", color="#38BDF8")
    ax.plot(X_normal[i, :, 1], label="습도 (%)", color="#34D399")
    ax.set_title(f"정상 샘플 #{i+1}")
    ax.legend(fontsize=8)
    ax.set_xlabel("시간 스텝 (×2초)")

for i, ax in enumerate(axes[1]):
    ax.plot(X_anomaly[i, :, 0], label="온도 (°C)", color="#F87171")
    ax.plot(X_anomaly[i, :, 1], label="습도 (%)", color="#FBBF24")
    ax.set_title(f"이상 샘플 #{i+1}")
    ax.legend(fontsize=8)
    ax.set_xlabel("시간 스텝 (×2초)")

plt.tight_layout()
plt.savefig("data_samples.png", dpi=120)
plt.show()
print("data_samples.png 저장 완료")


# ─────────────────────────────────────────
# CELL 4 : LSTM Autoencoder 모델 정의
# ─────────────────────────────────────────
def build_autoencoder(seq_len: int, n_features: int, latent_dim: int = 8):
    """
    LSTM Autoencoder
    입력  : (batch, seq_len, n_features)
    출력  : (batch, seq_len, n_features)  ← 입력을 복원
    이상  : 복원 오차(MSE)가 임계값 초과 시 이상으로 판단
    """
    inputs = tf.keras.Input(shape=(seq_len, n_features), name="input")

    # Encoder (implementation=1: TFLite 내장 LSTM op 사용, flex op 방지)
    x = tf.keras.layers.LSTM(32, return_sequences=True, implementation=1, name="enc_lstm1")(inputs)
    x = tf.keras.layers.LSTM(latent_dim, return_sequences=False, implementation=1, name="enc_lstm2")(x)

    # Bottleneck → Decoder 준비
    x = tf.keras.layers.RepeatVector(seq_len, name="repeat")(x)

    # Decoder
    x = tf.keras.layers.LSTM(latent_dim, return_sequences=True, implementation=1, name="dec_lstm1")(x)
    x = tf.keras.layers.LSTM(32, return_sequences=True, implementation=1, name="dec_lstm2")(x)
    outputs = tf.keras.layers.TimeDistributed(
        tf.keras.layers.Dense(n_features), name="output"
    )(x)

    model = tf.keras.Model(inputs, outputs, name="lstm_autoencoder")
    return model


model = build_autoencoder(SEQ_LEN, N_FEATURES)
model.summary()

model.compile(
    optimizer=tf.keras.optimizers.Adam(learning_rate=1e-3),
    loss="mse"
)


# ─────────────────────────────────────────
# CELL 5 : 모델 학습
# ─────────────────────────────────────────
callbacks = [
    tf.keras.callbacks.EarlyStopping(
        monitor="val_loss", patience=10, restore_best_weights=True
    ),
    tf.keras.callbacks.ReduceLROnPlateau(
        monitor="val_loss", factor=0.5, patience=5, min_lr=1e-5
    ),
]

history = model.fit(
    X_train, X_train,           # 입력 = 출력 (Autoencoder)
    epochs=100,
    batch_size=64,
    validation_data=(X_val, X_val),
    callbacks=callbacks,
    verbose=1,
)

# 학습 곡선 저장
plt.figure(figsize=(8, 4))
plt.plot(history.history["loss"],     label="Train Loss", color="#38BDF8")
plt.plot(history.history["val_loss"], label="Val Loss",   color="#F87171")
plt.title("학습 손실 곡선")
plt.xlabel("Epoch")
plt.ylabel("MSE Loss")
plt.legend()
plt.tight_layout()
plt.savefig("training_curve.png", dpi=120)
plt.show()
print("training_curve.png 저장 완료")


# ─────────────────────────────────────────
# CELL 6 : 임계값(Threshold) 계산
# ─────────────────────────────────────────
# 정상 검증 데이터로 복원 오차 계산
val_recon  = model.predict(X_val, verbose=0)
val_errors = np.mean(np.square(X_val - val_recon), axis=(1, 2))  # (N,)

# 95 퍼센타일을 임계값으로 사용
THRESHOLD = float(np.percentile(val_errors, 95))
print(f"\n임계값 (95 퍼센타일): {THRESHOLD:.6f}")
print(f"정상 오차 범위: {val_errors.min():.6f} ~ {val_errors.max():.6f}")
print(f"정상 오차 평균: {val_errors.mean():.6f}")

# 이상 데이터 오차 확인
anom_recon  = model.predict(X_anomaly_n, verbose=0)
anom_errors = np.mean(np.square(X_anomaly_n - anom_recon), axis=(1, 2))
print(f"\n이상 오차 범위: {anom_errors.min():.6f} ~ {anom_errors.max():.6f}")
print(f"이상 오차 평균: {anom_errors.mean():.6f}")

# 성능 확인
tp = np.sum(anom_errors > THRESHOLD)
fp_rate = np.sum(val_errors  > THRESHOLD) / len(val_errors)
recall  = tp / len(anom_errors)
print(f"\n=== 성능 요약 ===")
print(f"Recall (이상 탐지율): {recall*100:.1f}%  (목표: ≥ 90%)")
print(f"False Positive Rate : {fp_rate*100:.1f}%  (목표: ≤ 5%)")

# 오차 분포 시각화
plt.figure(figsize=(10, 4))
plt.hist(val_errors,  bins=50, alpha=0.6, label="정상 오차",  color="#34D399")
plt.hist(anom_errors, bins=50, alpha=0.6, label="이상 오차",  color="#F87171")
plt.axvline(THRESHOLD, color="#FBBF24", linestyle="--", linewidth=2,
            label=f"임계값 = {THRESHOLD:.4f}")
plt.xlabel("복원 오차 (MSE)")
plt.ylabel("빈도")
plt.title("정상 vs 이상 복원 오차 분포")
plt.legend()
plt.tight_layout()
plt.savefig("error_distribution.png", dpi=120)
plt.show()
print("error_distribution.png 저장 완료")


# ─────────────────────────────────────────
# CELL 7 : TFLite 변환 (INT8 양자화)
# ─────────────────────────────────────────
os.makedirs("output", exist_ok=True)

# ── 7-1. Keras 모델 저장 ──
model.save("output/autoencoder.keras")
print("Keras 모델 저장: output/autoencoder.keras")

# ── 7-2. TFLite 변환 (Dynamic Range 양자화) ──
converter = tf.lite.TFLiteConverter.from_keras_model(model)
converter.optimizations = [tf.lite.Optimize.DEFAULT]
converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS]  # flex op 사용 금지

# 대표 데이터셋 (INT8 Full 양자화용 — 선택사항이지만 성능 향상)
def representative_dataset():
    for i in range(0, min(500, len(X_train)), 1):
        yield [X_train[i:i+1]]   # (1, 30, 2)

converter.representative_dataset = representative_dataset

tflite_model = converter.convert()

TFLITE_PATH = "output/model.tflite"
with open(TFLITE_PATH, "wb") as f:
    f.write(tflite_model)

orig_size  = os.path.getsize("output/autoencoder.keras") / 1024
tflite_size = os.path.getsize(TFLITE_PATH) / 1024
print(f"\nKeras 모델 크기  : {orig_size:.1f} KB")
print(f"TFLite 모델 크기 : {tflite_size:.1f} KB")
print(f"압축률           : {orig_size/tflite_size:.1f}x")


# ─────────────────────────────────────────
# CELL 8 : TFLite 변환 검증 (라즈베리파이 동일 환경 테스트)
# ─────────────────────────────────────────
tflite_interpreter = tf.lite.Interpreter(model_path=TFLITE_PATH)
tflite_interpreter.allocate_tensors()

input_details  = tflite_interpreter.get_input_details()
output_details = tflite_interpreter.get_output_details()

print(f"입력 텐서 shape: {input_details[0]['shape']}")   # [1, 30, 2]
print(f"출력 텐서 shape: {output_details[0]['shape']}")  # [1, 30, 2]

# 정상 샘플 1개 추론 테스트
test_normal = X_val[0:1].astype(np.float32)
tflite_interpreter.set_tensor(input_details[0]['index'], test_normal)
tflite_interpreter.invoke()
recon = tflite_interpreter.get_tensor(output_details[0]['index'])
score_normal = float(np.mean((test_normal - recon) ** 2))

# 이상 샘플 1개 추론 테스트
test_anomaly = X_anomaly_n[0:1].astype(np.float32)
tflite_interpreter.set_tensor(input_details[0]['index'], test_anomaly)
tflite_interpreter.invoke()
recon = tflite_interpreter.get_tensor(output_details[0]['index'])
score_anomaly = float(np.mean((test_anomaly - recon) ** 2))

print(f"\n=== TFLite 추론 검증 ===")
print(f"정상 샘플 오차: {score_normal:.6f}  →  {'정상 ✅' if score_normal <= THRESHOLD else '이상 ❌'}")
print(f"이상 샘플 오차: {score_anomaly:.6f}  →  {'이상 ✅' if score_anomaly > THRESHOLD else '정상 ❌'}")


# ─────────────────────────────────────────
# CELL 9 : 설정 파일 저장 (라즈베리파이에서 임계값 로드용)
# ─────────────────────────────────────────
config = {
    "threshold":   THRESHOLD,
    "seq_len":     SEQ_LEN,
    "n_features":  N_FEATURES,
    "temp_scale":  50.0,
    "hum_scale":   100.0,
    "temp_mean":   TEMP_MEAN,
    "temp_std":    TEMP_STD,
    "hum_mean":    HUM_MEAN,
    "hum_std":     HUM_STD,
    "model_info": {
        "type":        "LSTM_Autoencoder",
        "latent_dim":  8,
        "input_shape": [1, SEQ_LEN, N_FEATURES],
        "training":    "synthetic_data_5000_samples",
    }
}

with open("output/model_config.json", "w") as f:
    json.dump(config, f, indent=2, ensure_ascii=False)

print("설정 파일 저장: output/model_config.json")
print(json.dumps(config, indent=2, ensure_ascii=False))


# ─────────────────────────────────────────
# CELL 10 : Colab에서 파일 다운로드
# ─────────────────────────────────────────
# Google Colab에서만 동작하는 코드입니다.
try:
    from google.colab import files
    files.download("output/model.tflite")
    files.download("output/model_config.json")
    print("\n두 파일을 다운로드했습니다.")
    print("라즈베리파이의 app/ml/ 폴더에 복사하세요.")
except ImportError:
    print("\n로컬 환경입니다. output/ 폴더에서 파일을 확인하세요:")
    print("  - output/model.tflite")
    print("  - output/model_config.json")

print("\n=== 완료 ===")
print(f"임계값: {THRESHOLD:.6f}")
print("이 값을 라즈베리파이 tflite_service.py에 자동으로 로드합니다.")
