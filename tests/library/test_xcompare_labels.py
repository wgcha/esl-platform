"""v0.25.3 통합 — 표시 이름(하중·설계안 라벨) 짧게 · 매핑 보존 오차 S-TRUST · 한 설계안에 묶인 버전 한계 · "가장 불리한 하중" 정의 구분.

V-0253-38 라벨 규칙(코어가 만들고 문장·행렬·그림 제목·보고서가 같은 라벨), V-0253-39 S-TRUST 매핑 보존 오차(mapping_cons_warn),
V-0253-40 한계 문장(두께만 다른 버전이 한 설계안으로 묶임), V-0253-41 BEST·WORST_LOAD 의 최악 하중 정의가 문장 안에서 구분됨.
"""
import json
import os
import types

from esl.io import messages as mio
from esl.library import compare as cmp
from esl.library import narrate as nr
from esl.library import report_analysis as ra
from esl.library import xcompare as xc

from test_narrate import MSG, TH, codes, mk

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "fixtures", "xcompare")


def _e(eid, version, scene, drop="Corner", orient="146", product="55X", mesh=None, scenario="free", seq=1):
    return types.SimpleNamespace(entry_id=eid, raw=None, meta={
        "mesh_sha256": mesh or f"m-{version}", "model": {"product": product, "version": version},
        "scene": {"scenario": scenario, "seq": seq, "drop_type": drop, "drop_class": drop, "scene": scene,
                  "orient": orient}})


def _d(version, product="55X", mesh=None):
    return {"version": version, "product": product, "mesh_sha256": mesh or f"m-{version}"}


# ---------------------------------------------------------------- V-0253-38 라벨
def test_v38_design_label_version_only_unless_models_differ():
    assert xc.design_labels([_d("v072"), _d("v073")], MSG) == ["v072", "v073"]
    assert xc.design_labels([_d("v072", "55X"), _d("v010", "65Y")], MSG) == [
        MSG["DESIGN_LABEL_MODEL"].format(product="55X", version="v072"),
        MSG["DESIGN_LABEL_MODEL"].format(product="65Y", version="v010")]
    dup = xc.design_labels([_d("v072", mesh="aaaaaa11"), _d("v072", mesh="bbbbbb22")], MSG)   # 같은 버전·다른 메시
    assert dup == [MSG["LABEL_SRC"].format(label="v072", src="aaaaaa"), MSG["LABEL_SRC"].format(label="v072", src="bbbbbb")]


def test_v38_load_label_scene_only_and_source_on_duplicates():
    a, b, c = _e("E1", "v072", 3), _e("E2", "v073", 3), _e("E3", "v072", 5, drop="Edge", orient="34")
    ds = [{"mesh_sha256": "m-v072", "label": "v072", "product": "55X"},
          {"mesh_sha256": "m-v073", "label": "v073", "product": "55X"}]
    labs = xc.load_labels([a, b, c], ds, MSG)
    one = MSG["LOAD_LABEL_ORIENT"].format(drop=MSG["DROP_Corner"], scene=3, orient="146")
    assert labs == [MSG["LABEL_SRC"].format(label=one, src="v072"), MSG["LABEL_SRC"].format(label=one, src="v073"),
                    MSG["LOAD_LABEL_ORIENT"].format(drop=MSG["DROP_Edge"], scene=5, orient="34")]
    assert "55X" not in "".join(labs)                                   # 하중 라벨에 모델 이름 없음
    assert labs[2] == "모서리 S5 · 34" and labs[0] == "꼭지점 S3 · 146 (v072)"     # 사용자 예시 꼴(자원 기본 문구)
    # 같은 버전·같은 씬 라벨(시나리오만 다름) = 기존 compare.scene_label 로 구분
    d1, d2 = _e("E4", "v072", 3, scenario="free"), _e("E5", "v072", 3, scenario="rot", seq=2)
    l2 = xc.load_labels([d1, d2], ds, MSG)
    assert len(set(l2)) == 2 and l2[0] == MSG["LABEL_SRC"].format(label=cmp.scene_label(d1.meta), src="v072")
    # orient 없으면 LOAD_LABEL
    assert xc.load_label({"scene": {"drop_class": "Face", "scene": 1}}, MSG) == "면 S1"


