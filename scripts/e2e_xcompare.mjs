#!/usr/bin/env node
// 실서버 라이브러리 비교 화면 E2E(계약 esl_library_xcompare_jig.md §12 V-0254-43): 코어 파이프라인으로 만든 실제 Case 3개
// (같은 모델 v001 두 씬 + 다른 메시 v002, 모두 지그 스프링 결과 있음)를 라이브러리에 등록하고, uvicorn + 실제 워커로 종합분석을 돌린 뒤
// 빌드된 프런트에서 기본 출처(지그 스프링) · 요약 문장 · 행렬 값 · 출처/지표 토글 · 쌍 그림 · 보고서 문장이 **분석 폴더 파일과 같은지** 본다.
// 화면 값은 모두 xcompare*.json 에서 다시 계산해 비교하고, 목·고정 자료는 쓰지 않는다.
//
// 사용: node scripts/e2e_xcompare.mjs [스크린샷 폴더]   (먼저 cd frontend && npm run build)
// env: PG_BIN, PYTHON, PLAYWRIGHT_BROWSERS_PATH(기본 /opt/pw-browsers), PLAYWRIGHT_MODULE, ESL_E2E_KEEP=1
import { spawn, spawnSync, execSync } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DIST = path.join(REPO, "frontend", "dist");
const PY = process.env.PYTHON || "python3";
const PYPATH = ["packages/beadgraph/src", "backend", "worker", ""].map((d) => path.join(REPO, d)).join(path.delimiter);
const SHOTS = path.resolve(process.argv.slice(2).find((a) => !a.startsWith("--")) || path.join(REPO, "work", "ui_xcompare"));
process.env.PLAYWRIGHT_BROWSERS_PATH ||= "/opt/pw-browsers";

const procs = [];
let tmp = null;
let pg = null;
const t0 = Date.now();
const log = (...a) => console.log(`[e2e-xc ${((Date.now() - t0) / 1000).toFixed(1)}s]`, ...a);

function loadPlaywright() {
  const require = createRequire(import.meta.url);
  const cands = [process.env.PLAYWRIGHT_MODULE, "playwright"].filter(Boolean);
  try {
    cands.push(path.join(execSync("npm root -g").toString().trim(), "playwright"));
  } catch {
    /* 무시 */
  }
  for (const c of cands) {
    try {
      return require(c);
    } catch {
      /* 다음 */
    }
  }
  throw new Error("playwright 모듈을 찾을 수 없습니다(PLAYWRIGHT_MODULE 로 지정)");
}

const freePort = () =>
  new Promise((res, rej) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => {
      const p = s.address().port;
      s.close(() => res(p));
    });
    s.on("error", rej);
  });

const isRoot = typeof process.getuid === "function" && process.getuid() === 0;
function asPg(argv) {
  const cmd = isRoot ? ["runuser", "-u", "postgres", "--", ...argv] : argv;
  const r = spawnSync(cmd[0], cmd.slice(1), { encoding: "utf8" });
  if (r.status !== 0) throw new Error(`실패: ${argv.join(" ")}\n${r.stdout}\n${r.stderr}`);
}

function pgBin() {
  if (process.env.PG_BIN) return process.env.PG_BIN;
  const base = "/usr/lib/postgresql";
  const vers = fs.existsSync(base) ? fs.readdirSync(base).sort((a, b) => Number(b) - Number(a)) : [];
  for (const v of vers) if (fs.existsSync(path.join(base, v, "bin", "initdb"))) return path.join(base, v, "bin");
  throw new Error("PostgreSQL(initdb)을 찾을 수 없습니다: PG_BIN 지정");
}

function startProc(name, cmd, argv, env) {
  const out = fs.openSync(path.join(tmp, `${name}.log`), "a");
  const p = spawn(cmd, argv, { cwd: REPO, env: { ...process.env, ...env }, stdio: ["ignore", out, out] });
  p.on("exit", (code, sig) => {
    if (!p.__stopping) log(`${name} 종료 code=${code} sig=${sig}`);
  });
  procs.push({ name, p });
  return p;
}

async function waitHttp(url, ms = 30000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try {
      const r = await fetch(url);
      if (r.status < 500) return;
    } catch {
      /* 대기 */
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`응답 없음: ${url}`);
}

