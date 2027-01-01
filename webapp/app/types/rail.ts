export type Point = { x: number; z: number };
export type Camera = Point & { scale: number };
export type Way = Point & { name: string; from?: Point; via?: Point };
export type Switch = Point & {
  kind: number;
  paths: number;
  yaw: number;
  slipPorts?: Point[];
  id: string;
  label: string;
  state: number;
  routes: Way[];
  ports?: Point[];
};
export type Station = Point & {
  id: string;
  name: string;
  category?: "industry" | "depot";
};
export type Plan = {
  name: string;
  worldId: number;
  rails: number[][];
  railIds: string[];
  points: Switch[];
  stations: Station[];
  signalPositions: Record<string, Point & { angle: number }>;
  models: Record<string, number>;
  saved: string;
};
export type Car = {
  id: string;
  position: Point;
  length: number;
  model?: string;
  locomotiveName?: string;
  axles?: ({ path: string; distance: number; reversed: boolean } | null)[];
  brakePressureRaw?: number;
};
export type Cab = {
  id: string;
  customName?: string | null;
  model?: string;
  session: string | null;
  gear: number;
  power: number;
  brake: number;
  running: boolean;
};
export type Train = { speedKmh: number; vehicles: Car[] };
export type Job = {
  id: string;
  state: string;
  target: string;
  distance: number;
  claims: string[];
  reserved: string[];
  path: string[];
  message: string;
  conflict: unknown;
};
export type Frame = {
  timestamp: number;
  trains: Train[];
  sw: {
    worldId: number;
    hour?: number;
    control?: boolean;
    states: Record<string, number>;
    counts: Record<string, number>;
    cabs: Cab[];
    events: { line: string }[];
    result?: { nonce: string; status: string };
    shuttles: Job[];
    signals?: { id: string; state: string; name?: string }[];
    source?: string;
    industries?: (Point & { type: string })[];
  };
  observation?: {
    marks: Record<string, string>;
    blocks: Record<string, string>;
    cuts: Record<string, { fraction: number; after: string }[]>;
    trains: { occupied: string[] }[];
  };
};
export type Item = Point & {
  kind: "train" | "station" | "switch";
  id: string;
  name: string;
  train?: Train;
  cab?: Cab;
  station?: Station;
  point?: Switch;
  job?: Job;
};
export const defaults = {
  grid: true,
  rails: true,
  blocks: true,
  routes: true,
  points: true,
  numbers: false,
  branches: true,
  signals: true,
  signalIds: false,
  cars: true,
  names: true,
  stations: true,
  industry: true,
  depot: true,
  labels: true,
};
export const diagnostics = {
  rail: false,
  block: false,
  vehicle: false,
  switch: false,
  hits: false,
};
export type Layers = typeof defaults;
export type Debug = typeof diagnostics;
export type View = {
  layers: Layers;
  debug: Debug;
  dev: boolean;
  mode: string;
  selected: string;
  hover: string;
  dark: boolean;
};
export function key(i?: Item) {
  return i ? i.kind + ":" + i.id : "";
}
export function objects(plan: Plan, frame?: Frame): Item[] {
  const items: Item[] = [];
  for (const point of plan.points)
    if (point.routes?.length)
      items.push({ ...point, point, name: point.label, kind: "switch" });
  for (const station of plan.stations)
    items.push({ ...station, station, kind: "station" });
  const industryNames: Record<string, string> = {
    FreightDepotBuilding: "Güterdepot",
    Crane: "Kran",
    Oil_pump_jack: "Ölpumpe",
    Coal_mine: "Kohlebergwerk",
    LoggingCamp: "Holzfällerlager",
    Refinery: "Raffinerie",
    Water_pump: "Wasserpumpe",
  };
  for (const site of frame?.sw.industries ?? []) {
    const station: Station = {
      ...site,
      id: site.type + ":" + site.x + ":" + site.z,
      name: industryNames[site.type] ?? site.type,
      category: site.type.includes("Depot") ? "depot" : "industry",
    };
    items.push({ ...station, station, kind: "station" });
  }
  const cabs = new Map(frame?.sw.cabs.map((c) => [c.id, c]));
  for (const train of frame?.trains ?? []) {
    for (const v of train.vehicles) {
      v.model ??= savedModel(plan.models?.[v.id]);
      const cab = cabs.get(String(v.id));
      const model = cab?.model || v.model;
      v.locomotiveName =
        cab || /^(locomotive|lokomotive)/i.test(model ?? "")
          ? cab?.customName?.trim() ||
            locomotiveModel(model) ||
            "Lok " + v.id
          : undefined;
    }
    const first = train.vehicles[0];
    if (!first) continue;
    const cab = frame?.sw.cabs.find((c) =>
      train.vehicles.some((v) => String(v.id) === c.id),
    );
    const id = cab?.id ?? String(first.id);
    items.push({
      ...first.position,
      id,
      kind: "train",
      train,
      cab,
      name:
        train.vehicles.find((v) => String(v.id) === id)?.locomotiveName ||
        train.vehicles.find((v) => v.locomotiveName)?.locomotiveName ||
        "Zug " + id,
      job: frame?.sw.shuttles.find((j) => j.id === id),
    });
  }
  return items;
}
export function stateOf(p: Switch, frame?: Frame) {
  return frame?.sw.states[p.id] ?? p.state;
}
export function locked(p: Switch, frame?: Frame) {
  if (
    !frame?.sw.control ||
    frame.sw.states[p.id] === undefined ||
    !frame.sw.counts[p.id]
  )
    return "Keine Live-Steuerung";
  const job = frame.sw.shuttles.find((j) => j.reserved.includes(p.id));
  if (job) return "Reserviert durch Zug " + job.id;
  if (
    ["occupied", "conflict", "wreck"].includes(
      frame.observation?.marks[p.id] ?? "",
    )
  )
    return "Belegt oder gesperrt";
  return "";
}