def test_v38_fixture_labels_same_everywhere():
    """실제 코어 산출물: 문장·own·보고서가 문서 라벨을 그대로 쓴다(설계안 이름이 하중 라벨에 섞이지 않음)."""
    doc = json.load(open(os.path.join(FX, "xcompare.json"), encoding="utf-8"))
    dl = [d["label"] for d in doc["designs"]]
    assert dl == [d["version"] for d in doc["designs"]]                # 모델 1개 → 버전만
    ll = [x["label"] for x in doc["loads"]]
    for x in doc["loads"]:
        own_d = next(d for d in doc["designs"] if d["id"] == x["design"])
        assert x["label"].count(own_d["label"]) <= 1 and own_d["product"] not in x["label"]
    text = " ".join(s["text"] for s in doc["summary"]["sentences"])
    assert any(lab in text for lab in ll) and any(lab in text for lab in dl)
    assert doc["own"][0]["label"] in ll[0] and "(" not in doc["own"][0]["label"]    # 낙하 그대로 행 = 씬 라벨만
    import numpy as np
    with np.load(os.path.join(FX, "xcompare.npz"), allow_pickle=False) as z:
        arr = {k: z[k] for k in z.files}
    html = ra._xc_sections(doc, arr) if hasattr(ra, "_xc_sections") else None
    if html is not None:
        for lab in ll + dl:
            assert lab.replace("&", "&amp;") in html


# ---------------------------------------------------------------- V-0253-39 S-TRUST 매핑 보존 오차
def test_v39_mapping_conservation_warn():
    lrecs = [{"id": "L1"}, {"id": "L2"}, {"id": "L3"}]
    an = {"cases": [{"entry_id": "L1", "mapping": {"conservation_rel_max": 5e-3}},
                    {"entry_id": "L2", "mapping": {"conservation_rel_max": 1e-9}},
                    {"entry_id": "L3", "mapping": None}]}
    th = xc.thresholds_of(None)
    w = xc._mapping_warnings(lrecs, an, th)
    assert [x["load"] for x in w] == ["L1"] and w[0]["code"] == "MAPPING_CONSERVATION"
    assert xc._mapping_warnings(lrecs, an, {**th, "mapping_cons_warn": 1e-2}) == []
    doc = mk({("L1", "D1"): (10, 1), ("L1", "D2"): (10, 1)}, warnings=w)
    cs, r = codes(doc)
    assert "TRUST_TRANSFER" in cs
    s = next(x for x in r["sentences"] if x["code"] == "TRUST_TRANSFER")
    assert "하중 L1" in s["text"]
    assert "TRUST_TRANSFER" not in codes(mk({("L1", "D1"): (10, 1), ("L1", "D2"): (10, 1)}))[0]


# ---------------------------------------------------------------- V-0253-40 한 설계안에 묶인 버전(두께만 다름)
def test_v40_limit_mentions_merged_versions():
    doc = mk({("L1", "D1"): (10, 1), ("L1", "D2"): (10, 1)})
    _, r = codes(doc)
    assert r["limit"]["text"] == MSG["LIMIT_FULL"]                      # 일반 한계(두께·재료만 다른 버전은 묶임)
    doc["designs"][0]["versions"] = ["v072", "v073"]
    _, r = codes(doc)
    assert r["limit"]["text"] == MSG["LIMIT_FULL"] + nr.fill(
        MSG, "ADD_LIMIT_MERGED", design="모델 D1", versions=MSG["LIST_SEP"].join(["v072", "v073"]))
    assert r["limit"]["text"].endswith("모델 D1에 v072, v073이 함께 묶였습니다.")     # 조사 = 끝 글자(3 → 삼)


# ---------------------------------------------------------------- V-0253-41 최악 하중 정의 구분
def test_v41_worst_definitions_distinct_in_text():
    """BEST·WORSE·DESIGN_MODE_CHANGED 의 하중 = 컴플라이언스 최대, WORST_LOAD = 최대 변위 최대 — 문장이 어느 쪽인지 말한다."""
    doc = json.load(open(os.path.join(FX, "xcompare.json"), encoding="utf-8"))
    r = nr.build(doc, MSG, {**TH, "length_unit": "mm"})
    by = {s["code"]: s["text"] for s in r["sentences"]}
    base = next(c for c in doc["cols"] if c["design"] == doc["base_design"])
    assert base["worst_load"] != base["worst_load_u"]                  # fixture 는 두 정의가 다른 하중
    lab = {x["id"]: x["label"] for x in doc["loads"]}
    assert "컴플라이언스가 가장 큰 하중" + nr.fill(MSG, "PAREN_ALT", x=lab[base["worst_load"]]) in by["BEST"]
    assert by["WORST_LOAD"].startswith("최대 변위가 가장 큰 하중은 " + lab[base["worst_load_u"]])
    for code in ("BEST", "WORSE", "DESIGN_MODE_CHANGED", "DESIGN_SAME", "C_U_SPLIT_WORST"):
        assert "컴플라이언스가 가장 큰 하중" in MSG[code], code
    for code in ("DESIGN_SAME", "BEST", "WORSE", "C_U_SPLIT_WORST"):          # d_u 쪽 정의도 문장에(모든 하중 중 최대 변위)
        assert "모든 하중 중 최대 변위" in MSG[code], code
    # 정의 없는 "가장 불리한 하중" 은 어느 문구에도 없음(DESIGN_SAME 포함 — Verifier Minor 2)
    assert not [c for c, t in MSG.items() if "가장 불리한 하중" in t]
    assert mio.messages(nr.MESSAGES_PATH) == MSG
