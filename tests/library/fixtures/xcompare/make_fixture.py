"""§7.1 예시 fixture 를 실제 코어 산출물로 다시 만든다(B1·F1 시험용 — 하중 3 × 설계안 2, 시각 고정).

    PYTHONPATH=.:packages/beadgraph/src python tests/library/fixtures/xcompare/make_fixture.py

프런트 목(frontend/src/mock/fixtures/)에도 같은 바이트로 복사한다: xcompare.json · xcompare_fields.json(모든 칸 fields —
목 서버가 요청 칸만 골라 range 를 코어와 같은 규칙으로 다시 셈). 프런트 시험 V-0253-30 이 두 곳 바이트 같음을 확인.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))       # tests/library (xc_synth·synth_lib)

import xc_synth as xs  # noqa: E402
from esl.library import _util as U  # noqa: E402
from esl.library import analysis as an  # noqa: E402
from esl.library import xcompare as xc  # noqa: E402


def main():
    es = [xs.entry("E20261201A", "v001", 2, ("A", "B", 0.1), 1.0, orient="146"),
          xs.entry("E20261201B", "v001", 5, ("B", "A", 0.3), 0.6, drop="Face", orient="3", verdict="CONDITIONAL"),
          xs.entry("E20261202C", "v002", 2, ("A", "B", 0.15), 0.95, nx=30, ny=20, thk=2.8, orient="146")]
    res, _ = an.run(es, None, {"n_representative": 2})
    doc, arr = xc.run(es, None, {"thresholds": None, "analysis": res}, xs.env())
    doc["created_at"] = "2026-12-15T00:00:00Z"
    doc["stats"]["seconds"] = 212.4
    U.write_json(os.path.join(HERE, "xcompare.json"), doc)
    xc._save_npz(os.path.join(HERE, "xcompare.npz"), arr)
    first = doc["cells"][0]
    other = next(c for c in doc["cells"] if c["load"] == first["load"] and c["design"] != first["design"])
    U.write_json(os.path.join(HERE, "fields_example.json"),
                 xc.fields(doc, arr, [(first["load"], first["design"]), (other["load"], other["design"])]))
    allc = [(c["load"], c["design"]) for c in doc["cells"] if not c.get("skipped")]
    U.write_json(os.path.join(HERE, "xcompare_fields.json"), xc.fields(doc, arr, allc, max_cells=len(allc)))
    mock = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE)))), "frontend", "src", "mock",
                        "fixtures")
    os.makedirs(mock, exist_ok=True)
    for n in ("xcompare.json", "xcompare_fields.json"):
        shutil.copyfile(os.path.join(HERE, n), os.path.join(mock, n))
    print([s["code"] for s in doc["summary"]["sentences"]])


if __name__ == "__main__":
    main()
