"""V-0254-21 골든(계약 esl_library_xcompare_jig.md §10·§12.2 — d3cc5d9f(v0.25.3) 코드로 기록, 다시 기록 금지).

합성 세계(xc_synth — 하중 4 × 설계안 2, 하중 라벨 끝이 로마자 낱말 "Top"·"Corner" 인 씬 포함 — N1 조사 차이가 보이게)의 전 노드
``xcompare.json``(created_at·stats.seconds 제외 — 정규 JSON) + ``xcompare.npz`` 배열 sha256.
기록: ESL_GOLDEN_RECORD=1 python tests/library/golden/v0253_xc_digest.py (d3cc5d9f 코드에서만 — git archive 로 푼 트리).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
GOLDEN = os.path.join(HERE, "v0253_xc_digest.json")


def world():
    import xc_synth as xs
    from esl.library import analysis as an
    es = [xs.entry("G1", "v001", 2, ("A", "B", 0.1), 1.0, orient="Top"),
          xs.entry("G2", "v001", 5, ("B", "A", 0.3), 0.6, drop="Face", orient="Corner"),
          xs.entry("G3", "v002", 2, ("A", "B", 0.15), 0.95, nx=30, ny=20, thk=2.8, orient="Top"),
          xs.entry("G4", "v002", 3, ("B", "B", 0.0), 1.3, nx=30, ny=20, thk=2.8, drop="Edge", orient="Rear")]
    res, _ = an.run(es, None, {"n_representative": 2})
    return es, res, xs.env()


def compute() -> dict:
    import numpy as np

    from esl.library import _util as U
    from esl.library import xcompare as xc
    es, res, env = world()
    doc, arr = xc.run(es, None, {"thresholds": None, "analysis": res}, env)
    doc = json.loads(json.dumps(U.jsonable(doc), ensure_ascii=False))
    doc.pop("created_at")
    doc["stats"].pop("seconds")
    h = {}
    for k in sorted(arr):
        a = np.ascontiguousarray(arr[k])
        h[k] = hashlib.sha256(f"{a.dtype.str}|{a.shape}|".encode() + a.tobytes()).hexdigest()
    return {"doc": doc, "npz": h}


if __name__ == "__main__":
    if os.environ.get("ESL_GOLDEN_RECORD") != "1":
        raise SystemExit("ESL_GOLDEN_RECORD=1 로만 기록(d3cc5d9f 코드)")
    with open(GOLDEN, "w", encoding="utf-8") as fh:
        json.dump(compute(), fh, ensure_ascii=False, indent=1, sort_keys=True)
    print("recorded", GOLDEN)
