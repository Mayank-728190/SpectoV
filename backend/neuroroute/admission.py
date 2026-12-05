"""Bounded, per-process sliding windows. Never trust client-supplied peer IDs."""

from collections import OrderedDict, deque
from math import ceil


class WindowLimiter:
    def __init__(self, count: int = 120, seconds: int = 60, max_peers: int = 1024) -> None:
        self.count, self.seconds, self.max_peers = count, seconds, max_peers
        self.peers: OrderedDict[str, deque[float]] = OrderedDict()

    def retry_after(self, peer: str, now: float) -> int:
        cutoff = now - self.seconds
        # Ordered by last admitted touch, so expired peers are a prefix.
        while self.peers:
            oldest = next(iter(self.peers.values()))
            if oldest[-1] > cutoff:
                break
            self.peers.popitem(last=False)
        window = self.peers.get(peer)
        if window is None:
            if len(self.peers) >= self.max_peers:
                return max(1, ceil(next(iter(self.peers.values()))[-1] - cutoff))
            window = self.peers[peer] = deque()
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= self.count:
            return max(1, ceil(window[0] - cutoff))
        window.append(now)
        self.peers.move_to_end(peer)
        return 0
