import type { Frame, Point, Plan } from "~/types/rail";
export function bezier(r: number[], t: number) {
  const u = 1 - t;
  const axis = (i: number) =>
    u ** 3 * r[i]! +
    3 * u * u * t * r[i + 2]! +
    3 * u * t * t * r[i + 4]! +
    t ** 3 * r[i + 6]!;
  return { x: axis(0), z: axis(1) };
}
const cell = 128;
const worldTile = 5120;
const geometries = new WeakMap<Plan, Geometry>();
export function geometryFor(plan: Plan) {
  let geometry = geometries.get(plan);
  if (!geometry) {
    geometry = new Geometry(plan);
    geometries.set(plan, geometry);
  }
  return geometry;
}
export class Geometry {
  private origin = { x: 0, z: 0 };
  private aligned = new WeakSet<Frame>();

  // SimulatedPosition uses Unity's moving origin. Saved track curves already
  // include ShiftX/ShiftY. Keep the precise vehicle centre, changing only tiles.
  alignVehicles(frame: Frame) {
    if (this.aligned.has(frame) || frame.sw.worldId !== this.plan.worldId)
      return;
    const cars = frame.trains.flatMap((train) => train.vehicles);
    const votes = new Map<string, { offset: Point; count: number }>();
    for (const car of cars) {
      for (const axle of car.axles ?? []) {
        if (!axle) continue;
        const anchor = this.at(axle.path, axle.distance, false, axle.reversed);
        if (!anchor) continue;
        const dx = anchor.x - car.position.x,
          dz = anchor.z - car.position.z;
        const x = Math.round(dx / worldTile) * worldTile;
        const z = Math.round(dz / worldTile) * worldTile;
        if (Math.hypot(dx - x, dz - z) > car.length + 2) continue;
        const key = x + "," + z;
        const vote = votes.get(key) ?? { offset: { x, z }, count: 0 };
        vote.count++;
        votes.set(key, vote);
        break;
      }
    }
    // All vehicles share one origin, including those on unmodelled switch paths.
    let best = 0;
    for (const vote of votes.values()) {
      if (vote.count > best) {
        this.origin = vote.offset;
        best = vote.count;
      }
    }
    for (const car of cars) {
      car.position.x += this.origin.x;
      car.position.z += this.origin.z;
    }
    this.aligned.add(frame);
  }
  bounds = [Infinity, Infinity, -Infinity, -Infinity];
  grid = new Map<string, Set<number>>();
  paths = new Map<
    string,
    { path: Path2D; coords: number[]; lengths: number[] }
  >();
  constructor(public plan: Plan) {
    plan.rails.forEach((r, i) => {
      const path = new Path2D();
      path.moveTo(r[0]!, r[1]!);
      path.bezierCurveTo(r[2]!, r[3]!, r[4]!, r[5]!, r[6]!, r[7]!);
      const xs = r.filter((_, k) => !(k % 2)),
        zs = r.filter((_, k) => k % 2);
      const a = Math.min(...xs),
        b = Math.min(...zs),
        c = Math.max(...xs),
        d = Math.max(...zs);
      const [x, z, X, Z] = this.bounds as [number, number, number, number];
      this.bounds = [
        Math.min(x, a),
        Math.min(z, b),
        Math.max(X, c),
        Math.max(Z, d),
      ];
      this.cells(a, b, c, d, (k) => {
        if (!this.grid.has(k)) this.grid.set(k, new Set());
        this.grid.get(k)!.add(i);
      });
      const lengths = [0];
      let prev = bezier(r, 0);
      for (let j = 1; j <= 48; j++) {
        const cur = bezier(r, j / 48);
        lengths.push(
          lengths[j - 1]! + Math.hypot(cur.x - prev.x, cur.z - prev.z),
        );
        prev = cur;
      }
      this.paths.set(plan.railIds[i]!, { path, coords: r, lengths });
    });
  }
  cells(a: number, b: number, c: number, d: number, fn: (key: string) => void) {
    for (let x = Math.floor(a / cell); x <= Math.floor(c / cell); x++)
      for (let z = Math.floor(b / cell); z <= Math.floor(d / cell); z++)
        fn(x + "," + z);
  }
  visible(a: number, b: number, c: number, d: number) {
    if ((c - a) * (d - b) > cell * cell * 3000)
      return new Set(this.plan.railIds);
    const ids = new Set<string>();
    this.cells(a, b, c, d, (k) =>
      this.grid.get(k)?.forEach((i) => ids.add(this.plan.railIds[i]!)),
    );
    return ids;
  }
  at(
    id: string,
    value: number,
    fraction = false,
    reversed = false,
  ): Point | undefined {
    const g = this.paths.get(id);
    if (!g) return;
    const l = g.lengths,
      d = fraction ? value * l[48]! : reversed ? l[48]! - value : value;
    let i = 1;
    while (i < 48 && l[i]! < d) i++;
    return bezier(
      g.coords,
      (i -
        1 +
        Math.min(1, Math.max(0, (d - l[i - 1]!) / (l[i]! - l[i - 1]! || 1)))) /
        48,
    );
  }
}
