import type { Point, Switch, Way } from "~/types/rail";

// Saved slip switches are anchored at port A, not at their centre.
export function resolveSwitch(p: Switch): Switch {
  if (p.routes?.length || !p.label) return p;
  const slip = [101, 102, 103, 154, 155, 156].includes(p.kind) && p.paths === 4;
  const wye = [95, 96, 97, 108, 109, 110].includes(p.kind) && p.paths === 2;
  if (!slip && !wye) return p;
  const yaw = (p.yaw * Math.PI) / 180;
  const s = Math.sin(yaw),
    c = Math.cos(yaw);
  const at = (side: number, forward: number): Point => ({
    x: p.x + side * c - forward * s,
    z: p.z - side * s - forward * c,
  });
  if (wye)
    return {
      ...p,
      routes: [
        { ...at(1.695, 25.235), name: "Links" },
        { ...at(-1.695, 25.235), name: "Rechts" },
      ],
    };
  const offset = p.kind >= 154 ? -2 : 2;
  const a = at(0, 0),
    b = at(-offset, 3.855),
    end = at(0, 25.6),
    d = at(offset, 21.745);
  const centre = at(0, 12.8);
  // State order matches backend/shuttle.py: legacy paths 0, 2, 3, 1.
  const routes: Way[] = [
    { ...end, from: a, name: "A – C" },
    { ...d, from: a, via: centre, name: "A – D" },
    { ...end, from: b, via: centre, name: "B – C" },
    { ...d, from: b, name: "B – D" },
  ];
  return { ...p, ...centre, routes, slipPorts: [a, b, end, d] };
}
