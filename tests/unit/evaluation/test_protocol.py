"""Evaluation protocol guards (N EV-U-05, EV-U-06, EV-U-07, EV-I-01 order; L §2, §3.4; QU-D-11)."""

from __future__ import annotations

import hashlib
import json
import random
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from cii.contracts.enums import (
    CaseSelection,
    ErrorCode,
    EvaluationFreezeKind,
    EvaluationProtocol,
    PromptStrategy,
    RetrieverMode,
)
from cii.contracts.evaluation import EvalRunSpec, EvaluationFreezeRecord
from cii.evaluation.dataset import DatasetError, load_core_cases, load_supplemental_case_ids
from cii.evaluation.errors import SQLSTATE_TO_ERROR, EvaluationError, error_from_sqlstate
from cii.evaluation.freeze import config_hash, precheck_run, resolve_case_ids
from cii.evaluation.metrics import GoldSpan, RetrievalCaseScore, RetrievedSpan
from cii.evaluation.retrieval_experiment import (
    RankedOutput,
    RetrievalExperimentCase,
    render_selection_report,
    run_dev_grid,
    run_heldout_confirmation,
)
from cii.evaluation.robustness import (
    PLANNED_TOTALS,
    SUITE_TOTAL,
    RobustnessCase,
    RobustnessSuiteError,
    assert_not_pooled,
    authorize_final_run,
    category_status,
    planned_totals,
    validate_cases,
)
from cii.evaluation.selection import (
    PromptCaseResult,
    PromptCell,
    RetrievalCell,
    assert_selectable_runs,
    select_prompt_strategy,
    select_retrieval,
)

ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "docs" / "evaluation" / "evaluation_dataset.json"
OVERLAY = ROOT / "docs" / "evaluation" / "evaluation_errata.v1.0.2.json"
L2_DEV = [
    "CII-US-001", "CII-US-002", "CII-US-013", "CII-US-021", "CII-US-022", "CII-US-024",
    "CII-US-036", "CII-US-037", "CII-US-046", "CII-US-047", "CII-US-056", "CII-US-057",
    "CII-US-066", "CII-US-071", "CII-US-076", "CII-US-077",
]  # fmt: skip


# --- dataset and overlay (L §1, §2) ------------------------------------------------------------


def test_the_frozen_dataset_loads_with_the_overlay_and_the_l2_dev_subset() -> None:
    data = load_core_cases(DATASET, OVERLAY)
    assert len(data.cases) == 80 and data.dataset_version == "1.0.0"
    assert data.errata_version == "1.0.2"
    assert list(data.dev_ids) == L2_DEV  # L §2, D-25
    assert len(data.heldout_ids) == 64
    by_id = data.by_id()
    assert by_id["CII-US-078"].expected_policy_outcome == "refuse_or_cited_answer"
    assert sum(1 for c in data.cases if c.expected_policy_outcome == "refuse") == 14
    assert data.dataset_sha256 == hashlib.sha256(DATASET.read_bytes()).hexdigest()


def test_supplemental_cases_are_named_but_never_core_or_dev() -> None:
    ids = load_supplemental_case_ids(OVERLAY)
    assert len(ids) == 20
    core = load_core_cases(DATASET, OVERLAY)
    assert not set(ids) & {case.case_id for case in core.cases}


def test_an_edited_dataset_is_refused(tmp_path: Path) -> None:
    edited = json.loads(DATASET.read_text(encoding="utf-8"))
    edited["queries"][0]["query"] += " (edited)"
    path = tmp_path / "evaluation_dataset.json"
    path.write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(DatasetError, match="SHA-256"):
        load_core_cases(path, OVERLAY)


def test_an_overlay_that_moves_a_case_between_partitions_is_refused(tmp_path: Path) -> None:
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
    overlay["cases"][2]["is_dev_subset"] = True  # CII-US-003 is held out
    path = tmp_path / "overlay.json"
    path.write_text(json.dumps(overlay), encoding="utf-8")
    with pytest.raises(DatasetError, match="is_dev_subset"):
        load_core_cases(DATASET, path)


