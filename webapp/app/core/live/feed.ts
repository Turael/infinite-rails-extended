import type { Frame } from "~/types/rail";
export class Feed {
  source?: EventSource;
  previous?: Frame;
  current?: Frame;
  arrived = 0;
  hz = 0;
  times: number[] = [];
  open(onFrame: (f: Frame) => void, offline: (reason: string) => void) {
    this.source?.close();
    const s = (this.source = new EventSource("/api/v1/events"));
    const disconnect = (reason: string) => {
      this.previous = undefined;
      this.current = undefined;
      this.times = [];
      offline(reason);
    };
    s.onerror = () => disconnect("Getrennt");
    s.onmessage = (e) => {
      const f: Frame | { offline: true; disconnected?: boolean } = JSON.parse(
        e.data,
      );
      if ("offline" in f) {
        disconnect(f.disconnected ? "Getrennt" : "Warte auf Spiel");
        return;
      }
      if (Date.now() - f.timestamp > 1500) {
        disconnect("Verzögert");
        return;
      }
      if (f.timestamp === this.current?.timestamp) return;
      this.previous =
        this.current &&
        this.current.sw.worldId === f.sw.worldId &&
        f.timestamp - this.current.timestamp < 1500 &&
        f.timestamp > this.current.timestamp
          ? this.current
          : undefined;
      this.current = f;
      this.arrived = performance.now();
      this.times = this.times.filter((t) => this.arrived - t < 1000);
      this.times.push(this.arrived);
      this.hz = this.times.length;
      onFrame(f);
    };
  }
  alpha(now: number) {
    return this.current && this.previous
      ? Math.min(
          1,
          Math.max(
            0,
            (now - this.arrived) /
              Math.max(1, this.current.timestamp - this.previous.timestamp),
          ),
        )
      : 1;
  }
  close() {
    this.source?.close();
  }
}
