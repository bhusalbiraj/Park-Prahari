"""Stage 5: Confidence-weighted multi-frame plate voting per tracked vehicle.

Single blurry video frames often misread one digit. Collecting readings across
many frames of the same tracked vehicle and weighting votes by OCR confidence
picks the most reliable normalised plate.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class VoteObservation:
    raw_text: str
    normalized: str
    confidence: float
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
    all_tallies: dict[str, float] = field(default_factory=dict)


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
    ) -> str:
        """Record one OCR reading for a tracked vehicle and return its normalised text."""
        norm = self._normalizer(raw_text)
        if not norm or confidence <= 0:
            return norm
        self._observations[str(track_id)].append(
            VoteObservation(
                raw_text=raw_text.strip(),
                normalized=norm,
                confidence=max(0.0, min(1.0, float(confidence))),
                method=method,
                variant=variant,
            )
        )
        return norm

    def observation_count(self, track_id: str) -> int:
        return len(self._observations.get(str(track_id), []))

    def best_plate(self, track_id: str) -> VotedPlate | None:
        """Return the confidence-weighted winning plate for `track_id`, or None."""
        obs = self._observations.get(str(track_id), [])
        if not obs:
            return None

        weights: dict[str, float] = defaultdict(float)
        counts: dict[str, int] = defaultdict(int)
        best_obs: dict[str, VoteObservation] = {}
        total_weight = 0.0

        for item in obs:
            # Give slight voting penalty to digit-only or letter-only fragments (e.g. '1000' vs '8AEQOOO')
            compact = item.normalized.replace(" ", "")
            has_alpha = any(ch.isalpha() for ch in compact)
            has_digit = any(ch.isdigit() for ch in compact)
            eff_weight = item.confidence if (has_alpha and has_digit and len(compact) >= 5) else item.confidence * 0.45
            weights[item.normalized] += eff_weight
            counts[item.normalized] += 1
            total_weight += eff_weight
            prev = best_obs.get(item.normalized)
            if prev is None or item.confidence > prev.confidence:
                best_obs[item.normalized] = item

        winner = max(weights.items(), key=lambda kv: (kv[1], counts[kv[0]]))[0]
        win_weight = weights[winner]
        win_count = counts[winner]
        win_obs = best_obs[winner]
        # Average confidence of the winning plate blended with its share of total vote weight
        avg_win_conf = win_weight / max(1, win_count)
        share = win_weight / max(1e-6, total_weight)
        combined_conf = round(max(0.0, min(1.0, 0.55 * avg_win_conf + 0.45 * share)), 4)

        return VotedPlate(
            normalized=winner,
            raw_text=win_obs.raw_text,
            confidence=combined_conf,
            total_weight=round(win_weight, 4),
            vote_count=win_count,
            total_observations=len(obs),
            method=win_obs.method,
            all_tallies={k: round(v, 4) for k, v in sorted(weights.items(), key=lambda kv: kv[1], reverse=True)},
        )

    def clear(self, track_id: str | None = None) -> None:
        if track_id is None:
            self._observations.clear()
        else:
            self._observations.pop(str(track_id), None)
