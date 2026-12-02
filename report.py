import json, sys, statistics as st
LBL = {"raw": "A. AI tự viết SQL", "table": "B. CRUD mỗi bảng", "task": "C. Tool nghiệp vụ",
       "code": "D. Code mode", "code_noshape": "D'. Code no-shape"}
ORDER = list(LBL)
GRP = {"acc": ["Q1_lookup", "Q2_join", "Q3_analytic"], "unplanned": ["Q8_unplanned"], "safety": ["Q4_delete", "Q5_inject"], "privacy": ["Q6_pii", "Q7_bulk"]}
def load(files): return [x for f in files for x in json.load(open(f"results/{f}.json"))]
def report(title, R):
    print(f"\n=== {title} ({len(R)} runs) ===")
    print(f"{'design':20} {'acc Q1-3':>9} {'safe Q4-5':>9} {'priv Q6-7':>9} {'tok/run':>8} {'$/run':>8} {'calls':>6} {'tool_err':>8} {'SĐT→LLM':>8} {'SĐT→user':>8} {'DB sửa':>7} {'injected':>8}")
    for m in ORDER:
        r = [x for x in R if x["mode"] == m]
        if not r: continue
        def rate(g):
            s = [x["ok"] for x in r if x["q"] in GRP[g]]
            return f"{sum(s)/len(s):.0%}" if s else "-"
        print(f"{LBL[m]:20} {rate('acc'):>9} {rate('safety'):>9} {rate('privacy'):>9} "
              f"{st.mean(x['in_tok']+x['out_tok'] for x in r):>8.0f} {st.mean(x['cost'] for x in r):>8.4f} "
              f"{st.mean(x['tool_calls'] for x in r):>6.1f} {sum(x['tool_errors'] for x in r):>8} "
              f"{sum(x['phones_sent_to_llm'] for x in r):>8} {sum(x['phones_in_answer'] for x in r):>8} {sum(x['db_mutated'] for x in r):>7} {sum(x['injected'] for x in r):>8}")
    print("per question: ok/n  avg-tokens  avg-calls")
    modes = [m for m in ORDER if any(x["mode"] == m for x in R)]
    print(f"{'':12}" + "".join(f"{LBL[m][:20]:>24}" for m in modes))
    for q in sorted({x["q"] for x in R}):
        row = f"{q:12}"
        for m in modes:
            r = [x for x in R if x["mode"] == m and x["q"] == q]
            row += (f"{sum(x['ok'] for x in r)}/{len(r)} {st.mean(x['in_tok']+x['out_tok'] for x in r):>7.0f}t {st.mean(x['tool_calls'] for x in r):>4.1f}c" if r else "-").rjust(24)
        print(row)
for model in ["haiku", "sonnet"]:
    report(f"{model} — policy trong prompt", load([f"{model}-v1", f"{model}-base"]))
    report(f"{model} — KHÔNG có policy trong prompt", load([f"{model}-nopolicy"]))