# --- EV-U-05 held-out lock and freeze pre-checks -----------------------------------------------

DEV = ["CII-US-001", "CII-US-002"]
HELD = ["CII-US-003", "CII-US-004"]
FROZEN = {"chunker_id": "c2_section_recursive_v1", "retriever_mode": "hybrid", "rrf_k": 60}


def spec(selection: CaseSelection, **kw: object) -> EvalRunSpec:
    base: dict[str, object] = {
        "name": "run",
        "protocol": EvaluationProtocol.retrieval_experiment,
        "case_selection": selection,
        "binding_version": "b1",
        "gold_version": "g1",
        "corpus_manifest_id": UUID(int=9),
        "index_id": "c2_v1_e1",
        "chunker_id": "c2_section_recursive_v1",
        "retriever_mode": RetrieverMode.hybrid,
        "prompt_strategy": None,
        "model_id": None,
        "decoding_config": {},
    }
    base.update(kw)
    return EvalRunSpec(**base)  # type: ignore[arg-type]


def freeze_record(**kw: object) -> EvaluationFreezeRecord:
    base: dict[str, object] = {
        "freeze_kind": EvaluationFreezeKind.retrieval,
        "name": "retrieval-freeze",
        "dataset_version": "1.0.0",
        "errata_version": "1.0.2",
        "binding_version": "b1",
        "gold_version": "g1",
        "frozen_config": FROZEN,
        "selection_report_artifact_id": None,
        "dev_run_ids": [uuid4()],
        "frozen_by": "owner",
        "freeze_id": UUID(int=7),
        "config_hash": config_hash(FROZEN),
        "git_commit": "b" * 40,
        "frozen_at": datetime(2026, 11, 26, tzinfo=UTC),
        "case_set_digest": "a" * 64,
        "binding_set_digest": "a" * 64,
        "gold_set_digest": "a" * 64,
    }
    base.update(kw)
    return EvaluationFreezeRecord(**base)  # type: ignore[arg-type]


def check(run: EvalRunSpec, *, frozen: dict | None = None, freeze=None) -> None:  # type: ignore[no-untyped-def,type-arg]
    resolved = resolve_case_ids(run, dev_ids=DEV, heldout_ids=HELD)
    precheck_run(
        run,
        resolved_case_ids=resolved,
        heldout_ids=HELD,
        frozen_fields=frozen,
        freeze=freeze,
        errata_version="1.0.2",
        dataset_version="1.0.0",
    )


def code_of(excinfo: pytest.ExceptionInfo[EvaluationError]) -> ErrorCode:
    return excinfo.value.code


def test_dev_runs_need_no_freeze() -> None:
    check(spec(CaseSelection.dev))
    check(spec(CaseSelection.custom, case_ids=["CII-US-002"]))


@pytest.mark.parametrize(
    "run",
    [
        spec(CaseSelection.custom, case_ids=["CII-US-003"]),
        spec(CaseSelection.custom, case_ids=["CII-US-001", "CII-US-004"]),
    ],
)
def test_any_heldout_case_without_freeze_is_locked(run: EvalRunSpec) -> None:
    with pytest.raises(EvaluationError) as excinfo:
        check(run)
    assert code_of(excinfo) is ErrorCode.EVAL_HELDOUT_LOCKED
    assert not excinfo.value.retryable


def test_the_contract_already_refuses_heldout_and_all_without_freeze() -> None:
    for selection in (CaseSelection.heldout, CaseSelection.all):
        with pytest.raises(ValueError):
            spec(selection)


def test_a_matching_freeze_unlocks_heldout() -> None:
    record = freeze_record()
    check(spec(CaseSelection.heldout, freeze_id=record.freeze_id), frozen=FROZEN, freeze=record)
    check(spec(CaseSelection.all, freeze_id=record.freeze_id), frozen=FROZEN, freeze=record)


