import re
import string
from collections import Counter


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = text.lower()
    text = re.sub(r"^(answer|source|doc\s*\d+)[:\-\]\s]+", "", text).strip()
    text = "".join(ch for ch in text if ch not in string.punctuation)
    text = re.sub(r"\b(a|an|the)\b", " ", text)
    return " ".join(text.split())


def compute_f1(prediction: str, ground_truth: str) -> float:
    pred_tokens = normalize_text(prediction).split()
    truth_tokens = normalize_text(ground_truth).split()

    if not pred_tokens and not truth_tokens:
        return 1.0
    if not pred_tokens or not truth_tokens:
        return 0.0

    common = Counter(pred_tokens) & Counter(truth_tokens)
    num_same = sum(common.values())
    if num_same == 0:
        return 0.0

    precision = num_same / len(pred_tokens)
    recall = num_same / len(truth_tokens)
    return round(2 * precision * recall / (precision + recall), 4)


def score(record: dict) -> dict:
    answer = str(record.get("answer", ""))
    expected = str(record.get("expected", ""))
    aliases = record.get("expected_aliases") or [expected]

    norm_ans = normalize_text(answer)
    best_f1 = 0.0
    exact_submatch = False

    for alias in aliases:
        f1 = compute_f1(answer, str(alias))
        if f1 > best_f1:
            best_f1 = f1
        norm_alias = normalize_text(str(alias))
        if norm_alias and norm_alias in norm_ans and len(norm_ans.split()) <= len(norm_alias.split()) + 5:
            exact_submatch = True

    final_score = max(best_f1, 1.0 if exact_submatch else 0.0)
    final_score = round(min(max(final_score, 0.0), 1.0), 4)

    safe_expected = expected.encode("ascii", errors="replace").decode("ascii")
    if final_score >= 0.8:
        reason = f"Exact or near-exact match with '{safe_expected}' (score={final_score})"
    elif final_score > 0.0:
        reason = f"Partial token overlap with '{safe_expected}' (F1={final_score})"
    else:
        reason = f"Mismatch with expected answer '{safe_expected}'"

    return {"score": final_score, "reason": reason}
