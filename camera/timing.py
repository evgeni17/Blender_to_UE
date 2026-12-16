"""Exact frame-to-tick conversion for the camera publication format."""

from math import gcd

FRAME_MIN = -(2**31)
FRAME_MAX = 2**31 - 1
DEFAULT_TICK_RATE = 24000


def sequencer_timing(numerator: int, denominator: int, start_frame: int, end_frame_exclusive: int) -> tuple[int, int]:
    """Return ticks per second and ticks per source frame for a new sequence."""
    if not (1 <= numerator <= FRAME_MAX and 1 <= denominator <= FRAME_MAX):
        raise ValueError("FPS numerator and denominator must be positive int32 values")
    if gcd(numerator, denominator) != 1:
        raise ValueError("FPS must be reduced to lowest terms")
    if not FRAME_MIN <= start_frame < end_frame_exclusive <= FRAME_MAX:
        raise ValueError("The range must be nonempty and fit in signed int32 frames")

    for tick_rate in (DEFAULT_TICK_RATE, numerator):
        if tick_rate % numerator:
            continue
        ticks_per_frame = (tick_rate // numerator) * denominator
        start_tick = start_frame * ticks_per_frame
        end_tick = end_frame_exclusive * ticks_per_frame
        if FRAME_MIN <= start_tick and end_tick <= FRAME_MAX and end_tick - start_tick <= FRAME_MAX:
            return tick_rate, ticks_per_frame

    raise ValueError("The range overflows Sequencer's signed int32 tick range")
