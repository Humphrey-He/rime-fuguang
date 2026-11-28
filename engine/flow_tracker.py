"""
2-second sliding-window CPM flow-state tracker with hysteresis,
key-repeat suppression, consecutive-backspace downgrade, and 1.2s cooldown.
"""

from collections import deque
import time


class FlowTracker:
    def __init__(self):
        self.window_sec = 2.0
        self.timestamps: deque[float] = deque()
        self.backspace_times: deque[float] = deque()

        self.stage = 1  # 1: 静谧午后 (<160), 2: 落笔生花 (160~280), 3: 灵感满溢 (>280 for 2s)
        self.cpm = 0.0
        self.high_speed_since: float | None = None
        self.last_activity_ts = 0.0

        # Smooth visual glow intensity [0..1] for Stage 2 and Stage 3
        self.stage2_alpha = 0.0
        self.stage3_alpha = 0.0
        self.cooldown_fade_end = 0.0

        # Anti-repeat tracking for held keys
        self._last_vk = None
        self._last_vk_ts = 0.0

    def is_auto_repeat(self, vk: int, now: float) -> bool:
        """Filter OS key-repeat flood when holding down a single key."""
        if vk == self._last_vk and (now - self._last_vk_ts) < 0.055:
            return True
        self._last_vk = vk
        self._last_vk_ts = now
        return False

    def record_key(self, vk: int, now: float) -> bool:
        """Record a positive typing keystroke; returns False if suppressed as auto-repeat."""
        if self.is_auto_repeat(vk, now):
            return False
        self.timestamps.append(now)
        self.last_activity_ts = now
        self.backspace_times.clear()
        self._recompute(now)
        return True

    def record_backspace(self, now: float):
        self.backspace_times.append(now)
        self.last_activity_ts = now
        while self.backspace_times and (now - self.backspace_times[0]) > 1.4:
            self.backspace_times.popleft()
        # Consecutive rapid backspaces step down flow stage cleanly
        if len(self.backspace_times) >= 3 and self.stage > 1:
            self.stage = max(1, self.stage - 1)
            self.high_speed_since = None
            self.backspace_times.clear()

    def _recompute(self, now: float):
        while self.timestamps and (now - self.timestamps[0]) > self.window_sec:
            self.timestamps.popleft()
        # CPM over 2-second sliding window
        count = len(self.timestamps)
        self.cpm = (count / self.window_sec) * 60.0

        # Hysteresis transitions
        if self.stage == 1:
            if self.cpm >= 160.0:
                self.stage = 2
                self.high_speed_since = now if self.cpm >= 280.0 else None
        elif self.stage == 2:
            if self.cpm >= 280.0:
                if self.high_speed_since is None:
                    self.high_speed_since = now
                elif (now - self.high_speed_since) >= 2.0:
                    self.stage = 3
            else:
                self.high_speed_since = None
                if self.cpm < 120.0:
                    self.stage = 1
        elif self.stage == 3:
            if self.cpm < 220.0:
                self.stage = 2
                self.high_speed_since = None

    def tick(self, now: float, dt: float) -> bool:
        """
        Advance flow state & smooth glow alphas.
        Returns True on the exact tick a Stage 2/3 -> Stage 1 cooldown triggers
        (so the caller can play the gentle music-box resolution chord).
        """
        triggered_cooldown = False
        if self.stage >= 2 and self.last_activity_ts > 0.0:
            idle = now - self.last_activity_ts
            if idle >= 1.2:
                self.stage = 1
                self.high_speed_since = None
                self.timestamps.clear()
                self.cpm = 0.0
                self.cooldown_fade_end = now + 0.6
                triggered_cooldown = True
            else:
                self._recompute(now)

        # Smoothly ease stage2_alpha and stage3_alpha (0.6s fade-out on cooldown)
        target2 = 1.0 if self.stage >= 2 else 0.0
        target3 = 1.0 if self.stage >= 3 else 0.0
        rate_up = min(1.0, dt * 3.5)
        rate_dn = min(1.0, dt / 0.6)

        self.stage2_alpha += (target2 - self.stage2_alpha) * (rate_up if target2 > self.stage2_alpha else rate_dn)
        self.stage3_alpha += (target3 - self.stage3_alpha) * (rate_up if target3 > self.stage3_alpha else rate_dn)
        if self.stage2_alpha < 0.005:
            self.stage2_alpha = 0.0
        if self.stage3_alpha < 0.005:
            self.stage3_alpha = 0.0

        return triggered_cooldown
