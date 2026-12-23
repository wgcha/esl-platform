// 정규화 격자 그림 1개(계약 §5.4·§7.4) — EnvelopeMap 틀을 일반화: 하중 F_n(발산 ±range) / 변형 ‖u‖(순차 0..range) + 면내 화살표 + umax 핀 + 외곽선.
// 색은 lib/colormap.ts 역할(seq·div)만 쓴다(정점·색 리터럴 없음). ξ 가로 · η 세로(위쪽).
import { css, cssGradient, f3, mapFor } from "../../../lib/colormap";

export type FigKind = "load" | "disp";

export function GridFigure({
  kind,
  values,
  range,
  arrows,
  pin,
  outline,
  label,
  testId,
}: {
  kind: FigKind;
  /** [i][j] — 하중 = F_n(부호 있음), 변형 = ‖u‖ */
  values: number[][];
  /** 하중: ±range, 변형: 0..range — 비교하는 칸 공통 값(API range) */
  range: number;
  arrows?: { xi: number[][]; eta: number[][] };
  pin?: { xi: number | null; eta: number | null } | null;
  /** 외곽 선분 [[[ξ0, η0], [ξ1, η1]], …] (정규화 좌표 — 코어 xcompare.fields) */
  outline?: number[][][];
  label: string;
  testId?: string;
}) {
  const nx = values.length;
  const ny = values[0]?.length ?? 0;
  const c = 18;
  const W = nx * c;
  const H = ny * c;
  // 여백 = umax 핀 바깥 원 반지름 + 선 굵기 — 격자 가장자리 핀이 잘리지 않게(하중·변형 그림 같은 여백이라 크기 같음)
  const PIN_R = 5;
  const PAD = PIN_R + 2;
  const role = kind === "load" ? "div" : "seq";
  const map = mapFor(role);
  const R = range > 0 ? range : 1;
  const t = (v: number) => (kind === "load" ? 0.5 + v / (2 * R) : v / R);
  let amax = 0;
  if (arrows) for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) amax = Math.max(amax, Math.hypot(arrows.xi[i]?.[j] ?? 0, arrows.eta[i]?.[j] ?? 0));
  return (
    <figure className="xc-fig" data-testid={testId} data-kind={kind} data-role={role} data-range={String(range)}>
      <figcaption className="xc-fig-cap small">{label}</figcaption>
      <svg viewBox={`${-PAD} ${-PAD} ${W + 2 * PAD} ${H + 2 * PAD}`} data-pad={PAD} role="img" aria-label={label} preserveAspectRatio="xMidYMid meet">
        {values.map((col, i) =>
          col.map((v, j) => (
            <rect key={`${i}-${j}`} x={i * c} y={H - (j + 1) * c} width={c} height={c} fill={css(map, t(v))}>
              <title>{`셀 ${kind === "load" ? "F_n" : "‖u‖"} ${f3(v)}`}</title>
            </rect>
          )),
        )}
        {arrows &&
          amax > 0 &&
          arrows.xi.map((col, i) =>
            col.map((fx, j) => {
              const fy = arrows.eta[i]?.[j] ?? 0;
              const m = Math.hypot(fx, fy);
              if (m < 0.08 * amax) return null;
              const L = (m / amax) * c * 0.9;
              const cx = (i + 0.5) * c;
              const cy = H - (j + 0.5) * c;
              const dx = (fx / m) * L;
              const dy = -(fy / m) * L;
              const hx = (fx / m) * 3;
              const hy = -(fy / m) * 3;
              return (
                <g key={`a${i}-${j}`} className="xc-arrow">
                  <line x1={cx - dx / 2} y1={cy - dy / 2} x2={cx + dx / 2} y2={cy + dy / 2} />
                  <polygon points={`${cx + dx / 2},${cy + dy / 2} ${cx + dx / 2 - hx - hy * 0.6},${cy + dy / 2 - hy + hx * 0.6} ${cx + dx / 2 - hx + hy * 0.6},${cy + dy / 2 - hy - hx * 0.6}`} />
                </g>
              );
            }),
          )}
        {outline?.map((s, k) => (
          <line key={`o${k}`} className="xc-outline" x1={s[0][0] * W} y1={H - s[0][1] * H} x2={s[1][0] * W} y2={H - s[1][1] * H} />
        ))}
        <rect className="outline" x={0.5} y={0.5} width={W - 1} height={H - 1} />
        {pin && pin.xi != null && pin.eta != null && (
          <g className="xc-pin" data-testid="xc-pin">
            <circle cx={pin.xi * W} cy={H - pin.eta * H} r={PIN_R} />
            <circle cx={pin.xi * W} cy={H - pin.eta * H} r={1.6} />
          </g>
        )}
      </svg>
    </figure>
  );
}

/** 그림 범례(공통 1개) — 하중 = −R 파랑 · 0 · +R 빨강, 변형 = 0 → R(높음 = 빨강) */
export function FigLegend({ kind, range, unit }: { kind: FigKind; range: number; unit?: string }) {
  const role = kind === "load" ? "div" : "seq";
  const u = unit ? ` ${unit}` : "";
  return (
    <div className="xc-legend small" data-testid={`xc-legend-${kind}`} data-role={role} data-range={String(range)} title={kind === "disp" ? "그림은 칸 평균이라 요약의 최대 변위보다 작을 수 있습니다" : undefined}>
      <span className="xc-legend-name">{kind === "load" ? "하중 F_n" : "변형 ‖u‖"}</span>
      <span className="mono">{kind === "load" ? `−${f3(range)}${u}` : `0${u}`}</span>
      <span className="ramp" data-testid={`xc-ramp-${kind}`} style={{ background: cssGradient(mapFor(role)) }} />
      <span className="mono">{`${f3(range)}${u}`}</span>
      <span className="muted">{kind === "load" ? "+ 빨강 · − 파랑" : "높음 = 빨강"}</span>
    </div>
  );
}
