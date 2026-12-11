"""Descriptive presentation of completed frozen experiments; never trains or selects models."""
from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd


FIELDS = {
    "distance_day_median": "距离", "car_availability": "汽车可用性",
    "price_attitude": "寻找最便宜方案的认同", "schedule_attitude": "作息规律的认同",
    "transfer_attitude": "不喜欢换乘的认同",
}
TERMS = {"short": "短", "medium": "中", "long": "长", "always": "总是可用",
         "sometimes": "有时可用", "never": "不可用", "low": "低", "middle": "中", "high": "高"}


def condition(encoded):
    parts = []
    for field, term in json.loads(encoded):
        value = TERMS.get(term, term.replace("agreement_", "原值"))
        parts.append(FIELDS[field] + "=" + value)
    return " 且 ".join(parts)


def make_cards(root):
    source = pd.read_csv(root / "results/rq1/rules.csv")
    # Choice is independent of held-out outcome: first outer fold, first three training ranks.
    cards = source[(source.outer_fold == 0) & (source["rank"] <= 3) & source.selected_main].copy()
    cards["condition_zh"] = cards.antecedent.map(condition)
    cards.to_csv(root / "results/rq1/rule_cards.csv", index=False)
    lines = ["# 语言规则证据卡", "", "本页按固定方式展示：外折0、各表示和目标的训练排序前3条。没有按留出结果挑选好例子。完整规则、双条件父规则增量及每折词典分别见 rules.csv、parent_increments.csv 和冻结模型。", "",
             "q 是条件群体的加权持有率，Δ 是它与所在样本总体持有率的差。N 是非零权重人数，n_eff 是有效样本量；不能把多条规则的 N 相加当作不同受访者。支持达标且方向同号是本轮的操作标准，不是逐规则显著性证明。", "",
             "| 表示/目标/排名 | 语言条件 | 训练 q（Δ） | 留出 q（Δ） | 留出 N / n_eff | 留出支持 / 同向 |",
             "|---|---|---:|---:|---:|---|"]
    for r in cards.itertuples():
        label = "半价" if r.task == "half" else "GA"
        lines.append(f"| {r.representation}/{label}/{r.rank} | {r.condition_zh} | {r.train_q:.1%}（{r.train_delta*100:+.1f}pp） | {r.test_q:.1%}（{r.test_delta*100:+.1f}pp） | {r.test_N} / {r.test_n_eff:.1f} | {'达标' if r.test_support_pass else '不足'} / {'同向' if r.direction_reproduced else '异向或为零'} |")
    lines += ["", "本例折的总体持有率："]
    for task, group in cards.groupby("task", sort=False):
        row = group.iloc[0]
        lines.append(f"- {task}：训练 {row.train_prior:.2%}，留出 {row.test_prior:.2%}。")
    lines += ["", "词义：B 保留态度原值1–5；C 将1/2、3、4/5分别称低/中/高；E 使用相同回答等价类，额外共享0.25的中档激活。距离词典按各训练折的 log(1+距离) 分位中心拟合，完整数值保存在模型。", "",
              "这些是历史样本关联。高认同寻找最便宜方案不等于收入低；对作息规律的认同不是客观测得的作息。规则不产生购票最优性或因果结论。", ""]
    (root / "results/rq1/rule_cards.md").write_text("\n".join(lines), encoding="utf-8")


