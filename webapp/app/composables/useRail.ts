import { Feed } from "~/core/live/feed";
import { geometryFor } from "~/core/renderer/geometry";
import { readPlan } from "~/core/api/client";
import { useUI } from "~/stores/ui";
import { objects, type Frame, type Plan, type Item } from "~/types/rail";
export function useRail() {
  const ui = useUI(),
    feed = new Feed(),
    plan = shallowRef<Plan>(),
    frame = shallowRef<Frame>(),
    items = shallowRef<Item[]>([]);
  const error = ref(""),
    pending = ref(""),
    toast = useToast();
  let request = 0;
  let busy = false,
    closed = false,
    reload = 0,
    nonce = "",
    expires = 0,
    owned = "",
    lastKeep = 0;
  const devControls = useRuntimeConfig().public.driveDev === true;
  const { unlocked, login, post } = useControl(() => {
    owned = "";
    reset();
    message("Sitzung abgelaufen · Steuerung gesperrt");
  });
  const enabled = !import.meta.dev || devControls;
  const online = computed(
    () =>
      enabled &&
      unlocked.value &&
      ui.status === "Verbunden" &&
      !!frame.value?.sw.control,
  );
  function message(line: string) {
    ui.notify(line);
    toast.add({ title: line });
  }
  function reset() {
    request++;
    nonce = "";
    pending.value = "";
  }
  function offline(reason: string) {
    ui.status = reason;
    owned = "";
    if (pending.value) {
      reset();
      message("Befehl nicht bestätigt");
    }
  }
  function update(f: Frame) {
    if (closed) return;
    if (f.sw.worldId !== plan.value?.worldId) {
      offline("Synchronisierung");
      if (Date.now() > reload) void load();
      return;
    }
    const geometry = geometryFor(plan.value);
    if (feed.previous) geometry.alignVehicles(feed.previous);
    geometry.alignVehicles(f);
    const prev = frame.value;
    if (prev && prev.sw.source !== f.sw.source) owned = "";
    if (
      (prev?.sw.source !== f.sw.source || prev?.sw.worldId !== f.sw.worldId) &&
      f.sw.source === "TCP"
    )
      ui.notify(
        enabled && unlocked.value && f.sw.control
          ? "TCP verbunden · Steuerung verfügbar"
          : "TCP verbunden · Nur Anzeige",
      );
    frame.value = f;
    items.value = objects(plan.value, f);
    ui.status = "Verbunden";
    const result = f.sw.result;
    if (nonce && result?.nonce === nonce) {
      if (result.status === "ok") {
        if (f.sw.cabs.some((c) => c.session === nonce)) owned = nonce;
        toast.add({ title: "Befehl bestätigt" });
      } else {
        message("Abgelehnt · " + result.status);
      }
      reset();
    }
    if (prev)
      for (const e of [...f.sw.events].reverse())
        if (!prev.sw.events.some((v) => v.line === e.line)) ui.notify(e.line);
  }
  async function load() {
    if (busy) return;
    busy = true;
    reload = Date.now() + 5000;
    try {
      const p = await readPlan();
      if (closed) return;
      if (
        !plan.value ||
        p.worldId !== plan.value.worldId ||
        p.saved !== plan.value.saved
      ) {
        if (p.worldId !== plan.value?.worldId) {
          ui.selected = ui.follow = "";
          frame.value = undefined;
          owned = "";
        }
        plan.value = p;
        items.value = objects(p, frame.value);
      }
      error.value = "";
      if (
        feed.current &&
        Date.now() - feed.current.timestamp < 1500 &&
        feed.current.sw.worldId === p.worldId
      )
        update(feed.current);
    } catch (e) {
      error.value = String(e);
      if (!plan.value) ui.status = "Kein Spielstand";
    } finally {
      busy = false;
    }
  }
  function connect() {
    feed.open(update, offline);
    void load();
  }
  async function command(item: Item, mode: string, value = 0) {
    const f = frame.value;
    if (!online.value || !f || (pending.value && mode !== "stop")) return;
    const ticket = ++request;
    nonce = "";
    pending.value = item.id;
    expires = Date.now() + 5000;
    try {
      const shuttle = mode === "pause" || mode === "resume";
      const res =
        mode === "switch"
          ? await post(f, "switches", {
              id: item.id,
              target: value,
              expected: f.sw.states[item.id],
            })
          : shuttle
            ? await post(f, "shuttle", { id: item.id, action: mode })
            : await post(f, "drive", {
                id: item.id,
                mode,
                value,
                session: item.cab?.session ?? "",
              });
      if (request !== ticket) return;
      if (shuttle || (mode === "stop" && item.job)) {
        message("Anfrage übermittelt");
        reset();
      } else nonce = res;
    } catch (e) {
      if (request !== ticket) return;
      reset();
      message("Befehl fehlgeschlagen · " + String(e));
    }
  }
  let ticker: number, refresh: number;
  onMounted(() => {
    connect();
    refresh = window.setInterval(() => {
      void load();
    }, 30000);
    ticker = window.setInterval(() => {
      const now = Date.now(),
        f = frame.value;
      if (ui.status === "Verbunden" && f && now - f.timestamp > 1500)
        offline("Verzögert");
      if (pending.value && now > expires) {
        reset();
        message("Keine Bestätigung erhalten");
      }
      if (owned && online.value && f && now - lastKeep > 750) {
        const cab = f.sw.cabs.find((c) => c.session === owned);
        if (!cab) {
          owned = "";
          return;
        }
        lastKeep = now;
        post(f, "drive", {
          mode: "keep",
          value: 0,
          id: cab.id,
          session: owned,
        }).catch(() => {
          owned = "";
          message("Fernsteuerung unterbrochen");
        });
      }
    }, 250);
  });
  onUnmounted(() => {
    closed = true;
    feed.close();
    clearInterval(ticker);
    clearInterval(refresh);
  });
  return {
    ui,
    feed,
    plan,
    frame,
    items,
    error,
    online,
    unlocked,
    login,
    enabled,
    pending,
    command,
    connect,
    message,
  };
}
