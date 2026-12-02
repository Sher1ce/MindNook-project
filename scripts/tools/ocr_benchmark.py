"""Repeatable OCR/layout benchmark; LLM calibration is opt-in.

Run with the repository virtualenv, from any working directory:
  python scripts/tools/ocr_benchmark.py --image shot.png --truth shot_gt.txt
"""

import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services.materials import ocr, ocr_layout


def edit_distance(first, second):
    """Levenshtein distance, with linear auxiliary memory."""
    if len(first) < len(second):
        first, second = second, first
    previous = list(range(len(second) + 1))
    for row, a in enumerate(first, 1):
        current = [row]
        for column, b in enumerate(second, 1):
            current.append(min(current[-1] + 1, previous[column] + 1,
                               previous[column - 1] + (a != b)))
        previous = current
    return previous[-1]


def match_lines(truth, recognized):
    """One-to-one matching, maximizing recall then minimizing character edits.

    A candidate needs distance <= 20% of the truth line's length. Prefer exact
    and then lower-distance matches, independent of sidebar order. A residual
    graph avoids greedy recall loss and assigning duplicates more than once.
    Inputs are nonempty, stripped lines. Return (truth index, OCR index, edits).
    """
    offset = len(truth)
    source, sink = offset + len(recognized), offset + len(recognized) + 1
    graph = [[] for _ in range(sink + 1)]

    def add_edge(start, end, cost):
        forward = [end, len(graph[end]), 1, cost]
        reverse = [start, len(graph[start]), 0, -cost]
        graph[start].append(forward)
        graph[end].append(reverse)
        return forward

    for index in range(len(truth)):
        add_edge(source, index, 0)
    for index in range(len(recognized)):
        add_edge(offset + index, sink, 0)
    candidates = []
    for i, expected in enumerate(truth):
        for j, actual in enumerate(recognized):
            if abs(len(expected) - len(actual)) * 5 > len(expected):
                continue
            distance = edit_distance(expected, actual)
            if distance * 5 <= len(expected):
                edge = add_edge(i, offset + j, distance)
                candidates.append((i, j, distance, edge))

    # Successive shortest augmenting paths. Bellman-Ford handles the negative
    # reverse edges; these benchmark pages have only tens of lines.
    while True:
        costs, parents = [float("inf")] * len(graph), [None] * len(graph)
        costs[source] = 0
        for _ in range(len(graph) - 1):
            changed = False
            for node, edges in enumerate(graph):
                for index, (end, _, capacity, cost) in enumerate(edges):
                    if capacity and costs[node] + cost < costs[end]:
                        costs[end] = costs[node] + cost
                        parents[end] = (node, index)
                        changed = True
            if not changed:
                break
        if parents[sink] is None:
            break
        node = sink
        while node != source:
            previous, index = parents[node]
            edge = graph[previous][index]
            edge[2] -= 1
            graph[node][edge[1]][2] += 1
            node = previous
    return [(i, j, distance) for i, j, distance, edge in candidates if edge[2] == 0]


def score_lines(truth, recognized):
    """Ignore blank lines/edge indentation; retain internal spaces and punctuation.

    Character accuracy is 1 - total edits / total truth chars on matched lines
    only. Missing content is reflected in recall, not hidden in that accuracy.
    With no matches accuracy is zero; an empty truth has recall one.
    """
    truth = [line.strip() for line in truth if line.strip()]
    recognized = [line.strip() for line in recognized if line.strip()]
    matches = match_lines(truth, recognized)
    truth_indices = {expected for expected, _, _ in matches}
    ocr_indices = {actual for _, actual, _ in matches}
    matched_chars = sum(len(truth[expected]) for expected, _, _ in matches)
    edits = sum(distance for _, _, distance in matches)
    missing = [line for i, line in enumerate(truth) if i not in truth_indices]
    extra = [line for i, line in enumerate(recognized) if i not in ocr_indices]
    return {
        "line_recall": len(matches) / len(truth) if truth else 1.0,
        "char_accuracy": 1 - edits / matched_chars if matched_chars else 0.0,
        "truth_lines": len(truth), "recognized_lines": len(recognized),
        "matched_lines": len(matches), "matched_chars": matched_chars,
        "char_edits": edits, "missing_line_count": len(missing),
        "extra_line_count": len(extra), "missing_lines": missing[:10],
        "extra_lines": extra[:10],
    }


def benchmark(image, truth, *, calibrate=False):
    truth_lines = Path(truth).read_text(encoding="utf-8-sig").splitlines()
    started = perf_counter()
    width, height = ocr.image_size(Path(image))
    layout = ocr_layout.build_layout(ocr.extract_items(Path(image)), width, height)
    ocr_ms = round((perf_counter() - started) * 1000, 3)
    blocks = layout["blocks"]
    calibration_ms, calibrated, skip_reason = 0, False, "disabled"
    if calibrate:
        from app.config import get_settings
        from app.services.materials import ocr_calibrate

        correction_started = perf_counter()
        result = ocr_calibrate.calibrate(blocks, get_settings())
        blocks, calibrated, skip_reason = result["blocks"], result["calibrated"], result["skip_reason"]
        if skip_reason not in {"disabled", "no_key", "no_text", "nothing_to_fix"}:
            calibration_ms = int((perf_counter() - correction_started) * 1000)
    lines = [line for block in blocks for line in block["text"].splitlines()]
    return {
        "image": str(Path(image).resolve()), "truth": str(Path(truth).resolve()),
        "calibration_requested": calibrate, "calibrated": calibrated,
        "skip_reason": skip_reason, "calibration_ms": calibration_ms,
        "ocr_ms": ocr_ms, "elapsed_ms": round((perf_counter() - started) * 1000, 3),
        **score_lines(truth_lines, lines),
        "code_block_lines": sum(bool(line.strip()) for block in blocks if block["type"] == "code"
                                for line in block["text"].splitlines()),
        "side_lines": len(layout["side_lines"]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--truth", required=True, type=Path)
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("D:/tmp/ocr_benchmark_result.json"))
    args = parser.parse_args(argv)
    try:
        result = benchmark(args.image, args.truth, calibrate=args.calibrate)
    except (OSError, ocr.OcrError) as exc:
        parser.exit(1, f"OCR benchmark failed: {exc}\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Line recall: {result['line_recall']:.2%} "
          f"({result['matched_lines']}/{result['truth_lines']}); "
          f"character accuracy (matched lines): {result['char_accuracy']:.2%}")
    print(f"Code lines: {result['code_block_lines']}; sidebar lines: {result['side_lines']}; "
          f"missing: {result['missing_line_count']}; extra: {result['extra_line_count']}")
    print(f"OCR/layout: {result['ocr_ms']:.3f} ms; calibration: {result['calibration_ms']} ms; "
          f"calibrated={result['calibrated']}; skip_reason={result['skip_reason']}")
    print(f"JSON: {args.output}")
    return result


if __name__ == "__main__":
    main()
