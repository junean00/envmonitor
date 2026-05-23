// frontend/src/pages/Dashboard.jsx
// React 대시보드 — 완성본
// 의존성: npm install recharts swr axios

import { useState, useEffect, useCallback, useRef } from "react";
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, ReferenceLine,
} from "recharts";

const API_BASE = import.meta.env.VITE_API_URL || "http://192.168.135.190:8000";
const WS_URL   = API_BASE.replace(/^http/, "ws") + "/ws/realtime";

// ── 유틸 ─────────────────────────────────────────────────────
const fmt = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
const fmtTime = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
};

// ── 상태 배지 ─────────────────────────────────────────────────
function StatusBadge({ status }) {
  const map = {
    normal:  { label: "정상",     bg: "#DCFCE7", color: "#166534" },
    anomaly: { label: "이상 감지", bg: "#FEE2E2", color: "#991B1B" },
    warming: { label: "수집 중",   bg: "#FEF9C3", color: "#854D0E" },
  };
  const s = map[status] || map.warming;
  return (
    <span style={{
      background: s.bg, color: s.color,
      padding: "3px 10px", borderRadius: 9999,
      fontSize: 12, fontWeight: 500,
    }}>
      {s.label}
    </span>
  );
}

// ── 센서 카드 ─────────────────────────────────────────────────
function SensorCard({ label, value, unit, delta, color }) {
  const up = delta > 0;
  return (
    <div style={{
      background: "#fff", border: "0.5px solid #e5e7eb",
      borderRadius: 12, padding: "16px 20px", flex: 1, minWidth: 140,
    }}>
      <div style={{ fontSize: 12, color: "#6b7280", marginBottom: 4 }}>{label}</div>
      <div style={{ fontSize: 28, fontWeight: 600, color, lineHeight: 1 }}>
        {value}<span style={{ fontSize: 14, marginLeft: 2 }}>{unit}</span>
      </div>
      {delta != null && (
        <div style={{ fontSize: 12, color: up ? "#ef4444" : "#3b82f6", marginTop: 4 }}>
          {up ? "▲" : "▼"} {Math.abs(delta).toFixed(1)}{unit}
        </div>
      )}
    </div>
  );
}

// ── AI 점수 카드 ──────────────────────────────────────────────
function ScoreCard({ score, threshold, bufferFill }) {
  const pct = threshold > 0 ? Math.min((score / threshold) * 100, 100) : 0;
  const barColor = score > threshold ? "#ef4444" : score > threshold * 0.7 ? "#f59e0b" : "#22c55e";
  return (
    <div style={{
      background: "#fff", border: "0.5px solid #e5e7eb",
      borderRadius: 12, padding: "16px 20px", flex: 1, minWidth: 160,
    }}>
      <div style={{ fontSize: 12, color: "#6b7280", marginBottom: 4 }}>AI 이상 점수</div>
      <div style={{ fontSize: 22, fontWeight: 600, color: barColor }}>
        {fmt(score, 4)}
      </div>
      <div style={{ background: "#f3f4f6", borderRadius: 4, height: 6, margin: "8px 0 4px" }}>
        <div style={{ width: `${pct}%`, height: "100%", background: barColor, borderRadius: 4, transition: "width .4s" }} />
      </div>
      <div style={{ fontSize: 11, color: "#9ca3af" }}>
        임계값 {fmt(threshold, 4)} · 버퍼 {Math.round(bufferFill * 100)}%
      </div>
    </div>
  );
}

// ── 커스텀 툴팁 ───────────────────────────────────────────────
function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div style={{
      background: "#fff", border: "1px solid #e5e7eb",
      borderRadius: 8, padding: "8px 12px", fontSize: 12,
    }}>
      <div style={{ color: "#6b7280", marginBottom: 4 }}>{label}</div>
      {payload.map((p) => (
        <div key={p.dataKey} style={{ color: p.color }}>
          {p.name}: {fmt(p.value, p.dataKey === "anomaly_score" ? 4 : 1)}
          {p.dataKey !== "anomaly_score" ? (p.dataKey === "temperature" ? "°C" : "%") : ""}
        </div>
      ))}
    </div>
  );
}

