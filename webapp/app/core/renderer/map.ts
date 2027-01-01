import { geometryFor, type Geometry } from "./geometry";
import {
  key,
  stateOf,
  type Camera,
  type Frame,
  type Item,
  type Plan,
  type Point,
  type View,
} from "~/types/rail";
import type { Feed } from "../live/feed";
type Ctx = CanvasRenderingContext2D;
type Hit = {
  x: number;
  y: number;
  w: number;
  h: number;
  item?: Item;
  tip?: string;
};
function line(c: Ctx, x: number, y: number, u: number, v: number) {
  c.beginPath();
  c.moveTo(x, y);
  c.lineTo(u, v);
  c.stroke();
}
function box(c: Ctx, x: number, y: number, w: number, h: number, r: number) {
  c.beginPath();
  c.roundRect(x, y, w, h, r);
  c.fill();
  c.stroke();
}
function color(model = "", engine = false) {
  if (engine) return "#3b82f6";
  if (/coach|passanger|passenger|person/i.test(model)) return "#10b981";
  if (/tank|cistern/i.test(model)) return "#8b5cf6";
  if (/flat|flach|platform/i.test(model)) return "#64748b";
  if (/box|closed|covered|silo|geschlossen/i.test(model)) return "#f59e0b";
  if (/open|gondola|hopper|hooper|dump|offener/i.test(model)) return "#a87852";
  return "#cbd5e1";
}
export class RailMap {
  geo: Geometry;
  camera: Camera = { x: 0, z: 0, scale: 1 };
  w = 1;
  h = 1;
  ratio = 1;
  dirty = true;
  changed = true;
  base: Ctx;
  overlay: Ctx;
  motion: Ctx;
  fixed: Hit[] = [];
  moving: Hit[] = [];
  visible = new Set<string>();
  items: Item[] = [];
  frame?: Frame;
  stats = { fps: 0, ms: 0, cars: 0, rails: 0 };
  ticks = 0;
  last = 0;
  ink = "";
  paper = "";
  rail = "";
  accent = "";
  constructor(
    public plan: Plan,
    canvases: HTMLCanvasElement[],
    public feed: Feed,
    public view: View,
  ) {
    this.geo = geometryFor(plan);
    this.base = canvases[0]!.getContext("2d")!;
    this.overlay = canvases[1]!.getContext("2d")!;
    this.motion = canvases[2]!.getContext("2d")!;
    this.resize();
    const saved = localStorage.getItem("camera." + plan.worldId);
    this.fit();
    if (saved) {
      try {
        const camera = JSON.parse(saved);
        if (
          [camera.x, camera.z, camera.scale].every(Number.isFinite) &&
          camera.scale > 0
        )
          this.camera = camera;
      } catch {
        localStorage.removeItem("camera." + plan.worldId);
      }
    }
  }
  resize() {
    const el = this.base.canvas;
    this.w = el.clientWidth || 1;
    this.h = el.clientHeight || 1;
    this.ratio = Math.min(3, devicePixelRatio);
    for (const { canvas } of [this.base, this.overlay, this.motion]) {
      canvas.width = this.w * this.ratio;
      canvas.height = this.h * this.ratio;
    }
    this.dirty = true;
  }
  fit() {
    const [x, z, X, Z] = this.geo.bounds as [number, number, number, number];
    this.camera = {
      x: (x + X) / 2,
      z: (z + Z) / 2,
      scale: Math.min(this.w / (X - x || 1), this.h / (Z - z || 1)) * 0.88,
    };
    this.dirty = true;
  }
  screen(p: Point) {
    const a = this.camera;
    return [
      (p.x - a.x) * a.scale + this.w / 2,
      (a.z - p.z) * a.scale + this.h / 2,
    ] as const;
  }
  world(x: number, y: number) {
    const a = this.camera;
    return {
      x: a.x + (x - this.w / 2) / a.scale,
      z: a.z - (y - this.h / 2) / a.scale,
    };
  }
  zoom(k: number, x = this.w / 2, y = this.h / 2) {
    const p = this.world(x, y),
      a = this.camera;
    a.scale = Math.max(0.005, Math.min(50, a.scale * k));
    const q = this.world(x, y);
    a.x += p.x - q.x;
    a.z += p.z - q.z;
    this.dirty = true;
  }
  center(p: Point, scale = this.camera.scale) {
    this.camera = { x: p.x, z: p.z, scale };
    this.dirty = true;
  }
  hit(x: number, y: number) {
    for (const list of [this.moving, this.fixed])
      for (let i = list.length - 1; i >= 0; i--) {
        const h = list[i]!;
        if (Math.abs(h.x - x) <= h.w / 2 && Math.abs(h.y - y) <= h.h / 2)
          return h;
      }
  }
  clear(c: Ctx) {
    c.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    c.clearRect(0, 0, this.w, this.h);
    c.font = '600 12px "Inter Variable", sans-serif';
    c.textBaseline = "middle";
    c.lineCap = "round";
    c.lineJoin = "round";
  }
  label(c: Ctx, text: string, x: number, y: number, border = this.rail) {
    const w = c.measureText(text).width + 16;
    c.fillStyle = this.paper;
    c.strokeStyle = border;
    c.lineWidth = 1;
    box(c, x - w / 2, y - 11, w, 22, 6);
    c.fillStyle = this.ink;
    c.fillText(text, x - w / 2 + 8, y);
    return w;
  }
  paintBase() {
    const c = this.base,
      l = this.view.layers,
      s = this.camera.scale,
      style = getComputedStyle(c.canvas);
    this.ink = style.getPropertyValue("--text");
    this.paper = style.getPropertyValue("--paper");
    this.rail = style.getPropertyValue("--rail");
    this.accent = style.getPropertyValue("--accent");
    this.clear(c);
    if (l.grid) {
      const step = s * 2 ** Math.ceil(Math.log2(18 / s)),
        [x, y] = this.screen({ x: 0, z: 0 });
      c.fillStyle = style.getPropertyValue("--grid");
      for (let i = x % step; i < this.w; i += step)
        for (let j = y % step; j < this.h; j += step)
          c.fillRect(i, j, 1.5, 1.5);
    }
    const a = this.world(-30, this.h + 30),
      b = this.world(this.w + 30, -30);
    this.visible = this.geo.visible(a.x, a.z, b.x, b.z);
    this.stats.rails = this.visible.size;
    if (!l.rails) return;
    const [x, y] = this.screen({ x: 0, z: 0 });
    c.save();
    c.translate(x, y);
    c.scale(s, -s);
    c.lineWidth = this.width / s;
    c.strokeStyle = this.rail;
    for (const id of this.visible) c.stroke(this.geo.paths.get(id)!.path);
    for (const p of this.plan.points)
      if (p.ports?.length === 4)
        for (const i of [0, 2]) {
          const a = p.ports[i]!,
            b = p.ports[i + 1]!;
          line(c, a.x, a.z, b.x, b.z);
        }
    c.restore();
  }
  get width() {
    return Math.min(5, Math.max(1.7, this.camera.scale * 0.65));
  }
  paintLive() {
    const c = this.overlay,
      { dev, debug, selected, mode, layers: l, hover } = this.view,
      s = this.camera.scale;
    this.clear(c);
    this.fixed = [];
    const obs = this.frame?.observation,
      colors = new Map<string, string>();
    const taken = new Set(obs?.trains.flatMap((t) => t.occupied));
    if (l.routes)
      for (const job of this.frame?.sw.shuttles ?? []) {
        const active = this.items.some(
          (i) => key(i) === selected && i.job === job,
        );
        if (mode === "all" || active)
          for (const id of job.path)
            colors.set(id, job.conflict ? "#f97316" : "#3b82f6");
        if (mode !== "selected" || active)
          for (const id of [...job.claims, ...job.reserved])
            colors.set(id, "#16a34a");
      }
    const tint = (id: string, parent = id) => {
      const mark = l.blocks && obs?.marks[id];
      if (mark === "occupied" || (l.blocks && taken.has(obs?.blocks[id] ?? "")))
        return "#ef4444";
      if (mark === "conflict" || mark === "wreck") return "#f97316";
      return colors.get(parent);
    };
    if (l.rails)
      for (const id of this.visible) {
        const cuts = l.blocks ? obs?.cuts[id] : undefined;
        const segments = [{ fraction: 0, after: id }, ...(cuts ?? [])];
        segments.forEach((v, i) => {
          const stroke = tint(v.after, id);
          if (!stroke) return;
          const end = segments[i + 1]?.fraction ?? 1;
          c.strokeStyle = stroke;
          c.lineWidth = this.width + 0.6;
          c.beginPath();
          for (let n = 0; n <= 32; n++) {
            const pos = this.geo.at(
              id,
              v.fraction + ((end - v.fraction) * n) / 32,
              true,
            )!;
            c.lineTo(...this.screen(pos));
          }
          c.stroke();
        });
        if (dev && (debug.rail || debug.block)) {
          const [x, y] = this.screen(this.geo.at(id, 0.5, true)!);
          this.label(
            c,
            [debug.rail ? id : "", debug.block ? obs?.blocks[id] : ""]
              .filter(Boolean)
              .join(" · ") || "—",
            x,
            y,
          );
        }
      }
    for (const i of this.items) {
      if (i.train) continue;
      const [x, y] = this.screen(i),
        focus = key(i) === selected || key(i) === hover;
      if (x < -180 || x > this.w + 180 || y < -90 || y > this.h + 90) continue;
      if (i.point) {
        const p = i.point,
          active = stateOf(p, this.frame);
        if (l.rails) {
          const drawRoute = (j: number) => {
            const r = p.routes[j];
            if (!r) return;
            c.lineWidth = this.width;
            c.strokeStyle = tint(p.id) ?? this.rail;
            // Round caps extend into the gap by half the stroke width at each end.
            if (l.branches && j !== active)
              c.setLineDash([4, Math.max(5, c.lineWidth + 3)]);
            c.beginPath();
            c.moveTo(...this.screen(r.from ?? p));
            if (r.via)
              c.quadraticCurveTo(...this.screen(r.via), ...this.screen(r));
            else c.lineTo(...this.screen(r));
            c.stroke();
            c.setLineDash([]);
          };
          for (let j = 0; j < p.routes.length; j++)
            if (j !== active) drawRoute(j);
          drawRoute(active);
        }
        if (!l.points || (s < 0.65 && !focus)) continue;
        c.fillStyle = this.paper;
        c.strokeStyle = focus ? this.accent : this.ink;
        c.lineWidth = 1.5;
        c.beginPath();
        c.arc(x, y, focus ? 6 : 4, 0, Math.PI * 2);
        c.fill();
        c.stroke();
        if ((dev && debug.switch) || focus || (l.numbers && s >= 3))
          this.label(c, dev && debug.switch ? i.id : i.name, x, y - 21);
        this.fixed.push({ x, y, w: 17, h: 17, item: i });
      } else if (i.station && l[i.station.category ?? "stations"]) {
        c.strokeStyle = focus ? this.accent : this.ink;
        c.fillStyle = this.paper;
        c.lineWidth = 1.6;
        if (
          !focus &&
          this.fixed.some(
            (h) =>
              h.item?.station &&
              Math.abs(h.x - x) < h.w / 2 + 12 &&
              Math.abs(h.y - y) < 22,
          )
        )
          continue;
        if (i.station.category) {
          c.beginPath();
          c.moveTo(x - 9, y + 7);
          c.lineTo(x - 9, y - 4);
          if (i.station.category === "industry") {
            c.lineTo(x - 3, y);
            c.lineTo(x - 3, y - 5);
            c.lineTo(x + 3, y);
            c.lineTo(x + 4, y - 8);
            c.lineTo(x + 8, y - 8);
          } else {
            c.lineTo(x, y - 9);
            c.lineTo(x + 9, y - 4);
          }
          c.lineTo(x + 9, y + 7);
          c.closePath();
          c.fill();
          c.stroke();
          line(c, x - 4, y + 3, x + 4, y + 3);
        } else {
          box(c, x - 8, y - 8, 16, 15, 4);
          line(c, x - 4, y - 3, x + 4, y - 3);
          line(c, x - 4, y + 2, x + 4, y + 2);
          line(c, x - 4, y + 7, x - 7, y + 10);
          line(c, x + 4, y + 7, x + 7, y + 10);
        }
        let w = 20;
        if (l.labels && (s >= 0.55 || focus)) {
          c.fillStyle = this.ink;
          c.strokeStyle = this.paper;
          c.lineWidth = 4;
          c.strokeText(i.name, x + 13, y);
          c.fillText(i.name, x + 13, y);
          w += c.measureText(i.name).width + 5;
        }
        this.fixed.push({ x: x + w / 2 - 10, y, w, h: 22, item: i });
      }
    }
    if (l.signals && s >= 1)
      for (const sig of this.frame?.sw.signals ?? []) {
        const point = this.plan.signalPositions?.[sig.id];
        if (!point) continue;
        const [x, y] = this.screen(point);
        if (x < 0 || x > this.w || y < 0 || y > this.h) continue;
        const light: Record<string, string> = {
          Green: "#4ade80",
          Red: "#f87171",
          Orange: "#fbbf24",
          Blue: "#38bdf8",
        };
        c.save();
        c.translate(x, y);
        c.rotate(-point.angle);
        if (hover === "signal:" + sig.id) c.scale(1.45, 1.45);
        c.fillStyle = c.strokeStyle = "#334155";
        box(c, -8, -4, 16, 8, 4);
        for (const n of [0, 1]) {
          c.fillStyle =
            n === Number(sig.state === "Green")
              ? (light[sig.state] ?? "#64748b")
              : "#64748b";
          c.beginPath();
          c.arc(n * 7 - 3.5, 0, 2.7, 0, 7);
          c.fill();
        }
        c.fillStyle = "#334155";
        c.beginPath();
        c.moveTo(7, -3);
        c.lineTo(12, 0);
        c.lineTo(7, 3);
        c.fill();
        c.restore();
        if (l.signalIds) this.label(c, sig.id, x, y - 19);
        this.fixed.push({ x, y, w: 20, h: 10, tip: sig.id });
      }
  }
  paintCars(alpha: number) {
    const c = this.motion,
      { layers: l, selected, hover, debug, dev } = this.view;
    this.clear(c);
    this.moving = [];
    this.stats.cars = 0;
    const prev = new Map(
      this.feed.previous?.trains.flatMap((t) =>
        t.vehicles.map((v) => [v.id, v] as const),
      ),
    );
    const labels: Hit[] = [];
    for (const item of this.items
      .filter((i) => i.train)
      .sort(
        (a, b) => Number(key(b) === selected) - Number(key(a) === selected),
      )) {
      if (!item.train) continue;
      const focus = selected === key(item) || hover === key(item);
      const tags: { x: number; y: number; name: string }[] = [];
      for (const v of item.train.vehicles) {
        const p = v.position,
          b = prev.get(v.id)?.position ?? p;
        const pos = {
          x: b.x + (p.x - b.x) * alpha,
          z: b.z + (p.z - b.z) * alpha,
        };
        const [x, y] = this.screen(pos);
        const w = Math.max(5, v.length * this.camera.scale - 1),
          h = Math.min(22, Math.max(4, this.camera.scale * 2.7));
        if (x < -w || y < -w || x > this.w + w || y > this.h + w) continue;
        if (
          l.names &&
          v.locomotiveName &&
          x >= 0 &&
          x <= this.w &&
          y >= 0 &&
          y <= this.h
        )
          tags.push({ x, y, name: v.locomotiveName });
        this.stats.cars++;
        if (!l.cars) continue;
        const [a, d] =
          v.axles?.map(
            (q) => q && this.geo.at(q.path, q.distance, false, q.reversed),
          ) ?? [];
        const angle =
          a && d
            ? Math.atan2(a.z - d.z, d.x - a.x)
            : Math.atan2(b.z - p.z, p.x - b.x);
        c.save();
        c.translate(x, y);
        c.rotate(angle);
        c.fillStyle = color(v.model, !!v.locomotiveName);
        c.strokeStyle = focus ? this.accent : "#334155";
        c.lineWidth = focus ? 2 : 1;
        box(c, -w / 2, -h / 2, w, h, Math.min(3, w / 2));
        c.restore();
        this.moving.push({
          item,
          x,
          y,
          w: Math.abs(w * Math.cos(angle)) + h + 4,
          h: Math.abs(w * Math.sin(angle)) + h + 4,
        });
        if (dev && debug.vehicle) this.label(c, String(v.id), x, y + 20);
      }
      for (const { x, y, name } of tags) {
        const v = item.train.speedKmh;
        const text =
          name +
          "  " +
          (v < 0 ? "←" : v > 0 ? "→" : "·") +
          " " +
          Math.round(Math.abs(v)) +
          " km/h";
        const w = c.measureText(text).width + 16;
        const hit = {
          x: Math.min(this.w - w / 2, Math.max(w / 2, x)),
          y: y - 28,
          w,
          h: 22,
          item,
        };
        const free = [-28, 28, -54, 54].find(
          (dy) =>
            y + dy >= 12 &&
            y + dy <= this.h - 12 &&
            !this.fixed.some(
              (h) =>
                h.item?.station &&
                Math.abs(h.x - hit.x) < (h.w + w) / 2 + 4 &&
                Math.abs(h.y - y - dy) < 22,
            ) &&
            !labels.some(
              (h) =>
                Math.abs(h.x - hit.x) < (h.w + w) / 2 + 4 &&
                Math.abs(h.y - y - dy) < 25,
            ),
        );
        if (free === undefined && !focus) continue;
        hit.y = Math.max(12, Math.min(this.h - 12, y + (free ?? -28)));
        this.label(c, text, hit.x, hit.y, focus ? this.accent : this.rail);
        labels.push(hit);
      }
    }
    this.moving.push(...labels);
    if (dev && debug.hits) {
      c.strokeStyle = "#d946ef";
      c.lineWidth = 1;
      for (const h of [...this.fixed, ...this.moving])
        c.strokeRect(h.x - h.w / 2, h.y - h.h / 2, h.w, h.h);
    }
  }
  draw(now: number) {
    const start = performance.now();
    const painted = this.dirty || this.changed || this.animating;
    if (this.dirty) this.paintBase();
    if (this.dirty || this.changed) this.paintLive();
    const alpha = this.feed.alpha(now);
    if (this.dirty || this.changed || this.animating) this.paintCars(alpha);
    this.animating = alpha < 1;
    this.changed = this.dirty = false;
    this.ticks++;
    if (now - this.last >= 1000) {
      this.stats.fps = Math.round((1000 * this.ticks) / (now - this.last));
      this.ticks = 0;
      this.last = now;
    }
    if (painted) this.stats.ms = performance.now() - start;
  }
  animating = false;
}