// TrainEntityType values in the Infinite Rails 0.8.2 save format.
const locomotiveTypes: Record<number, string> = {
  0: "Locomotive_702_Diesel",
  8: "Locomotive_08_Diesel",
  9: "Locomotive_ChME3_Diesel",
  11: "Locomotive_V100_Diesel",
  19: "Locomotive_Handcar_Man",
  20: "Locomotive_V60_Diesel",
  21: "Locomotive_754_Diesel",
  23: "Locomotive_T435_Diesel",
  37: "Locomotive_Class40_Diesel",
  40: "Locomotive_BR80_Steam",
  41: "Locomotive_BR95_Steam",
};

function locomotiveModel(model?: string) {
  const code = model?.match(/^Locomotive_(.+)_(Diesel|Steam|Man)$/i)?.[1];
  if (code === "08") return "Class 08";
  // German TrainType labels include nicknames absent from the model IDs.
  if (code === "Handcar") return "Hebeldraisine";
  if (code === "702") return '702 "Schweinchen"';
  if (code === "754") return '754 "Brejlovec"';
  if (code === "T435") return 'T 435 "Hektor"';
  if (code === "Class40") return 'Class 40 "Whistler"';
  return code?.replace(/^(Class|BR)(\d+)/, "$1 $2");
}

function savedModel(kind?: number) {
  if (kind === undefined) return;
  if (locomotiveTypes[kind]) return locomotiveTypes[kind];
  if ([1, 2, 22].includes(kind)) return "Personenwagen";
  if ([3, 10, 33, 34].includes(kind)) return "Flachwagen";
  if (
    [
      4, 5, 6, 7, 15, 16, 17, 18, 24, 25, 26, 27, 28, 29, 42, 43, 44, 45,
    ].includes(kind)
  )
    return "Tankwagen";
  if ([12, 13, 14, 30, 31, 32].includes(kind)) return "Offener Wagen";
  if ([35, 36, 38, 39].includes(kind)) return "Geschlossener Wagen";
}