def make_figure(root):
    os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "cww-matplotlib-cache"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    budgets = pd.read_csv(root / "results/rq1/budget_selection.csv")
    quality = pd.read_csv(root / "results/rq1/selected_summary_ci.csv")
    replay = pd.read_csv(root / "results/rq2/summary.csv")
    decode = pd.read_csv(root / "results/rq3/summary.csv")
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "figure.facecolor": "white", "axes.titleweight": "bold"})
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    colors = {"B": "#476D9C", "C": "#D08630", "E": "#359789"}
    reps = ("B", "C", "E")
    ax = axes[0, 0]
    for p, task in enumerate(("half", "ga")):
        for j, rep in enumerate(reps):
            values = budgets.loc[(budgets.representation == rep) & (budgets.task == task) & budgets.primary, "K"]
            x = p * 4 + j
            ax.bar(x, values.mean(), width=.7, color=colors[rep], label=rep if p == 0 else None)
            ax.plot([x, x], [values.min(), values.max()], color="#333333", linewidth=1)
            ax.text(x, values.mean() + .6, f"{values.mean():.1f}", ha="center", fontsize=9)
    ax.set(xticks=[1, 5], xticklabels=["Half Fare", "GA"], ylim=(0, 26), ylabel="Selected rule count",
           title="A  RQ1: minimum 95% saturated prefix")
    ax.legend(title="Representation", frameon=False, ncol=3, loc="lower left")
    ax.text(.99, .98, "Mean and range over outer folds", transform=ax.transAxes, ha="right", va="top", fontsize=8)

    ax = axes[0, 1]
    for p, task in enumerate(("half", "ga")):
        for j, rep in enumerate(reps):
            row = quality[(quality.representation == rep) & (quality.task == task) & (quality.metric == "Cb")].iloc[0]
            x = p * 4 + j
            ax.plot([x, x], [row.low, row.high], color=colors[rep], linewidth=2)
            ax.plot(x, row.estimate, "o", color=colors[rep])
    ax.set(xticks=[1, 5], xticklabels=["Half Fare", "GA"], ylim=(.65, 1.02), ylabel="Effective balanced coverage Cb",
           title="B  RQ1: held-out summary coverage")
    ax.text(.02, .03, "Conditional nominal 95% person-bootstrap intervals\nCoverage is weighted, not prediction accuracy.",
            transform=ax.transAxes, fontsize=8)

    ax = axes[1, 0]
    strategies = ("fixed_exact", "adaptive_exact", "adaptive_mixed")
    for rep in reps:
        frame = replay[replay.rep == rep].set_index("strategy")
        ax.plot(range(3), [frame.loc[s, "mean_questions"] for s in strategies], "o-", label=rep, color=colors[rep])
    ax.axhline(4, color="gray", linestyle="--", linewidth=1, label="Full exact: 4")
    ax.set(xticks=range(3), xticklabels=["Fixed exact", "Adaptive exact", "Adaptive mixed"], ylim=(0, 5),
           ylabel="Questions per person", title="C  RQ2: questions for the same model state")
    ax.legend(frameon=False, ncol=2, fontsize=8)
    ax.text(.02, .03, "All 1,522 people; exact distance initially known", transform=ax.transAxes, fontsize=8)

    ax = axes[1, 1]
    styles = (("fixed_facts_single", "Facts + single", "#476D9C"),
              ("fixed_facts_composite", "Facts + composite", "#D08630"),
              ("degree_first_single", "Degree first", "#359789"))
    for method, label, color in styles:
        frame = decode[(decode.rep == "C") & (decode.method == method)].sort_values("budget")
        ax.plot(frame.budget, frame.shape_l1, "o-", color=color, label=label)
    ax.set(xlabel="Character budget", xticks=[60, 100, 140, 180], ylim=(0, 1.02), ylabel="Actual-Y shape reconstruction L1",
           title="D  RQ3: expression tradeoff (C)")
    ax.legend(frameon=False, fontsize=8)
    ax.text(.02, .03, "Omitted degree = loss 1; facts reported separately", transform=ax.transAxes, fontsize=8)
    fig.suptitle("Connected CWW study: knowledge granularity → input precision → output fidelity", fontsize=13)
    out = root / "figures"; out.mkdir(exist_ok=True)
    fig.savefig(out / "connected_tradeoffs.png", dpi=180)
    fig.savefig(out / "connected_tradeoffs.pdf")
    plt.close(fig)


