import type { Frame, Plan } from "~/types/rail";
import { resolveSwitch } from "../renderer/switches";
export const endpoint = "http://127.0.0.1:65003/api/v1/";
export async function readPlan(): Promise<Plan> {
  const res = await fetch("/plan", {
    cache: "no-store",
    signal: AbortSignal.timeout(20000),
  });
  if (!res.ok) throw Error("Kein lesbarer Spielstand");
  const p = await res.json();
  if (!Array.isArray(p.rails) || !p.rails.length)
    throw Error("Keine Gleise im Spielstand");
  p.stations ??= [
    ...new Map(
      p.routes.flatMap((r: { stops: { id: string; x: number }[] }) =>
        r.stops.filter((s) => s.x != null).map((s) => [s.id, s]),
      ),
    ).values(),
  ];
  p.points = p.points.map(resolveSwitch);
  return p;
}
export async function post(
  f: Frame,
  route: "drive" | "switches" | "shuttle",
  body: object,
) {
  if (!f.sw.key || Date.now() - f.timestamp > 1500)
    throw Error("Keine aktuellen Steuerdaten");
  const r = await fetch(endpoint + route, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Rails-Key": f.sw.key },
    body: JSON.stringify({ ...body, worldId: f.sw.worldId }),
    signal: AbortSignal.timeout(4000),
  });
  const data = await r.json();
  if (!r.ok) throw Error(data.message);
  return data.message as string;
}
