"""§7.1 예시 fixture 를 실제 코어 산출물로 다시 만든다(B1·F1 시험용 — 하중 3 × 설계안 2, 시각 고정).

    PYTHONPATH=.:packages/beadgraph/src python tests/library/fixtures/xcompare/make_fixture.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))       # tests/library (xc_synth·synth_lib)

import xc_synth as xs  # noqa: E402
from esl.library import _util as U  # noqa: E402
from esl.library import analysis as an  # noqa: E402
from esl.library import xcompare as xc  # noqa: E402


def main():
    es = [xs.entry("E20261201A", "v001", 2, ("A", "B", 0.1), 1.0, orient="3"),
          xs.entry("E20261201B", "v001", 5, ("B", "A", 0.3), 0.6, drop="Face", orient="1", verdict="CONDITIONAL"),
          xs.entry("E20261202C", "v002", 2, ("A", "B", 0.15), 0.95, nx=30, ny=20, thk=2.8, orient="3")]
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
    print([s["code"] for s in doc["summary"]["sentences"]])


if __name__ == "__main__":
    main()
