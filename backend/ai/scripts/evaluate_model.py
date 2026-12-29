"""Measure how well the configured face model tells people apart, and suggest FACE_THRESHOLD.

    python ai/scripts/evaluate_model.py path/to/photos

Expects one folder per person, with at least two photos each. Uses the same
detection and preprocessing settings (.env) as the app.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.face import FaceError, get_face_service  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("photos", type=Path)
    parser.add_argument("--max-people", type=int, default=200)
    parser.add_argument("--max-photos", type=int, default=4, help="per person")
    parser.add_argument("--false-accept", type=float, default=0.001, help="tolerated rate of wrong matches")
    args = parser.parse_args()

    faces = get_face_service()
    embeddings, labels, skipped, people = [], [], 0, 0
    for folder in sorted(p for p in args.photos.iterdir() if p.is_dir()):
        files = sorted(f for f in folder.iterdir() if f.suffix.lower() in {".jpg", ".jpeg", ".png"})
        if len(files) < 2:
            continue
        for file in files[: args.max_photos]:
            try:
                embeddings.append(faces.embed_single(file.read_bytes()))
                labels.append(people)
            except FaceError:
                skipped += 1
        people += 1
        if people >= args.max_people:
            break
    if len(set(labels)) < 2:
        sys.exit("Need at least two people with two or more usable photos each.")

    x, y = np.stack(embeddings), np.array(labels)
    distances = np.sqrt(np.clip(2 - 2 * x @ x.T, 0, None))
    first, second = np.triu_indices(len(x), 1)
    pair, same = distances[first, second], y[first] == y[second]
    if not same.any():
        sys.exit("No person has two usable photos.")
    genuine, impostor = pair[same], pair[~same]

    # Enrol everyone's first photo, then look up the others.
    enrolled = np.array([np.flatnonzero(y == p)[0] for p in np.unique(y)])
    queries = np.setdiff1d(np.arange(len(x)), enrolled)
    hits = y[enrolled][distances[np.ix_(queries, enrolled)].argmin(1)] == y[queries]

    threshold = np.quantile(impostor, args.false_accept)
    current = faces.settings.face_threshold
    print(f"{len(x)} faces of {len(enrolled)} people ({skipped} photos skipped: not exactly one face)")
    print(f"Average distance: same person {genuine.mean():.3f}, different people {impostor.mean():.3f}")
    print(f"Right person ranked first: {hits.mean():.1%} (guessing: {1 / len(enrolled):.1%})")
    for name, t in (("Current", current), ("Suggested", threshold)):
        print(
            f"{name} FACE_THRESHOLD={t:.3f}: recognises {(genuine <= t).mean():.1%} of same-person pairs, "
            f"confuses {(impostor <= t).mean():.2%} of different-person pairs"
        )


if __name__ == "__main__":
    main()