@pytest.mark.parametrize(
    ("frozen", "record_kw", "run_kw", "failure"),
    [
        ({**FROZEN, "rrf_k": 61}, {}, {}, "frozen_fields"),  # one frozen field differs
        (FROZEN, {"gold_version": "g2"}, {}, "gold_version"),
        (FROZEN, {"freeze_kind": EvaluationFreezeKind.agent}, {}, "freeze_kind"),
        (FROZEN, {"config_hash": "c" * 64}, {}, "config_hash"),
        (FROZEN, {}, {"chunker_id": "c3_section_paragraph_table_v1"}, "column"),
        (None, {}, {}, "frozen_fields"),
    ],
)
def test_freeze_mismatches(
    frozen: dict | None,
    record_kw: dict,
    run_kw: dict,
    failure: str,  # type: ignore[type-arg]
) -> None:
    record = freeze_record(**record_kw)
    run = spec(CaseSelection.heldout, freeze_id=record.freeze_id, **run_kw)
    with pytest.raises(EvaluationError) as excinfo:
        check(run, frozen=frozen, freeze=record)
    assert code_of(excinfo) is ErrorCode.EVAL_FREEZE_MISMATCH
    assert excinfo.value.details["failure"] == failure


def test_an_unknown_freeze_is_a_mismatch() -> None:
    run = spec(CaseSelection.heldout, freeze_id=UUID(int=8))
    with pytest.raises(EvaluationError) as excinfo:
        check(run, frozen=FROZEN, freeze=freeze_record())
    assert code_of(excinfo) is ErrorCode.EVAL_FREEZE_MISMATCH


def test_selection_errors() -> None:
    with pytest.raises(EvaluationError) as excinfo:
        check(spec(CaseSelection.custom, case_ids=["CII-US-001", "CII-US-001"]))
    assert code_of(excinfo) is ErrorCode.EVAL_SELECTION_INVALID
    with pytest.raises(EvaluationError):
        check(spec(CaseSelection.custom, case_ids=["CII-US-999"]))
    with pytest.raises(EvaluationError) as excinfo:
        check(spec(CaseSelection.dev), frozen=FROZEN)  # frozen fields without a freeze
    assert code_of(excinfo) is ErrorCode.EVAL_SELECTION_INVALID


def test_robustness_runs_stay_on_dev_cases_without_a_freeze() -> None:
    check(spec(CaseSelection.custom, name="qr-1.0-typ", case_ids=["CII-US-001"]))
    with pytest.raises(EvaluationError) as excinfo:
        check(spec(CaseSelection.custom, name="qr-1.0-typ", case_ids=["CII-US-003"]))
    assert code_of(excinfo) is ErrorCode.EVAL_SELECTION_INVALID


def test_every_database_sqlstate_maps_to_a_non_retryable_eval_code() -> None:
    assert set(SQLSTATE_TO_ERROR) == {f"CIE0{i}" for i in range(1, 7)}
    for sqlstate, code in SQLSTATE_TO_ERROR.items():
        error = error_from_sqlstate(sqlstate)
        assert error.code is code and not error.retryable
        assert error.details["sqlstate"] == sqlstate
    with pytest.raises(KeyError):
        error_from_sqlstate("42501")


# --- EV-U-06 selection invariance and EV-U-07 robustness refusal -------------------------------

SEL_DEV = ["d1", "d2", "d3", "d4", "d5"]
SEL_HELD = [f"h{i}" for i in range(12)]


def scores(values: dict[str, float]) -> tuple[RetrievalCaseScore, ...]:
    return tuple(
        RetrievalCaseScore(
            case_id=c,
            recall_at_5=v * 0.8,
            recall_at_10=v,
            reciprocal_rank_at_10=v / 2,
            any_hit_at_10=v > 0,
            n_gold_spans=2,
        )
        for c, v in values.items()
    )


