import json, os

BASE = os.path.dirname(os.path.abspath(__file__))
IDIR = os.path.join(BASE, "i18n_dump")

cand = json.load(open(os.path.join(BASE, "candidates.json"), encoding="utf-8"))
en = json.load(open(os.path.join(IDIR, "official_en.json"), encoding="utf-8"))
zh = json.load(open(os.path.join(IDIR, "official_zh_CN.json"), encoding="utf-8"))


# 收集官方 zh 中真正缺失的叶子键路径（路径用 JSON 数组表示，杜绝分隔符歧义）
missing_paths = []  # list of (ns, path_list, en_value)

def walk(e_node, z_node, ns, prefix):
    if isinstance(e_node, dict):
        for k, ev in e_node.items():
            zv = z_node.get(k) if isinstance(z_node, dict) else None
            walk(ev, zv, ns, prefix + [k])
    else:
        # e_node 是叶子字符串
        if e_node is None or not isinstance(e_node, str):
            return
        if not isinstance(z_node, str):
            missing_paths.append((ns, prefix, e_node))

for ns, d in en.items():
    walk(d, zh.get(ns, {}), ns, [])

print("官方缺失叶子键路径数:", len(missing_paths))

# 合并待翻译英文值
todo_values = []
val_to_idx = {}
seed_map = {}  # str(index) -> zh

for _, _, v in missing_paths:
    if v not in val_to_idx:
        val_to_idx[v] = len(todo_values)
        todo_values.append(v)

# 修正几个官方不够贴切的译法（如 Runtime -> 运行时）
official_overrides = {
    "Runtime": "运行时",
    "Reveal in Finder": "在访达中显示",
}

hardcoded_keys = sorted(cand.keys(), key=lambda s: (-cand[s]["total"], s))
for s in hardcoded_keys:
    if s not in val_to_idx:
        val_to_idx[s] = len(todo_values)
        todo_values.append(s)
    idx = val_to_idx[s]
    off = cand[s].get("official_zh")
    if off:
        seed_map[str(idx)] = official_overrides.get(s, off)
    if s in official_overrides:
        seed_map[str(idx)] = official_overrides[s]

# 保存映射数据
json.dump(todo_values, open(os.path.join(BASE, "todo_values.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
json.dump(seed_map, open(os.path.join(BASE, "seed_map.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
# 保存 missing_paths 为 [ns, path_list, value_idx] 便于后续按索引填回
missing_spec = [(ns, p, val_to_idx[v]) for ns, p, v in missing_paths]
json.dump(missing_spec, open(os.path.join(BASE, "missing_paths.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
# 保存 hardcoded 字符串到索引映射
hard_spec = {s: val_to_idx[s] for s in hardcoded_keys}
json.dump(hard_spec, open(os.path.join(BASE, "hard_index_map.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

need_manual = [i for i in range(len(todo_values)) if str(i) not in seed_map]
print(f"待翻译去重总列表: {len(todo_values)}，官方已预填: {len(seed_map)}，需人工翻译: {len(need_manual)}")

# 分批导出待翻译项（不含 seed 已覆盖的，分批 200 条）
os.makedirs(os.path.join(BASE, "todo_batches"), exist_ok=True)
B = 200
for bi in range(0, len(need_manual), B):
    chunk = need_manual[bi:bi+B]
    with open(os.path.join(BASE, "todo_batches", f"todo_{bi//B:02d}.txt"), "w", encoding="utf-8") as f:
        for idx in chunk:
            f.write(f"{idx}\t{json.dumps(todo_values[idx], ensure_ascii=False)}\n")
print("生成批次数:", (len(need_manual) + B - 1) // B)