function startFront(port, apiPort) {
  const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".json": "application/json" };
  const srv = http.createServer((req, res) => {
    const u = new URL(req.url, "http://x");
    if (u.pathname.startsWith("/esl/api/") || u.pathname === "/esl/api") {
      const pr = http.request({ host: "127.0.0.1", port: apiPort, path: req.url, method: req.method, headers: req.headers }, (r2) => {
        res.writeHead(r2.statusCode, r2.headers);
        r2.pipe(res);
      });
      pr.on("error", () => {
        res.writeHead(502);
        res.end("bad gateway");
      });
      req.pipe(pr);
      return;
    }
    if (!u.pathname.startsWith("/esl/")) {
      res.writeHead(302, { Location: "/esl/" });
      res.end();
      return;
    }
    const rel = decodeURIComponent(u.pathname.slice("/esl/".length));
    let f = path.resolve(DIST, rel);
    if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) f = path.join(DIST, "index.html");
    res.writeHead(200, { "Content-Type": types[path.extname(f)] ?? "application/octet-stream" });
    fs.createReadStream(f).pipe(res);
  });
  return new Promise((r) => srv.listen(port, "127.0.0.1", () => r(srv)));
}

/** 실제 Case 3개(코어 extract → tstar → esl → validate) + 플랫폼 설정 + DB + 라이브러리 등록(플랫폼 등록 함수와 같은 경로) */
function setup(dbUrl) {
  const code = `
import json, os, sys, uuid, yaml
R = ${JSON.stringify(REPO)}
sys.path[:0] = [os.path.join(R, "backend", "tests"), os.path.join(R, "tests", "library"), os.path.join(R, "tests", "pipeline")]
from test_xcompare_jig_real import SPECS, _case
tmp = ${JSON.stringify(tmp)}
root = os.path.join(tmp, "esl_root"); inputs = os.path.join(tmp, "inputs"); lib_root = os.path.join(root, "_library")
os.makedirs(lib_root); os.makedirs(inputs)
real = [_case(inputs, k, *sp) for k, sp in enumerate(SPECS)]
d = yaml.safe_load(open(os.path.join(R, "config", "esl_platform.example.yaml"), encoding="utf-8"))
d["profile"] = "dev"
d["auth"]["mode"] = "dev_static"
d["library"]["config_path"] = os.path.join(R, "config", "library.example.yaml")
d["storage"] = {"esl_root": root, "input_roots": [inputs], "spdm_roots": []}
d["worker"].update({"heartbeat_interval_s": 1, "lease_ttl_s": 10, "claim_interval_s": 0.5, "cancel_check_interval_s": 0.5,
                    "state_dir": os.path.join(tmp, "state")})
d["ui"]["poll_job_ms"] = 1000
d["core"] = {"settings": yaml.safe_load(open(os.path.join(R, "config", "esl.example.yaml"), encoding="utf-8"))}
p = os.path.join(tmp, "esl_platform.yaml")
yaml.safe_dump(d, open(p, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
from alembic import command
from alembic.config import Config
cfg = Config(os.path.join(R, "alembic.ini")); cfg.attributes["url"] = ${JSON.stringify(dbUrl)}
command.upgrade(cfg, "head")
from sqlalchemy import create_engine, insert, select, update
from esl_platform.api.services import library as svc
from esl_platform.core.config import load_config_dict
from esl_platform.core.db.tables import cases, library_entries, validations
from esl_worker import core_adapter
from p2_support import seed_entry, seed_run
lc = load_config_dict(d, environ={}); assert lc.ok, lc.errors()
lib_cfg = yaml.safe_load(open(d["library"]["config_path"], encoding="utf-8"))
eng = create_engine(${JSON.stringify(dbUrl)})
class By: user_id = "u-power"; display_name = "파워"
out = {"config": p, "esl_root": root, "entries": [], "versions": [sp[0] for sp in SPECS]}
for k, (c, sp) in enumerate(zip(real, SPECS)):
    cid = str(uuid.uuid4())
    with eng.begin() as conn:
        conn.execute(insert(cases).values(id=cid, project_id="p-1", folder_name=f"case{k}", title=f"{sp[0]} {sp[5]}", rad_path=c["c"]["rad"],
                     results_dir=inputs, input_fingerprint={}, part_title="CHASSIS", created_by="u-power", created_by_name="파워"))
    r = seed_run(eng, cid)
    eid = seed_entry(eng, cid, r["run_id"])
    meta = core_adapter.build_library_entry(c["out"], None, lib_root, eid, lib_cfg, registered_by="파워")
    assert meta["quality"]["verdict"] in ("PASS", "WARN"), meta["quality"]
    with eng.begin() as conn:
        val = dict(conn.execute(select(validations).where(validations.c.id == r["validation_id"])).mappings().one())
        row = svc._row_from_meta(meta, val, None, By)
        row["quality"] = {**row["quality"], "scheme": "disp_primary/1", "status": "PASS"}
        conn.execute(update(library_entries).where(library_entries.c.id == eid).values(**row))
    out["entries"].append(eid)
print(json.dumps(out))
`;
  const r = spawnSync(PY, ["-c", code], { cwd: REPO, encoding: "utf8", maxBuffer: 1 << 26, env: { ...process.env, PYTHONPATH: PYPATH } });
  if (r.status !== 0) throw new Error(`설정·Case 생성 실패\n${r.stdout.slice(-3000)}\n${r.stderr.slice(-5000)}`);
  return JSON.parse(r.stdout.trim().split("\n").pop());
}

