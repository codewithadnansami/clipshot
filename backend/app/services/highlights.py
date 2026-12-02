import re


def score_segment(text: str) -> float:
    lowered = text.lower()
    score = 0.0
    for pattern, weight in (
        (r"\?", 1.8),
        (r"\b(how|why|what|because|secret|important|mistake|never|always)\b", 1.2),
        (r"[!?]", 1.0),
        (r"\b(research|data|percent|million|study|fact)\b", 1.4),
    ):
        score += len(re.findall(pattern, lowered)) * weight
    score += min(len(text.split()) / 18, 2.5)
    return round(score, 2)


def select_segments(transcript: list[dict], count: int, max_duration: int, duration: float) -> list[dict]:
    candidates = []
    for segment in transcript:
        start = max(0.0, float(segment["start"]))
        end = min(duration or float(segment["end"]), float(segment["end"]))
        if end - start < 3:
            continue
        candidates.append({
            "start": start,
            "end": min(end, start + max_duration),
            "text": segment["text"],
            "score": score_segment(segment["text"]),
        })

    selected = []
    candidates.sort(key=lambda item: item["score"], reverse=True)
    for candidate in candidates:
        if len(selected) >= count:
            break
        if all(candidate["end"] <= item["start"] + 2 or candidate["start"] >= item["end"] - 2 for item in selected):
            selected.append(candidate)

    if len(selected) < count:
        selected = candidates[:count]
    return sorted(selected, key=lambda item: item["start"])
