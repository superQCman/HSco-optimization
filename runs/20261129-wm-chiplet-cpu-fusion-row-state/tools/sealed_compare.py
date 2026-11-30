"""Compare the frozen methods without opening any target timing files."""
from itertools import combinations
from ctx import *
qs=LOCK["sq"];blind=set(LOCK["blind_sq"])
seal=read(OUT/"FORECAST_SEAL.json");pred=seal["predictions"];gates=read(CONF/"ABLATION_ADDENDUM.json")
def direction(a,b):return 0 if abs(a-b)<=.01*max(a,b) else 1 if a>b else -1
items={}
for m in ("sim_family","sim_inverse","sim_linear","sim_upper","sim_nearest","row_scaled","without_exact16","pure","no_entry","two_anchor_fused","two_point_family"):
    same=sum(v[m]==v["fused"] for c in pred.values() for v in c.values())
    unseen=sum(c[str(q)][m]==c[str(q)]["fused"] for c in pred.values() for q in blind)
    pairs=sum(direction(c[str(a)][m],c[str(b)][m])==direction(c[str(a)]["fused"],c[str(b)]["fused"]) for c in pred.values() for a,b in combinations(qs,2))
    aggregate=lambda q,k:sum(c[str(q)][k] for c in pred.values())
    windows=sum(direction(aggregate(a,m),aggregate(b,m))==direction(aggregate(a,"fused"),aggregate(b,"fused")) for a,b in combinations(qs,2))
    items[m]={"identical_values":same,"identical_values_unseen_q":unseen,"same_roi_decisions":pairs,"same_window_decisions":windows}
save(OUT/"SEALED_CONTRASTS.json",{"forecast_hash":sha(OUT/"FORECAST_SEAL.json"),"inputs":"forecast only","method_vs_fused":items})
v=items["sim_family"]
(OUT/"SEALED_ABLATION_CN.md").write_text(f"""# 完整融合与同数据简单规则

固定 Walker 149 的所有详细标定点，在 Walker 151 上向两条路线提供相同的算子、行数与写队列容量。按算子规则对归一化用容量倒数插值，对广播取较高标定档。完整融合另外计算指令依赖、有限写队列和目标访存。这里只读取已封存的预测，尚无独立参考误差和实际耗时结论。

两条路线在 {v['identical_values']}/396 个时延、{v['identical_values_unseen_q']}/198 个开发未见容量的时延上逐点相同。逐区段判断一致 {v['same_roi_decisions']}/990，累计判断一致 {v['same_window_decisions']}/15。因此在三个未标定容量上，完整解析器无法相对这条简单规则取得误差或排序增益。真实入口布局对照和计算成本另作验收。

[逐方法比较](SEALED_CONTRASTS.json) · [时间戳与预测封存](FORECAST_SEAL.json) · [消融条件](../configs/ABLATION_ADDENDUM.json)
""")