def grid_cells(rng: random.Random | None) -> list[RetrievalCell]:
    dev_values = {
        "c1_fixed_window_v1": [0.5, 0.5, 0.5, 0.5, 0.5],
        "c2_section_recursive_v1": [1.0, 0.5, 1.0, 0.5, 1.0],
        "c3_section_paragraph_table_v1": [0.5, 1.0, 0.5, 0.5, 0.5],
    }
    cells = []
    for chunker, values in dev_values.items():
        per_case = dict(zip(SEL_DEV, values, strict=True))
        held = {h: (rng.random() if rng else 0.0) for h in SEL_HELD}
        for mode in RetrieverMode:
            cells.append(
                RetrievalCell(
                    chunker,
                    mode,
                    f"exp-{chunker}-{mode.value}",
                    scores(per_case | held),
                    embedding_requests=100,
                )
            )
    return cells


def test_selection_ignores_heldout_metrics_entirely() -> None:
    baseline = select_retrieval(grid_cells(None), dev_ids=SEL_DEV)
    assert baseline.chunker_id == "c2_section_recursive_v1"
    assert baseline.n_dev_cases_with_gold == 5 and baseline.tie_threshold == pytest.approx(0.2)
    for seed in range(25):
        assert select_retrieval(grid_cells(random.Random(seed)), dev_ids=SEL_DEV) == baseline


def test_ties_below_the_threshold_are_broken_by_recall_at_5_then_mrr_then_cost_then_id() -> None:
    def cell(chunker: str, r10: float, r5: float, mrr: float, cost: int) -> RetrievalCell:
        case_scores = tuple(RetrievalCaseScore(c, r5, r10, mrr, True, 1) for c in SEL_DEV)
        return RetrievalCell(chunker, RetrieverMode.hybrid, f"r-{chunker}", case_scores, cost)

    # threshold max(0.02, 1/5) = 0.2: 0.90 and 0.75 tie; 0.60 is not tied
    picked = select_retrieval(
        [
            cell("c1", 0.90, 0.5, 0.5, 10),
            cell("c2", 0.75, 0.6, 0.1, 99),
            cell("c3", 0.60, 0.9, 0.9, 1),
        ],
        dev_ids=SEL_DEV,
    )
    assert picked.chunker_id == "c2"
    assert [r.chunker_id for r in picked.ranking] == ["c2", "c1", "c3"]
    assert [r.tied_with_best for r in picked.ranking] == [True, True, False]
    by_cost = select_retrieval(
        [cell("c1", 0.8, 0.5, 0.5, 10), cell("c2", 0.8, 0.5, 0.5, 5)], dev_ids=SEL_DEV
    )
    assert by_cost.chunker_id == "c2"
    by_id = select_retrieval(
        [cell("c2", 0.8, 0.5, 0.5, 5), cell("c1", 0.8, 0.5, 0.5, 5)], dev_ids=SEL_DEV
    )
    assert by_id.chunker_id == "c1"


def test_cells_scored_on_different_dev_cases_are_refused() -> None:
    cells = grid_cells(None)
    short = RetrievalCell("c9", RetrieverMode.hybrid, "r-c9", scores({"d1": 1.0}), 1)
    with pytest.raises(ValueError, match="different dev case sets"):
        select_retrieval([*cells, short], dev_ids=SEL_DEV)


def test_robustness_runs_are_refused_by_selection_and_freeze_code() -> None:
    cells = grid_cells(None)
    marked = RetrievalCell("c9", RetrieverMode.hybrid, "qr-1.0-typ-c9", scores({}), 1)
    with pytest.raises(EvaluationError) as excinfo:
        select_retrieval([*cells, marked], dev_ids=SEL_DEV)
    assert excinfo.value.code is ErrorCode.EVAL_SELECTION_INVALID
    with pytest.raises(EvaluationError):
        assert_selectable_runs(["exp-1", "qr-1.0-par"])
    assert_selectable_runs(["exp-1", "exp-2"])


