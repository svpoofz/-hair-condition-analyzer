"""Offline evaluation of the labeled hair photo set."""
import argparse
import csv
import os
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, precision_recall_fscore_support

import analyzer

ROOT = Path(__file__).resolve().parent
CLASSES = ["Healthy", "Damaged", "Chemically Treated"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-fewshot", action="store_true", help="evaluate without reference examples")
    args = parser.parse_args()
    load_dotenv()
    mode = "zero-shot" if args.no_fewshot else "few-shot"
    skipped_names = {p.name.lower() for p in (ROOT / "fewshot").rglob("*") if p.is_file()} if (ROOT / "fewshot").exists() else set()
    rows = []
    with (ROOT / "eval_set" / "labels.csv").open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            if Path(row["filename"]).name.lower() in skipped_names:
                print(f"Skipping few-shot reference image found in evaluation labels: {row['filename']}")
                continue
            rows.append(row)
    actual, predicted, groups, output_rows = [], [], [], []
    rejected = 0
    for index, row in enumerate(rows, 1):
        path = ROOT / "eval_set" / row["filename"]
        try:
            try:
                result = analyzer.analyze_image_bytes(path.read_bytes(), use_fewshot=not args.no_fewshot)
            except RuntimeError as exc:
                if "busy" not in str(exc).lower() and "quota" not in str(exc).lower():
                    raise
                time.sleep(5)
                result = analyzer.analyze_image_bytes(path.read_bytes(), use_fewshot=not args.no_fewshot)
            guess = result["condition"] if result["hair_visible"] else "Rejected"
            rejected += guess == "Rejected"
            print(f"[{index}/{len(rows)}] {row['filename']}: {guess} ({result['confidence']}%)")
        except Exception as exc:
            print(f"[{index}/{len(rows)}] {row['filename']}: failed ({exc})")
            guess = "Error"
        actual.append(row["true_label"])
        predicted.append(guess)
        groups.append(row["group"])
        output_rows.append({"filename": row["filename"], "group": row["group"], "true_label": row["true_label"], "predicted": guess, "confidence": result["confidence"] if guess not in {"Error"} else ""})
        if index < len(rows):
            time.sleep(1)

    y_true, y_pred = actual, predicted
    prediction_labels = CLASSES + ["Rejected", "Error"]
    report = [f"Mode: {mode}", f"Model: {os.getenv('GEMINI_MODEL', '')}", f"Overall accuracy: {accuracy_score(y_true, y_pred):.3f}" if y_true else "Overall accuracy: n/a", "", "Confusion matrix (rows true, columns predicted):"]
    matrix = confusion_matrix(y_true, y_pred, labels=prediction_labels)
    report.append("true\\predicted | " + " | ".join(prediction_labels))
    for label, values in zip(prediction_labels, matrix):
        if label not in CLASSES:
            continue
        report.append(label + " | " + " | ".join(str(value) for value in values))
    precision, recall, f1, _ = precision_recall_fscore_support(y_true, y_pred, labels=CLASSES, zero_division=0)
    report.extend(["", "Per-class metrics:"])
    for label, p, r, score in zip(CLASSES, precision, recall, f1):
        report.append(f"{label}: precision {p:.3f}, recall {r:.3f}, F1 {score:.3f}")
    report.append(f"Macro-F1: {sum(f1) / len(CLASSES):.3f}")
    report.append(f"Balanced accuracy: {balanced_accuracy_score(y_true, y_pred):.3f}" if y_true else "Balanced accuracy: n/a")
    report.extend(["", "Group metrics:"])
    for group in sorted(set(groups)):
        indices = [i for i, g in enumerate(groups) if g == group]
        gt, gp = [actual[i] for i in indices], [predicted[i] for i in indices]
        rec = precision_recall_fscore_support(gt, gp, labels=CLASSES, zero_division=0)[1]
        report.append(f"{group}: n={len(indices)}, accuracy {accuracy_score(gt, gp):.3f}" if gt else f"{group}: n=0, accuracy n/a")
        report.extend(f"  {label} recall: {value:.3f}" for label, value in zip(CLASSES, rec))
    class_counts = Counter(actual)
    group_counts = Counter(groups)
    report.extend(["", "Image counts:"])
    report.extend(f"{label}: {class_counts[label]}" for label in CLASSES)
    report.extend(f"{group}: {count}" for group, count in sorted(group_counts.items()))
    report.append(f"Rejected images (hair_visible=false): {rejected}")
    for label in CLASSES:
        if class_counts[label] < 10:
            report.append(f"WARNING: class {label} has fewer than 10 images ({class_counts[label]}).")
    for group, count in group_counts.items():
        if count < 10:
            report.append(f"WARNING: group {group} has fewer than 10 images ({count}).")
    report.extend(["", "Small dataset skewed toward male hair. Group-level results are indicative only. Confidence is the model's self-estimate, not a calibrated probability."])
    text = "\n".join(report)
    prefix = "zeroshot" if args.no_fewshot else "fewshot"
    with (ROOT / f"eval_results_{prefix}.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["filename", "group", "true_label", "predicted", "confidence"])
        writer.writeheader()
        writer.writerows(output_rows)
    (ROOT / f"eval_report_{prefix}.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)


if __name__ == "__main__":
    main()
