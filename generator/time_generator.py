"""
Time Generator - Generates sequential timestamps for alarm events.
Handles time progression across Episodes and Steps.
"""

from datetime import datetime, timedelta
import random
from typing import List, Optional


class TimeGenerator:
    """
    Generates sequential timestamps with configurable step intervals.
    """

    def __init__(self, start_time_str: str, step_intervals: List[int],
                 seed: Optional[int] = None):
        """
        Initialize the time generator.

        Args:
            start_time_str: Starting time in "YYYY/MM/DD HH:MM" format
            step_intervals: List of possible step intervals in hours
            seed: Random seed for reproducibility (builds an internal
                ``random.Random(seed)``; None falls back to the global
                ``random`` module — legacy behavior)
        """
        self.current_time = datetime.strptime(start_time_str, "%Y/%m/%d %H:%M")
        self.step_intervals = step_intervals
        self.initial_time = self.current_time
        self.rng = random.Random(seed) if seed is not None else random

    def next_step_time(self) -> datetime:
        """
        Generate the next step time by adding a random interval.

        Returns:
            Next timestamp as datetime object
        """
        # Choose random interval from options
        interval_hours = self.rng.choice(self.step_intervals)
        self.current_time += timedelta(hours=interval_hours)
        return self.current_time

    @staticmethod
    def format_time(dt: datetime) -> str:
        """
        Format datetime to required string format.

        Args:
            dt: Datetime object

        Returns:
            Formatted string: "YYYY/MM/DD HH:MM"
        """
        return dt.strftime("%Y/%m/%d %H:%M")

    def reset(self):
        """Reset to initial time."""
        self.current_time = self.initial_time


if __name__ == "__main__":
    # Test time generator
    print("Testing TimeGenerator")
    print("=" * 50)

    time_gen = TimeGenerator("2025/3/5 10:15", [6, 12, 72])

    print(f"Start time: {TimeGenerator.format_time(time_gen.current_time)}")

    for i in range(10):
        next_time = time_gen.next_step_time()
        print(f"Step {i+1}: {TimeGenerator.format_time(next_time)}")