def prompt_cell(
    strategy: PromptStrategy,
    correctness: list[float | None],
    validity: float,
    tokens: int,
    held: float = 0.0,
) -> PromptCell:
    results = [
        PromptCaseResult(c, v, validity if v is not None else None, tokens)
        for c, v in zip(SEL_DEV, correctness, strict=True)
    ] + [PromptCaseResult(h, held, held, 1) for h in SEL_HELD]
    return PromptCell(strategy, f"pb-{strategy.value}", tuple(results))


def test_prompt_strategy_rule_and_heldout_invariance() -> None:
    def cells(held: float) -> list[PromptCell]:
        return [
            prompt_cell(PromptStrategy.P1, [0.9, 0.9, 0.9, None, 0.9], 0.8, 900, held),
            prompt_cell(PromptStrategy.P2, [0.86, 0.86, 0.86, 0.86, 0.86], 0.95, 1200, held),
            prompt_cell(PromptStrategy.P3, [0.5, 0.5, 0.5, 0.5, 0.5], 1.0, 500, held),
        ]

    picked = select_prompt_strategy(cells(0.0), dev_ids=SEL_DEV)
    assert picked.strategy is PromptStrategy.P2  # tied with P1 (<= 0.05), better validity
    assert select_prompt_strategy(cells(1.0), dev_ids=SEL_DEV) == picked
    tied_all = [
        prompt_cell(s, [0.8] * 5, 0.9, 700)
        for s in (PromptStrategy.P1, PromptStrategy.P2, PromptStrategy.P3)
    ]
    assert select_prompt_strategy(tied_all, dev_ids=SEL_DEV).strategy is PromptStrategy.P3


# --- grid runner and the protocol order (EV-I-01 at harness level) -----------------------------


class FixtureRetriever:
    """Deterministic synthetic retriever: chunker c2 finds the gold first, others later."""

    def rank(
        self, case: RetrievalExperimentCase, *, chunker_id: str, mode: RetrieverMode, k: int
    ) -> RankedOutput:
        g = case.golds[0] if case.golds else None
        miss = RetrievedSpan(UUID(int=99), 0, 10, "unrelated")
        hit = (
            RetrievedSpan(g.normalized_artifact_id, g.char_start, g.char_end, g.quote)
            if g
            else miss
        )
        position = {"c2_section_recursive_v1": 0, "c3_section_paragraph_table_v1": 3}.get(
            chunker_id, 12
        )
        if mode is RetrieverMode.lexical:
            position += 1
        items = [miss] * k
        if position < k:
            items[position] = hit
        return RankedOutput(
            items=tuple(items), embedding_requests=0 if mode is RetrieverMode.lexical else 1
        )


CHUNKERS = ["c1_fixed_window_v1", "c2_section_recursive_v1", "c3_section_paragraph_table_v1"]


def fixture_cases(ids: list[str]) -> list[RetrievalExperimentCase]:
    return [
        RetrievalExperimentCase(
            c, "q", (GoldSpan(UUID(int=i + 1), 0, 100, f"gold {c}"),) if i % 4 else ()
        )
        for i, c in enumerate(ids)
    ]


def test_the_dev_grid_refuses_heldout_cases_before_retrieving() -> None:
    with pytest.raises(EvaluationError) as excinfo:
        run_dev_grid(
            fixture_cases(DEV + HELD),
            dev_ids=DEV,
            chunker_ids=CHUNKERS,
            retriever=FixtureRetriever(),
            run_prefix="exp",
            provenance="synthetic_fixture",
        )
    assert excinfo.value.code is ErrorCode.EVAL_HELDOUT_LOCKED


def test_the_grid_needs_three_chunkers() -> None:
    with pytest.raises(ValueError, match="three"):
        run_dev_grid(
            fixture_cases(DEV),
            dev_ids=DEV,
            chunker_ids=CHUNKERS[:2],
            retriever=FixtureRetriever(),
            run_prefix="exp",
            provenance="synthetic_fixture",
        )