async function cleanup() {
  for (const { p } of procs.reverse()) {
    p.__stopping = true;
    try {
      p.kill("SIGTERM");
    } catch {
      /* 무시 */
    }
  }
  await new Promise((r) => setTimeout(r, 500));
  for (const { p } of procs) {
    try {
      p.kill("SIGKILL");
    } catch {
      /* 무시 */
    }
  }
  if (pg) {
    try {
      asPg([path.join(pg.bin, "pg_ctl"), "-D", pg.data, "-m", "immediate", "stop"]);
    } catch {
      /* 무시 */
    }
  }
  if (tmp && process.env.ESL_E2E_KEEP !== "1") fs.rmSync(tmp, { recursive: true, force: true });
}

const check = (ok, msg) => {
  if (!ok) throw new Error(`검사 실패: ${msg}`);
  log("확인", msg);
};
const same = (a, b, msg) => {
  if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`검사 실패: ${msg}\n  화면 ${JSON.stringify(a)}\n  파일 ${JSON.stringify(b)}`);
  log("확인", msg);
};
const readJson = (f) => JSON.parse(fs.readFileSync(f, "utf8"));
/** 화면 표시 규칙(계약 §7.4): 1 % 미만 "<1%", 그 밖 부호 + 정수 % */
const pct = (rel) => {
  const p = rel * 100;
  return Math.abs(p) < 1 ? "<1%" : `${p < 0 ? "−" : "+"}${Math.round(Math.abs(p))}%`;
};

