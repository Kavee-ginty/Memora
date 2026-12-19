"""Populate the AI and learning panels with labeled synthetic activity."""

import time

from memora.core.export import monitoring
from memora.core.telemetry import record_learning_event
from memora.modules.ingestion.extraction import DeterministicExtractionProvider


def main():
    provider = DeterministicExtractionProvider()
    with monitoring("worker"):
        for _ in range(30):
            provider.extract(
                manual_text="Force F = m * a. Acceleration is measured in m/s^2.",
                file_bytes=None,
                media_type=None,
                declared_name=None,
                aliases=[],
            )
            for source in ("expert_verified", "ai_generated"):
                record_learning_event(
                    mission_type="daily",
                    source_class=source,
                    outcome_band="correct",
                )
            time.sleep(5)


if __name__ == "__main__":
    main()