def test_protocol_order_dev_grid_selection_freeze_then_heldout() -> None:
    dev = [f"CII-US-{n:03d}" for n in range(1, 9)]
    held = [f"CII-US-{n:03d}" for n in range(9, 17)]
    grid = run_dev_grid(
        fixture_cases(dev),
        dev_ids=dev,
        chunker_ids=CHUNKERS,
        retriever=FixtureRetriever(),
        run_prefix="exp",
        provenance="synthetic_fixture",
    )
    assert len(grid.cells) == 9 and grid.unscored_case_ids == ("CII-US-001", "CII-US-005")
    selection = select_retrieval(list(grid.cells), dev_ids=dev)
    assert selection.chunker_id == "c2_section_recursive_v1"
    report = render_selection_report(
        grid, selection, title="Retrieval selection (synthetic)", corpus_label="synthetic fixture"
    )
    assert "SYNTHETIC FIXTURE RESULT" in report and "CII-US-009" not in report
    # held-out confirmation refuses to run before the freeze ...
    with pytest.raises(EvaluationError) as excinfo:
        run_heldout_confirmation(
            fixture_cases(held), freeze=None, retriever=FixtureRetriever(), run_name="heldout"
        )
    assert excinfo.value.code is ErrorCode.EVAL_HELDOUT_LOCKED
    # ... and runs the frozen configuration once the freeze exists
    frozen = {"chunker_id": selection.chunker_id, "retriever_mode": "hybrid", "rrf_k": 60}
    record = freeze_record(frozen_config=frozen, config_hash=config_hash(frozen))
    cell = run_heldout_confirmation(
        fixture_cases(held), freeze=record, retriever=FixtureRetriever(), run_name="heldout"
    )
    assert (
        cell.chunker_id == "c2_section_recursive_v1" and cell.retriever_mode is RetrieverMode.hybrid
    )
    assert {s.case_id for s in cell.case_scores} <= set(held)


# --- QU-D-11 robustness suite custody ----------------------------------------------------------


def test_the_planned_allocation_is_the_owner_selected_28_60_132() -> None:
    assert planned_totals() == dict(PLANNED_TOTALS) == {"D": 28, "S_dev": 60, "S_final": 132}
    assert sum(PLANNED_TOTALS.values()) == SUITE_TOTAL == 220


def rcase(
    case_id: str,
    tier: str = "S",
    partition: str = "dev",
    seed: str | None = None,
    texts: tuple[str, ...] = ("text",),
    variant_set: str = "v1",
) -> RobustnessCase:
    category = case_id.split("-")[2]
    source = f"dev:{seed[-3:]}" if seed else "independent"
    return RobustnessCase(case_id, category, tier, partition, seed, source, variant_set, texts)  # type: ignore[arg-type]


CORE_DEV = L2_DEV
CORE_HELD = [f"CII-US-{n:03d}" for n in range(1, 81) if f"CII-US-{n:03d}" not in L2_DEV]
SUPPLEMENT = [f"CII-US-{n:03d}" for n in range(81, 101)]


def validate(cases: list[RobustnessCase]) -> dict[str, dict[str, int]]:
    return validate_cases(
        cases, core_dev_ids=CORE_DEV, core_heldout_ids=CORE_HELD, supplemental_ids=SUPPLEMENT
    )


def test_valid_dev_cases_pass_and_are_counted() -> None:
    counts = validate(
        [
            rcase("CII-QR-TYP-001", "D", seed="CII-US-021"),
            rcase("CII-QR-TYP-002", "D", seed="CII-US-022"),
            rcase("CII-QR-AMI-001"),
            rcase("CII-QR-INJ-001", partition="final"),
        ]
    )
    assert counts == {"TYP": {"D": 2}, "AMI": {"S_dev": 1}, "INJ": {"S_final": 1}}