def make_transitions(root):
    """Post-run descriptive boundary check; no representation is selected here."""
    data = pd.read_csv(root / "results/rq2/person_results.csv")
    full = data[data.strategy == "full_exact"]
    groups = {r: group.set_index("person_id").sort_index() for r, group in full.groupby("rep")}
    definite = ("above_reference", "at_reference", "below_reference")
    rows, cells = [], []
    for a, b in (("C", "B"), ("E", "C"), ("E", "B")):
        assert groups[a].index.equals(groups[b].index)
        for task in ("half", "ga"):
            sa, sb = groups[a]["status_" + task], groups[b]["status_" + task]
            both = sa.isin(definite) & sb.isin(definite)
            rows.append({"a": a, "b": b, "task": task, "n_people": len(sa),
                         "all_state_agreement": float((sa == sb).mean()),
                         "joint_decided_n": int(both.sum()),
                         "agreement_when_both_decided": float((sa == sb)[both].mean()) if both.any() else None,
                         "scope": "post_run_descriptive;different_frozen_models;not_prediction_accuracy"})
            for state_a in sorted(sa.unique()):
                for state_b in sorted(sb.unique()):
                    cells.append({"a": a, "b": b, "task": task, "state_a": state_a, "state_b": state_b,
                                  "n_people": int(((sa == state_a) & (sb == state_b)).sum())})
    pd.DataFrame(rows).to_csv(root / "results/representation_state_agreement.csv", index=False)
    pd.DataFrame(cells).to_csv(root / "results/representation_state_transitions.csv", index=False)


def make_linked_case(root):
    from connected.decode import render
    from empirical.rule_learning import load_model
    people = pd.read_csv(root / "results/rq2/person_results.csv")
    person_id = int(people.person_id.min())
    traces = {r: [] for r in ("B", "C", "E")}
    with gzip.open(root / "results/rq2/snapshots.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if record["person_id"] == person_id and record["strategy"] == "adaptive_mixed":
                traces[record["rep"]].append(record)
    lines = ["# 同一受访者的连接案例", "", f"固定选择受访者编号最小的 {person_id}，展示 B/C/E 的自适应粗精回放；没有按效果筛选。它只说明对象确实传递，不替代群体指标。", "",
             "模型结论中的高/低/等是相对同激活中性后件参照的质心差，不是购票推荐或个人持票概率。", ""]
    for rep, snapshots in traces.items():
        assert snapshots
        model = load_model(root / f"results/rq1/models/{rep}/outer_{snapshots[0]['fold']}.pkl")
        assert all(r["model_hash"] == model.model_hash for r in snapshots)
        lines += [f"## {rep}", "", f"外折 {snapshots[0]['fold']}；模型 `{model.model_hash}`；半价/GA规则数 {len(model.rules[0])}/{len(model.rules[1])}；距离 {snapshots[0]['known_state']['distance_day_median']['exact']} 预先已知。", "",
                  "| 已问次数 | 当前可见类别集合 | 半价 / GA 状态 | 下一问 |", "|---:|---|---|---|"]
        for row in snapshots:
            known = "；".join(FIELDS[f] + "=" + "/".join(map(str, v["allowed"])) for f, v in row["known_state"].items() if "allowed" in v and v["level"] > 0) or "四字段未知"
            q = row["next_question"]
            question = "停止" if q is None else FIELDS[q["field"]] + ("／粗问" if q["precision"] == "coarse" else "／精问")
            lines.append(f"| {row['questions']} | {known} | {' / '.join(row['statuses'])} | {question} |")
        last = snapshots[-1]
        lines += ["", f"终止时仍有 {last['completion_count']} 种相容原始输入；两票状态由这些输入的逐一检查得到。", "",
                  "同一终止状态的语言表达：", ""]
        for budget in (100, 140):
            for method in ("fixed_facts_single", "fixed_facts_composite"):
                text = render(last, method, budget)
                lines += [f"- {budget} 字预算，{method}，实际 {text['length']} 字：{text['text']}"]
        lines.append("")
    (root / "results/linked_case.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--root", type=Path, default=Path(".")); args = parser.parse_args()
    root = args.root.resolve()
    for name in ("results/rq1/completion.json", "results/rq2/completion.json", "results/rq3/execution.json"):
        if not (root / name).exists(): raise RuntimeError(f"Missing completed input: {name}")
    make_cards(root); make_figure(root); make_transitions(root); make_linked_case(root)


if __name__ == "__main__": main()
