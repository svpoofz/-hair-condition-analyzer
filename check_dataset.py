import csv
from collections import Counter
from pathlib import Path

CLASSES = {"Healthy", "Damaged", "Chemically Treated"}
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
eval_dir, shot_dir = Path("eval_set"), Path("fewshot")
problems, warnings = [], []

with open(eval_dir / "labels.csv", newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

by_class, by_group, by_both = Counter(), Counter(), Counter()
for r in rows:
    name, label, group = r["filename"].strip(), r["true_label"].strip(), r["group"].strip().lower()
    if not (eval_dir / name).exists():
        problems.append(f"Missing file: {name}")
    if label not in CLASSES:
        problems.append(f"Bad label '{label}' for {name}")
    by_class[label] += 1
    by_group[group] += 1
    by_both[(label, group)] += 1

listed = {r["filename"].strip() for r in rows}
for p in eval_dir.glob("*"):
    if p.suffix.lower() in IMG_EXT and p.name not in listed:
        problems.append(f"Photo not listed in labels.csv: {p.name}")

shots = [p for p in shot_dir.glob("*/*") if p.suffix.lower() in IMG_EXT]
for p in shots:
    if p.name in listed:
        problems.append(f"Same file in eval_set and fewshot: {p.name}")

person = lambda name: name.split("_")[0]
overlap = {person(n) for n in listed} & {person(p.name) for p in shots}
if overlap:
    problems.append(f"Same person in eval_set and fewshot: {sorted(overlap)}")

for c in sorted(CLASSES):
    if by_class[c] < 10:
        warnings.append(f"Fewer than 10 test photos for {c} ({by_class[c]})")
for g, n in by_group.items():
    if n < 10:
        warnings.append(f"Fewer than 10 test photos for group '{g}' ({n})")

print("Test photos per class:", dict(by_class))
print("Test photos per group:", dict(by_group))
print("Per class and group:", {f"{k[0]}/{k[1]}": v for k, v in by_both.items()})
print("Few-shot examples:", {d.name: len(list(d.glob('*'))) for d in shot_dir.iterdir() if d.is_dir()})
print()
print("PROBLEMS (fix these):" if problems else "No problems found.")
for x in problems:
    print(" -", x)
if warnings:
    print("WARNINGS (OK for a demo, mention in your paper):")
    for x in warnings:
        print(" -", x)