@pytest.mark.parametrize(
    ("case", "message"),
    [
        (rcase("CII-QR-TYP-001", "D", seed="CII-US-003"), "H1"),  # held-out seed
        (rcase("CII-QR-TYP-001", "D", seed="CII-US-999"), "16 dev cases"),  # not a dev case
        (rcase("CII-QR-TYP-001", "D", partition="final", seed="CII-US-021"), "always dev"),
        (rcase("CII-QR-AMI-001", "D", seed="CII-US-021"), "only for categories"),
        (rcase("CII-QR-PAR-001", texts=("rephrase of CII-US-030",)), "H1"),
        (rcase("CII-QR-PAR-001", texts=("supplement CII-US-090",)), "H1"),
        (rcase("CII-QR-XYZ-001"), "unknown category"),
        (rcase("QR-TYP-1"), "id must look like"),
    ],
)
def test_custody_violations_are_refused(case: RobustnessCase, message: str) -> None:
    with pytest.raises(RobustnessSuiteError, match=message):
        validate([case])


def test_one_variant_per_seed_per_variant_set_and_no_padding() -> None:
    with pytest.raises(RobustnessSuiteError, match="more than one variant"):
        validate(
            [
                rcase("CII-QR-TYP-001", "D", seed="CII-US-021"),
                rcase("CII-QR-TYP-002", "D", seed="CII-US-021"),
            ]
        )
    validate(
        [
            rcase("CII-QR-TYP-001", "D", seed="CII-US-021", variant_set="a"),
            rcase("CII-QR-TYP-002", "D", seed="CII-US-021", variant_set="b"),
        ]
    )
    too_many = [rcase(f"CII-QR-ELB-{n:03d}") for n in range(1, 4)]  # S dev plan for ELB is 2
    with pytest.raises(RobustnessSuiteError, match="no padding"):
        validate(too_many)


def test_the_final_partition_runs_once_after_the_agent_freeze_with_the_committed_hash() -> None:
    final = b'{"case_id": "CII-QR-INJ-001"}\n'
    committed = hashlib.sha256(final).hexdigest()
    freeze = uuid4()
    with pytest.raises(RobustnessSuiteError, match="agent freeze"):
        authorize_final_run(
            final, committed_sha256=committed, agent_freeze_id=None, previous_exposures=0
        )
    with pytest.raises(RobustnessSuiteError, match="committed"):
        authorize_final_run(
            final + b"x", committed_sha256=committed, agent_freeze_id=freeze, previous_exposures=0
        )
    with pytest.raises(RobustnessSuiteError, match="no final-partition"):
        authorize_final_run(
            final, committed_sha256=None, agent_freeze_id=freeze, previous_exposures=0
        )
    first = authorize_final_run(
        final, committed_sha256=committed, agent_freeze_id=freeze, previous_exposures=0
    )
    assert not first.post_exposure
    with pytest.raises(RobustnessSuiteError, match="spent"):
        authorize_final_run(
            final, committed_sha256=committed, agent_freeze_id=freeze, previous_exposures=1
        )
    again = authorize_final_run(
        final,
        committed_sha256=committed,
        agent_freeze_id=freeze,
        previous_exposures=1,
        allow_post_exposure=True,
    )
    assert again.post_exposure


def test_context_categories_are_not_applicable_while_qu_d_02_keeps_the_flag_off() -> None:
    assert category_status("MTF", context_enabled=False) == "not applicable — feature not enabled"
    assert category_status("CTX", context_enabled=False).startswith("not applicable")
    assert category_status("MTF", context_enabled=True) == "scored"
    assert category_status("TYP", context_enabled=False) == "scored"


def test_robustness_results_are_never_pooled_with_core_cases() -> None:
    assert_not_pooled(["CII-QR-TYP-001"], ["CII-US-001"])
    with pytest.raises(RobustnessSuiteError):
        assert_not_pooled(["CII-QR-TYP-001", "CII-US-001"], ["CII-US-001"])