// ---------------------------------------------------------------------------------------------- 시나리오
async function scenario(browser, base, seed) {
  fs.mkdirSync(SHOTS, { recursive: true });
  const ctx = await browser.newContext({ viewport: { width: 2560, height: 1440 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  await page.goto(`${base}/esl/p/p-1/library`);
  await page.getByRole("table", { name: "라이브러리 항목" }).waitFor({ timeout: 20000 });

  // 1) 종합분석 요청 → 실제 워커가 계산
  const made = await page.evaluate(async (ids) => {
    const r = await fetch("/esl/api/library/analyses", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ESL-Request": "1" },
      body: JSON.stringify({ project_id: "p-1", title: "V-0254-43", filters: { entry_ids: ids }, options: { n_representative: 2 } }),
    });
    return { status: r.status, body: await r.json() };
  }, seed.entries);
  check(made.status === 201, `종합분석 생성 201 ${made.status === 201 ? "" : JSON.stringify(made.body)}`);
  const id = made.body.id;
  let a = null;
  for (let i = 0; i < 600; i++) {
    a = await page.evaluate(async (x) => (await fetch(`/esl/api/library/analyses/${x}`)).json(), id);
    if (/FAILED|CANCEL|INTERRUPT/.test(a.job?.state ?? "")) throw new Error(`분석 실패: ${JSON.stringify(a.job)}`);
    if (a.job?.state === "SUCCEEDED") break;
    await page.waitForTimeout(500);
  }
  check(a.job?.state === "SUCCEEDED", "워커 종합분석 완료");
  const dir = a.folder_path;
  const idx = readJson(path.join(dir, "xcompare_sources.json"));
  const docs = Object.fromEntries(idx.items.map((it) => [it.key, readJson(path.join(dir, it.file))]));
  const jig = docs.jig_spring;
  const full = docs.full;
  same(idx.items.map((it) => [it.key, it.status]), [["jig_spring", "ok"], ["full", "ok"]], "색인: 지그 스프링·전 노드 둘 다 계산됨");
  check(jig.designs.length === 2 && jig.loads.length === 3, "하중 3 × 설계안 2(v001 · v002)");
  check(jig.cells.length === 6 && jig.cells.every((c) => !c.skipped && c.C > 0), "지그 스프링 칸 6개가 모두 채워짐");
  check(jig.cells.filter((c) => c.relation === "cross").length === 3, "다른 메시(cross) 칸 3개");
  check(jig.cells.some((c) => c.C !== full.cells.find((f) => f.load === c.load && f.design === c.design).C), "출처마다 다른 값(실제 계산)");

  // 2) 화면 = 파일
  await page.goto(`${base}/esl/p/p-1/library/analyses/${id}`);
  const matrix = page.getByTestId("xc-matrix");
  await matrix.waitFor({ timeout: 20000 });
  const srcBtn = (k) => page.locator(`[data-testid="xc-src-toggle"] [data-src="${k}"]`);
  const pressed = (k) => page.locator(`[data-testid="xc-src-toggle"] [data-src="${k}"][aria-pressed="true"]`);
  const cellText = async () =>
    Object.fromEntries(
      await matrix.getByTestId("xc-cell").evaluateAll((els) => els.map((e) => [e.dataset.cell, [e.querySelector(".xc-pct").textContent, Number(e.querySelector(".xc-val").textContent)]])),
    );
  // 비율(부호·%)과 값(유효숫자 4자리)을 함께 본다 — 비율은 두 출처가 모두 "<1%" 일 수 있어 값이 출처를 가른다
  const wantCells = (doc, rel, val) => Object.fromEntries(doc.loads.flatMap((l) => doc.designs.map((d) => {
    const c = doc.cells.find((x) => x.load === l.id && x.design === d.id);
    return [`${l.id}:${d.id}`, [d.id === doc.base_design ? "기준" : pct(c[rel]), Number(c[val].toPrecision(4))]];
  })));
  const sentences = () => page.getByTestId("xc-sentence").allTextContents();
  const show = async (doc, name) => {
    same(await sentences(), doc.summary.sentences.map((s) => s.text), `${name}: 요약 문장 = 파일`);
    same(await cellText(), wantCells(doc, "rel_C", "C"), `${name}: 행렬(강성 C) = 파일`);
  };
  same(await page.locator('[data-testid="xc-src-toggle"] button').allTextContents(), idx.items.map((i) => i.label), "출처 토글 글자 = 색인");
  check((await pressed("jig_spring").count()) === 1 && idx.effective === "jig_spring", "처음 화면 = 지그 스프링");
  await show(jig, "지그 스프링");
  await page.getByTestId("xc-fig-disp").nth(1).waitFor();
  await page.screenshot({ path: path.join(SHOTS, "xcompare_jig_spring.png") });

  // 3) 지표 토글
  await page.getByRole("button", { name: "변형 umax" }).click();
  await page.locator('[data-testid="xc-matrix"][data-metric="u"]').waitFor();
  same(await cellText(), wantCells(jig, "rel_u", "umax"), "지그 스프링: 행렬(변형 umax) = 파일");
  await page.getByRole("button", { name: "강성 C" }).click();

  // 4) 출처 토글 → 요약·행렬·그림이 함께 바뀜
  const figs = async () => page.getByTestId("xc-legend-disp").getAttribute("data-range");
  const rJig = await figs();
  await srcBtn("full").click();
  await pressed("full").waitFor();
  await show(full, "전 노드");
  await page.waitForFunction((r) => {
    const e = document.querySelector('[data-testid="xc-legend-disp"]');
    return e && e.getAttribute("data-range") !== r;
  }, rJig);
  check(true, "쌍 그림 범례 범위가 출처를 따라 바뀜");
  if (!full.summary.sentences.some((s) => s.id === "S-SRC")) same(await page.getByTestId("xc-src-note").textContent(), idx.sentence.text, "전 노드: 출처 일치 문장 = 색인");
  await page.screenshot({ path: path.join(SHOTS, "xcompare_full.png") });
  await srcBtn("jig_spring").click();
  await pressed("jig_spring").waitFor();
  await show(jig, "다시 지그 스프링");

  // 5) 그림 전환: 같은 하중의 두 설계안 칸 → 그 쌍의 그림·MAC
  const pair = page.getByTestId("xc-pair");
  const [l0, l1] = jig.loads.map((l) => l.id);
  const ds = jig.designs.map((d) => d.id);
  for (const L of [l0, l1]) {
    const want = ds.map((d) => `${L}:${d}`);
const cur = ((await pair.getAttribute("data-cells")) ?? "").split(",").filter(Boolean);
    for (const k of [...cur, ...want]) await matrix.locator(`[data-cell="${k}"]`).click(); // 고른 칸을 다시 누르면 해제
    const have = ((await pair.getAttribute("data-cells")) ?? "").split(",").sort();
    same(have, [...want].sort(), `칸 2개 고르기(${jig.loads.find((l) => l.id === L).label})`);
    const mac = jig.pairs_design.find((p) => p.load === L && ds.includes(p.a) && ds.includes(p.b)).mac;
    same(await page.getByTestId("xc-v-mac").textContent(), mac.toFixed(2), "쌍 MAC = 파일");
    const keys = (await pair.getAttribute("data-cells")).split(",");
    const titles = keys.map((k) => jig.cells.find((c) => `${c.load}:${c.design}` === k).label);
    for (const kind of ["load", "disp"]) {
      const f = page.getByTestId(`xc-fig-${kind}`);
      await f.nth(1).waitFor();
      check((await f.count()) === 2, `${kind === "load" ? "하중" : "변형"} 그림 2장`);
      for (const i of [0, 1]) same(await f.nth(i).locator("figcaption").textContent(), `${kind === "load" ? "하중" : "변형"} · ${titles[i]}`, "그림 제목 = 고른 칸");
    }
  }
  await page.screenshot({ path: path.join(SHOTS, "xcompare_pair.png") });

  // 6) 보고서 문장 = 파일
  const rep = await ctx.newPage();
  const res = await rep.goto(`${base}/esl/api/library/analyses/${id}/report`);
  check(res.status() === 200, "보고서 200");
  const txt = (await rep.locator("body").innerText()).replace(/\s+/g, " ");
  const miss = jig.summary.sentences.map((s) => s.text).filter((t) => !txt.includes(t.replace(/\s+/g, " ")));
  same(miss, [], `보고서에 요약 문장 ${jig.summary.sentences.length}개가 모두 있음`);
  await rep.close();
  if (errors.length) throw new Error("브라우저 오류:\n" + errors.join("\n"));
  await ctx.close();
}

async function main() {
  if (!fs.existsSync(path.join(DIST, "index.html"))) throw new Error("frontend/dist 가 없습니다 — cd frontend && npm run build");
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "esl-e2e-xc-"));
  const bin = pgBin();
  const pgDir = path.join(tmp, "pg");
  fs.mkdirSync(pgDir);
  if (isRoot) {
    fs.chmodSync(tmp, 0o755);
    execSync(`chown postgres ${JSON.stringify(pgDir)}`);
    fs.chmodSync(pgDir, 0o700);
  }
  const pgPort = await freePort();
  pg = { bin, data: path.join(pgDir, "data") };
  asPg([path.join(bin, "initdb"), "-D", pg.data, "-A", "trust", "-U", "postgres", "-E", "UTF8", "--no-sync"]);
  asPg([path.join(bin, "pg_ctl"), "-D", pg.data, "-l", path.join(pgDir, "log"), "-w", "-o", `-p ${pgPort} -k ${pgDir} -c listen_addresses=127.0.0.1 -c fsync=off`, "start"]);
  const dbUrl = `postgresql+psycopg://postgres@127.0.0.1:${pgPort}/postgres`;
  log("실제 Case 3개 계산");
  const seed = setup(dbUrl);
  log("라이브러리 등록 끝", seed.entries.length);
  const env = { ESL_PLATFORM_CONFIG: seed.config, ESL_DATABASE_URL: dbUrl, ESL_BIND_HOST: "127.0.0.1", PYTHONPATH: PYPATH };
  const apiPort = await freePort();
  startProc("uvicorn", PY, ["-m", "uvicorn", "esl_platform.api.main:app", "--host", "127.0.0.1", "--port", String(apiPort)], env);
  startProc("worker", PY, ["-m", "esl_worker"], env);
  await waitHttp(`http://127.0.0.1:${apiPort}/esl/api/health`);
  const frontPort = await freePort();
  const front = await startFront(frontPort, apiPort);
  const base = `http://127.0.0.1:${frontPort}`;
  const { chromium } = loadPlaywright();
  const browser = await chromium.launch();
  try {
    await scenario(browser, base, seed);
    log("E2E 성공", "스크린샷:", SHOTS);
  } finally {
    await browser.close();
    front.close();
  }
}

main()
  .then(async () => {
    await cleanup();
    process.exit(0);
  })
  .catch(async (e) => {
    console.error("E2E 실패:", e?.stack ?? e);
    for (const n of ["uvicorn", "worker"]) {
      const f = tmp && path.join(tmp, `${n}.log`);
      if (f && fs.existsSync(f)) console.error(`---- ${n}.log (끝 40줄)\n` + fs.readFileSync(f, "utf8").split("\n").slice(-40).join("\n"));
    }
    await cleanup();
    process.exit(1);
  });
