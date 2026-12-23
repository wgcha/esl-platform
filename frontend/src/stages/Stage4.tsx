// ③ ESL(v0.26.0 esl_simple_screens.md §3): 입력 요약 → 결과(상태·대표 지수·경고) → 3D 보기.
import { useSearchParams } from "react-router-dom";
import { api } from "../api/endpoints";
import type { EslRunOut } from "../api/types";
import { history } from "../api/history";
import { KeyIndex } from "../components/KeyIndex";
import { PastFrame } from "../components/PastBadge";
import { Badge, Card, Empty, Stat } from "../components/ui";
import { CaseView3D } from "../view3d/CaseView3D";
import type { ReconIndex } from "../view3d/useRecon";
import { usePolling } from "../lib/usePolling";
import { plainText } from "../lib/plainText";
import { METRIC_LABEL } from "../lib/format";
import { StageFrame, type StageProps } from "./StageFrame";
import { blockReason, eslPrereq, submitJob, useAction } from "./common";
import { stepPath, stepState } from "../shell/StageStepper";

/** 소성 영역이 있을 때만 경고 한 줄(없으면 null) */
export function plasticWarnText(r: Pick<EslRunOut, "forces">): string | null {
  const p = r.forces?.plastic;
  if (p?.status !== "ok" || !((p.frac ?? 0) > 0)) return null;
  const pc = (p.frac ?? 0) * 100;
  return `소성 영역이 있어 선형 ESL 이 그 부분을 재현하지 못합니다(면적 ${pc < 0.05 ? "<0.1" : pc.toFixed(1)} %)`;
}

function ResultCard({ r, index }: { r: EslRunOut; index: ReconIndex }) {
  const plastic = plasticWarnText(r);
  return (
    <Card title="결과" right={r.status === "READY" ? <Badge kind="ok">READY</Badge> : <Badge kind="bad">FAILED</Badge>}>
      <KeyIndex mac={index.mac} umaxErr={index.umaxErr} why={index.why} />
      {(r.warnings.length > 0 || plastic) && (
        <ul className="reasons">
          {r.warnings.map((w) => (
            <li key={w} className="small warn-text">
              {plainText(w)}
            </li>
          ))}
          {plastic && (
            <li className="small warn-text" data-testid="esl-plastic-line">
              {plastic}
            </li>
          )}
        </ul>
      )}
    </Card>
  );
}

export function Stage4({ c, reload, allowed }: StageProps) {
  const [sp] = useSearchParams();
  const pastRunId = sp.get("run"); // 과거 실행 읽기 전용(?run=)
  const runId = pastRunId ?? c.current_esl_run_id;
  const run = usePolling(() => (runId ? api.eslRun(runId) : Promise.resolve(null)), 0, [runId, c.version]);
  const sets = usePolling(() => (c.current_support_set_id ? api.supportSets(c.id) : Promise.resolve([])), 0, [c.current_support_set_id]);
  const support = sets.data?.find((s) => s.id === c.current_support_set_id);
  const act = useAction(reload);
  const r = run.data;
  const pastJobId = pastRunId ? r?.job_id ?? null : null;
  const review = usePolling(() => (pastJobId ? history.review(pastJobId) : Promise.resolve(null)), 0, [pastJobId]);

  // 3D 하중 보기(과거 실행은 availability = full 일 때만)
  const showLoad = !!r && !(pastRunId && review.data?.result.availability !== "full");

  const prereq = eslPrereq(c);

  const inputCard = !pastRunId && (
    <Card title="입력 요약">
      <div className="stats">
        <Stat
          label="t*"
          value={c.tstar ? `${c.tstar.time.toFixed(3)} s (프레임 ${c.tstar.frame_index})` : "–"}
          hint={c.tstar ? `${METRIC_LABEL[c.tstar.metric]} · 요소 ${c.tstar.elem_id}` : undefined}
        />
        <Stat label="지지 노드" value={support ? support.node_ids.join(", ") : "–"} />
      </div>
      {r && (r.frame_index !== c.tstar?.frame_index || r.support_set_id !== c.current_support_set_id) && (
        <div className="small warn-text">
          아래 결과는 이전 입력(프레임 {r.frame_index}) 기준입니다.
        </div>
      )}
    </Card>
  );
  const top = (index: ReconIndex) => (
    <div className={inputCard ? "grid2 esl-top" : undefined}>
      {inputCard}
      {r && <ResultCard r={r} index={index} />}
    </div>
  );
  const content =
    !runId || !r ? (
      <>
        {inputCard}
        <Empty>{runId ? "불러오는 중…" : "아직 ESL을 계산하지 않았습니다"}</Empty>
      </>
    ) : showLoad ? (
      <div className="val-stack esl-view">
        <CaseView3D
          runId={runId}
          enabled={showLoad}
          head={top}
          note={
            c.extract_summary?.cumulative ? (
              <div className="small muted" data-testid="v3d-state-note">
                형상: 이전 런 변형 상태
              </div>
            ) : null
          }
        />
      </div>
    ) : (
      top({ mac: null, umaxErr: null, why: "보존 파일이 없어 표시할 수 없습니다" })
    );
  if (pastRunId)
    return (
      <PastFrame title="③ ESL" review={review.data} error={run.error ?? review.error} currentHref={stepPath(c.project_id, c.id, 3)}>
        {content}
      </PastFrame>
    );
  return (
    <StageFrame
      title="③ ESL"
      status={stepState(c, 3)}
      error={act.error ?? run.error}
      onJobDone={() => void reload()}
      primary={{ label: "ESL 계산", onClick: () => act.run(() => submitJob(c, "ESL_SOLVE")), disabledReason: blockReason(allowed, c, 3, prereq), busy: act.busy }}
    >
      {content}
    </StageFrame>
  );
}
