"""Stage 5: Quality- & confidence-weighted multi-frame plate voting per tracked vehicle.

Single blurry video frames often misread one digit. Collecting readings across
the top frames of the same tracked vehicle and weighting votes by BOTH OCR
confidence and frame quality (plate size + sharpness + detector confidence)
picks the most reliable normalised plate. Also computes a character-by-character
consensus plate across aligned readings of the winning length.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class VoteObservation:
    raw_text: str
    normalized: str
    confidence: float
    frame_quality: float = 1.0
    method: str = "contour"
    variant: str = ""


@dataclass
class VotedPlate:
    normalized: str
    raw_text: str
    confidence: float
    total_weight: float
    vote_count: int
    total_observations: int
    method: str
    char_consensus: str = ""
    all_tallies: dict[str, float] = field(default_factory=dict)


def _weighted_char_consensus(observations: list[tuple[str, float]]) -> str:
    """Compute character-by-character weighted majority vote over same-length readings."""
    if not observations:
        return ""
    length_weights: dict[int, float] = defaultdict(float)
    for text, w in observations:
        if text:
            length_weights[len(text)] += w
    if not length_weights:
        return ""
    best_len = max(length_weights.items(), key=lambda kv: kv[1])[0]
    aligned = [(t, w) for t, w in observations if len(t) == best_len]
    if not aligned:
        return ""
    chars: list[str] = []
    for pos in range(best_len):
        pos_votes: dict[str, float] = defaultdict(float)
        for t, w in aligned:
            pos_votes[t[pos]] += w
        best_ch = max(pos_votes.items(), key=lambda kv: kv[1])[0]
        chars.append(best_ch)
    return "".join(chars)


class PlateVoter:
    """Tracks plate readings for each vehicle track_id and picks the winning vote."""

    def __init__(self, normalizer=None):
        if normalizer is None:
            from backend.services.nepal import normalize_nepali_plate
            normalizer = normalize_nepali_plate
        self._normalizer = normalizer
        self._observations: dict[str, list[VoteObservation]] = defaultdict(list)

    def add_reading(
        self,
        track_id: str,
        raw_text: str,
        confidence: float,
        method: str = "contour",
        variant: str = "",
        frame_quality: float = 1.0,
    ) -> str:
        """Record one OCR reading for a tracked vehicle and return its normalised text."""
        norm = self._normalizer(raw_text)
        if not norm or confidence <= 0:
            return norm
        qual = max(0.1, min(2.0, float(frame_quality if frame_quality is not None else 1.0)))
        self._observations[str(track_id)].append(
            VoteObservation(
                raw_text=raw_text.strip(),
                normalized=norm,
                confidence=max(0.0, min(1.0, float(confidence))),
                frame_quality=qual,
                method=method,
                variant=variant,
            )
        )
        return norm

    def observation_count(self, track_id: str) -> int:
        return len(self._observations.get(str(track_id), []))

    def best_plate(self, track_id: str) -> VotedPlate | None:
        """Return the confidence- & quality-weighted winning plate for `track_id`, or None."""
        obs = self._observations.get(str(track_id), [])
        if not obs:
            return None

        weights: dict[str, float] = defaultdict(float)
        raw_conf_sums: dict[str, float] = defaultdict(float)
        counts: dict[str, int] = defaultdict(int)
        best_obs: dict[str, VoteObservation] = {}
        char_obs: list[tuple[str, float]] = []
        total_weight = 0.0

        for item in obs:
            compact = item.normalized.replace(" ", "")
            has_alpha = any(ch.isalpha() for ch in compact)
            has_digit = any(ch.isdigit() for ch in compact)
            # Quality multiplier gently boosts sharper, bigger, higher-detector-conf frames
            q_mult = 0.65 + 0.35 * min(1.5, item.frame_quality)
            base_w = item.confidence * q_mult
            eff_weight = base_w if (has_alpha and has_digit and len(compact) >= 5) else base_w * 0.45
            weights[item.normalized] += eff_weight
            raw_conf_sums[item.normalized] += item.confidence
            counts[item.normalized] += 1
            total_weight += eff_weight
            if has_alpha and has_digit and len(compact) >= 5:
                char_obs.append((compact, eff_weight))
            prev = best_obs.get(item.normalized)
            if prev is None or (item.confidence * item.frame_quality) > (prev.confidence * prev.frame_quality):
                best_obs[item.normalized] = item

        char_consensus = _weighted_char_consensus(char_obs)
        # If char-by-char consensus beats every single plate when readings disagree, boost it slightly
        whole_winner = max(weights.items(), key=lambda kv: (kv[1], counts[kv[0]]))[0]
        if char_consensus and char_consensus != whole_winner:
            c_weight = weights.get(char_consensus, 0.0)
            # Only adopt char consensus directly when >= 2 readings contributed to that length
            same_len_count = sum(1 for t, _ in char_obs if len(t) == len(char_consensus))
            if same_len_count >= 3 and c_weight >= weights[whole_winner] * 0.50:
                winner = char_consensus
            else:
                winner = whole_winner
        else:
            winner = whole_winner

        win_weight = weights.get(winner, weights[whole_winner])
        win_count = counts.get(winner, 0)
        win_obs = best_obs.get(winner, best_obs[whole_winner])
        avg_win_conf = (raw_conf_sums[winner] / max(1, win_count)) if win_count > 0 else win_obs.confidence
        share = win_weight / max(1e-6, total_weight)
        combined_conf = round(max(0.0, min(1.0, 0.55 * avg_win_conf + 0.45 * share)), 4)

        return VotedPlate(
            normalized=winner,
            raw_text=win_obs.raw_text,
            confidence=combined_conf,
            total_weight=round(win_weight, 4),
            vote_count=max(1, win_count),
            total_observations=len(obs),
            method=win_obs.method,
            char_consensus=char_consensus,
            all_tallies={k: round(v, 4) for k, v in sorted(weights.items(), key=lambda kv: kv[1], reverse=True)},
        )

    def clear(self, track_id: str | None = None) -> None:
        if track_id is None:
            self._observations.clear()
        else:
            self._observations.pop(str(track_id), None)