// ── 메인 대시보드 ─────────────────────────────────────────────
export default function Dashboard() {
  const [current, setCurrent]   = useState(null);
  const [history, setHistory]   = useState([]);
  const [alerts, setAlerts]     = useState([]);
  const [wsStatus, setWsStatus] = useState("connecting");
  const wsRef = useRef(null);

  // ── 초기 데이터 로드 ────────────────────────────────────────
  const loadHistory = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/sensors?limit=150`);
      const data = await res.json();
      setHistory(data.map(d => ({
        ...d,
        time: fmtTime(d.timestamp),
      })));
    } catch (e) {
      console.error("history fetch error", e);
    }
  }, []);

  const loadAlerts = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/alerts?limit=20`);
      setAlerts(await res.json());
    } catch (e) {
      console.error("alerts fetch error", e);
    }
  }, []);

  // ── WebSocket 연결 ───────────────────────────────────────────
  useEffect(() => {
    let reconnectTimer;

    const connect = () => {
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        setWsStatus("connected");
        console.log("[WS] 연결됨");
      };

      ws.onmessage = (e) => {
        const d = JSON.parse(e.data);
        setCurrent(d);
        setHistory(prev => {
          const next = [...prev, { ...d, time: fmtTime(d.timestamp) }];
          return next.slice(-150);             // 최근 150개만 유지
        });
        if (d.status === "anomaly") loadAlerts();
      };

      ws.onerror = () => setWsStatus("error");
      ws.onclose = () => {
        setWsStatus("reconnecting");
        reconnectTimer = setTimeout(connect, 3000);
      };
    };

    loadHistory();
    loadAlerts();
    connect();

    return () => {
      clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, [loadHistory, loadAlerts]);

  // ── 경보 리셋 ────────────────────────────────────────────────
  const handleReset = async () => {
    await fetch(`${API_BASE}/api/alerts/reset`, { method: "POST" });
    loadAlerts();
  };

  // ── delta 계산 ───────────────────────────────────────────────
  const prev = history.length >= 2 ? history[history.length - 2] : null;
  const tempDelta = prev && current ? current.temperature - prev.temperature : null;
  const humDelta  = prev && current ? current.humidity    - prev.humidity    : null;

  const activeAlerts = alerts.filter(a => !a.resolved).length;
  const wsColor = { connected: "#22c55e", error: "#ef4444", reconnecting: "#f59e0b", connecting: "#9ca3af" };

  return (
    <div style={{ minHeight: "100vh", background: "#f9fafb", padding: "20px 16px", fontFamily: "sans-serif" }}>

      {/* 헤더 */}
      <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 20 }}>
        <div style={{ flex: 1 }}>
          <h1 style={{ fontSize: 20, fontWeight: 700, color: "#111827", margin: 0 }}>
            스마트 환경 모니터링
          </h1>
          <div style={{ fontSize: 12, color: "#6b7280", marginTop: 2 }}>
            TFLite LSTM 이상 탐지 시스템
          </div>
        </div>
        <StatusBadge status={current?.status || "warming"} />
        <div style={{
          width: 8, height: 8, borderRadius: "50%",
          background: wsColor[wsStatus] || "#9ca3af",
        }} title={`WebSocket: ${wsStatus}`} />
      </div>

      {/* 센서 카드 4개 */}
      <div style={{ display: "flex", gap: 10, marginBottom: 16, flexWrap: "wrap" }}>
        <SensorCard
          label="온도"
          value={fmt(current?.temperature)}
          unit="°C"
          delta={tempDelta}
          color="#ef4444"
        />
        <SensorCard
          label="습도"
          value={fmt(current?.humidity)}
          unit="%"
          delta={humDelta}
          color="#3b82f6"
        />
        <ScoreCard
          score={current?.anomaly_score || 0}
          threshold={0.015}
          bufferFill={current?.buffer_fill || 0}
        />
        <div style={{
          background: activeAlerts > 0 ? "#FEF2F2" : "#F0FDF4",
          border: `0.5px solid ${activeAlerts > 0 ? "#FECACA" : "#BBF7D0"}`,
          borderRadius: 12, padding: "16px 20px", flex: 1, minWidth: 140,
        }}>
          <div style={{ fontSize: 12, color: "#6b7280", marginBottom: 4 }}>미확인 경보</div>
          <div style={{ fontSize: 28, fontWeight: 600, color: activeAlerts > 0 ? "#dc2626" : "#16a34a" }}>
            {activeAlerts}
          </div>
          {activeAlerts > 0 && (
            <button
              onClick={handleReset}
              style={{
                marginTop: 6, fontSize: 11, padding: "3px 10px",
                border: "1px solid #fca5a5", borderRadius: 6,
                background: "#fee2e2", color: "#dc2626", cursor: "pointer",
              }}
            >
              전체 해제
            </button>
          )}
        </div>
      </div>

      {/* 시계열 차트 */}
      <div style={{
        background: "#fff", border: "0.5px solid #e5e7eb",
        borderRadius: 12, padding: "16px 8px 8px", marginBottom: 16,
      }}>
        <div style={{ fontSize: 13, fontWeight: 500, color: "#374151", marginBottom: 8, paddingLeft: 8 }}>
          실시간 온습도 추이
        </div>
        <ResponsiveContainer width="100%" height={200}>
          <LineChart data={history} margin={{ left: -10, right: 10 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#f3f4f6" />
            <XAxis dataKey="time" tick={{ fontSize: 10 }} interval="preserveStartEnd" />
            <YAxis yAxisId="th" domain={[10, 50]} tick={{ fontSize: 10 }} />
            <YAxis yAxisId="hm" orientation="right" domain={[20, 100]} tick={{ fontSize: 10 }} />
            <Tooltip content={<ChartTooltip />} />
            <Line
              yAxisId="th" type="monotone" dataKey="temperature"
              stroke="#ef4444" strokeWidth={1.5} dot={false} name="온도"
            />
            <Line
              yAxisId="hm" type="monotone" dataKey="humidity"
              stroke="#3b82f6" strokeWidth={1.5} dot={false} name="습도"
            />
            {/* 이상 감지 지점 마커 */}
            {history.filter(d => d.is_anomaly).map((d, i) => (
              <ReferenceLine
                key={i} yAxisId="th" x={d.time}
                stroke="#f59e0b" strokeWidth={1} strokeDasharray="2 2"
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* 경보 이력 */}
      <div style={{
        background: "#fff", border: "0.5px solid #e5e7eb",
        borderRadius: 12, padding: 16,
      }}>
        <div style={{ fontSize: 13, fontWeight: 500, color: "#374151", marginBottom: 10 }}>
          경보 이력
        </div>
        {alerts.length === 0 ? (
          <div style={{ fontSize: 13, color: "#9ca3af", textAlign: "center", padding: "20px 0" }}>
            경보 이력이 없습니다
          </div>
        ) : (
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
            <thead>
              <tr style={{ borderBottom: "1px solid #f3f4f6" }}>
                {["발생 시각", "온도", "습도", "점수", "상태"].map(h => (
                  <th key={h} style={{ padding: "6px 8px", color: "#6b7280", textAlign: "left", fontWeight: 500 }}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {alerts.map((a) => (
                <tr key={a.id} style={{ borderBottom: "1px solid #f9fafb" }}>
                  <td style={{ padding: "6px 8px", color: "#374151" }}>{fmtTime(a.created_at)}</td>
                  <td style={{ padding: "6px 8px", color: "#ef4444" }}>{fmt(a.temperature)}°C</td>
                  <td style={{ padding: "6px 8px", color: "#3b82f6" }}>{fmt(a.humidity)}%</td>
                  <td style={{ padding: "6px 8px", color: "#f59e0b", fontFamily: "monospace" }}>{fmt(a.score, 4)}</td>
                  <td style={{ padding: "6px 8px" }}>
                    <span style={{
                      padding: "2px 8px", borderRadius: 9999, fontSize: 11,
                      background: a.resolved ? "#DCFCE7" : "#FEE2E2",
                      color: a.resolved ? "#166534" : "#991B1B",
                    }}>
                      {a.resolved ? "✓ 확인됨" : "미확인"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 최하단 상태 */}
      <div style={{ marginTop: 12, fontSize: 11, color: "#9ca3af", textAlign: "center" }}>
        마지막 업데이트: {fmtTime(current?.timestamp)} · WS: {wsStatus} · 접속자: 확인 중
      </div>
    </div>
  );
}
