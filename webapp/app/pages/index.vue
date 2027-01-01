<script setup lang="ts">
import { RailMap } from "~/core/renderer/map";
import {
  key,
  locked,
  stateOf,
  type Item,
  type Point,
  type Camera,
  type Debug,
} from "~/types/rail";
import Details from "~/features/map/MapDetails.vue";
import Layers from "~/features/map/MapLayers.vue";
const {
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
} = useRail();
const color = useColorMode(),
  dark = computed(() => color.value === "dark");
const area = ref<HTMLElement>(),
  searchBox = ref<HTMLInputElement>(),
  query = ref(""),
  hover = ref(""),
  tip = ref(""),
  pointer = ref({ x: 0, y: 0 });
const menu = ref<{ x: number; y: number; at: Point; id: string }>();
const selected = computed(() =>
  items.value.find((i) => key(i) === ui.selected),
);
const context = computed(() =>
  items.value.find((i) => key(i) === menu.value?.id),
);
const matches = computed(() =>
  items.value
    .filter((i) =>
      (i.name + " " + i.id).toLowerCase().includes(query.value.toLowerCase()),
    )
    .slice(0, 40),
);
const clock = computed(() => {
  const t = frame.value?.sw.hour;
  if (t == null) return "–:––";
  return [Math.floor(t) % 24, Math.floor(t * 60) % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
});
const nav = [
  ["map", "Gleisplan"],
  ["network", "Gleisbild"],
  ["train-front", "Züge"],
  ["warehouse", "Bahnhöfe"],
  ["route", "Fahrwege"],
  ["clipboard-list", "Aufträge"],
  ["calendar-days", "Fahrpläne"],
  ["chart-column", "Statistiken"],
] as const;
const entries = computed(() => {
  if (ui.panel === "Züge") {
    return items.value.flatMap((item) =>
      (item.train?.vehicles ?? []).flatMap((car) => {
        if (!car.locomotiveName) return [];
        // Centre on this locomotive but keep the train as the selection.
        return [
          {
            id: car.id,
            item: { ...item, ...car.position },
            name: car.locomotiveName,
            type: "Lokomotive",
          },
        ];
      }),
    );
  }
  const list =
    ui.panel === "Suche"
      ? matches.value
      : ui.panel === "Bahnhöfe"
        ? items.value.filter((i) => i.station && !i.station.category)
        : [];
  return list.map((item) => ({
    id: key(item),
    item,
    name: item.name,
    type: item.train
      ? "Zug"
      : item.point
        ? "Weiche"
        : item.station?.category === "industry"
          ? "Industrie"
          : item.station?.category === "depot"
            ? "Depot"
            : "Bahnhof",
  }));
});
const tools = [
  ["plus", "Vergrößern"],
  ["minus", "Verkleinern"],
  ["house", "Heimatposition"],
  ["scan", "Gesamtansicht"],
  ["layers", "Kartenebenen"],
  ["maximize", "Vollbild"],
] as const;
const debugLabels: Record<keyof Debug, string> = {
  rail: "Gleis-IDs",
  block: "Block-IDs",
  vehicle: "Fahrzeug-IDs",
  switch: "Weichen-IDs",
  hits: "Trefferflächen",
};
const metrics = ref(""),
  age = ref("—");
let map: RailMap | undefined,
  resize: ResizeObserver,
  raf = 0,
  timer = 0,
  saveTimer = 0;
let drag: { x: number; y: number; camera: Camera; moved: boolean } | undefined;
let lastStats = 0;
function persist() {
  if (map && !ui.follow)
    localStorage.setItem(
      "camera." + map.plan.worldId,
      JSON.stringify(map.camera),
    );
}
function save() {
  clearTimeout(saveTimer);
  saveTimer = window.setTimeout(persist, 250);
}
function close() {
  ui.panel = "";
  menu.value = undefined;
}
function clear() {
  close();
  ui.selected = ui.follow = "";
}
function toggle(name: string) {
  const same = ui.panel === name;
  close();
  if (!same) {
    ui.panel = name;
    if (name === "Suche") {
      query.value = "";
      nextTick(() => searchBox.value?.focus());
    }
    if (name === "Meldungen") ui.unread = 0;
  }
}
function choose(i: Item, center = false) {
  clear();
  ui.selected = key(i);
  if (center) focusItem(i);
}
function focusItem(i: Item) {
  if (!map) return;
  map.center(i, Math.max(map.camera.scale, i.train ? 5 : 3));
  save();
  close();
}
function follow(i: Item) {
  const was = ui.follow === key(i);
  choose(i);
  if (!was) {
    ui.follow = key(i);
    focusItem(i);
  }
}
function change(i: Item) {
  const p = i.point;
  if (!p || !online.value || locked(p, frame.value)) return;
  void command(i, "switch", (stateOf(p, frame.value) + 1) % p.routes.length);
  close();
}
function centerHome() {
  if (!map) return;
  const home = localStorage.getItem("home." + map.plan.worldId);
  if (home)
    try {
      const c = JSON.parse(home);
      if ([c.x, c.z, c.scale].every(Number.isFinite) && c.scale > 0) {
        map.center(c, c.scale);
        return;
      }
    } catch {
      localStorage.removeItem("home." + map.plan.worldId);
    }
  map.fit();
}
function tool(n: number) {
  if (n === 4) {
    toggle("Kartenebenen");
    return;
  }
  close();
  if (n === 5) {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void document.documentElement.requestFullscreen();
    return;
  }
  if (!map) return;
  if (n < 2) map.zoom(n ? 1 / 1.35 : 1.35);
  else {
    ui.follow = "";
    if (n === 2) centerHome();
    else map.fit();
  }
  save();
}
function coords(e: MouseEvent) {
  const r = area.value!.getBoundingClientRect();
  return { x: e.clientX - r.left, y: e.clientY - r.top };
}
function down(e: PointerEvent) {
  if (!map || e.button !== 0) return;
  close();
  area.value!.setPointerCapture(e.pointerId);
  drag = { ...coords(e), camera: { ...map.camera }, moved: false };
}
function move(e: PointerEvent) {
  if (!map) return;
  const { x, y } = (pointer.value = coords(e));
  if (drag) {
    const dx = x - drag.x,
      dy = y - drag.y,
      a = drag.camera;
    if (Math.hypot(dx, dy) > 4 || drag.moved) {
      drag.moved = true;
      ui.follow = "";
      map.center({ x: a.x - dx / a.scale, z: a.z + dy / a.scale });
      save();
    }
    return;
  }
  const h = map.hit(x, y);
  hover.value = h?.tip ? "signal:" + h.tip : key(h?.item);
  tip.value = h?.tip ?? "";
}
function up(e: PointerEvent) {
  if (!drag || !map) return;
  const moved = drag.moved;
  drag = undefined;
  if (moved) return;
  const { x, y } = coords(e),
    i = map.hit(x, y)?.item;
  clearTimeout(timer);
  if (!i) {
    clear();
    return;
  }
  timer = window.setTimeout(() => choose(i), 260);
}
function double(e: MouseEvent) {
  clearTimeout(timer);
  const { x, y } = coords(e),
    i = map?.hit(x, y)?.item;
  if (i?.train) follow(i);
  else if (i?.point) change(i);
  else if (i) choose(i, true);
}
function wheel(e: WheelEvent) {
  const { x, y } = coords(e);
  map?.zoom(Math.exp(-Math.sign(e.deltaY) * 0.16), x, y);
  save();
}
function contextMenu(e: MouseEvent) {
  if (!map) return;
  close();
  const { x, y } = coords(e);
  menu.value = {
    x: Math.max(4, Math.min(x, map.w - 232)),
    y: Math.max(4, Math.min(y, map.h - 290)),
    at: map.world(x, y),
    id: key(map.hit(x, y)?.item),
  };
}
function home(p: Point) {
  if (!map) return;
  localStorage.setItem(
    "home." + map.plan.worldId,
    JSON.stringify({ ...p, scale: map.camera.scale }),
  );
  message("Heimatposition gespeichert");
}
function copyAt(p: Point) {
  navigator.clipboard
    .writeText(p.x.toFixed(2) + ", " + p.z.toFixed(2))
    .then(() => message("Koordinaten kopiert"))
    .catch(() => message("Zwischenablage nicht verfügbar"));
}
const dialog = ref<HTMLDialogElement>();
const password = ref("");
const loginError = ref("");
const loggingIn = ref(false);
async function submitLogin() {
  if (loggingIn.value) return;
  loggingIn.value = true;
  loginError.value = "";
  try {
    await login(password.value);
    dialog.value?.close();
  } catch (e) {
    loginError.value =
      e instanceof Error && e.name === "Error"
        ? e.message
        : "Server nicht erreichbar";
  } finally {
    password.value = "";
    loggingIn.value = false;
  }
}
function keyboard(e: KeyboardEvent) {
  if (dialog.value?.open) return;
  if (e.key === "Escape") {
    if (menu.value || ui.panel) close();
    else clear();
  }
  if (e.ctrlKey && e.key.toLowerCase() === "k") {
    e.preventDefault();
    toggle("Suche");
  }
  if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "d") {
    e.preventDefault();
    ui.dev = !ui.dev;
  }
}
function view() {
  return {
    layers: ui.layers,
    debug: ui.debug,
    dev: ui.dev,
    selected: ui.selected,
    hover: hover.value,
    dark: dark.value,
    mode: ui.prefs.mode,
  };
}
watch(
  view,
  () => {
    if (map) {
      map.view = view();
      map.dirty = true;
    }
  },
  { deep: true, flush: "post" },
);
watch(items, (v) => {
  if (map) {
    map.items = v;
    map.frame = frame.value;
    map.changed = true;
  }
  if (ui.selected && !selected.value) clear();
});
watch(
  plan,
  (p) => {
    if (!p || !area.value) return;
    persist();
    map = new RailMap(
      p,
      Array.from(area.value.querySelectorAll("canvas")),
      feed,
      view(),
    );
    map.items = items.value;
    map.frame = frame.value;
  },
  { flush: "post" },
);
function render(t: number) {
  if (map) {
    const i = selected.value;
    if (ui.follow && i && ui.status === "Verbunden") {
      const old =
        feed.previous?.trains.find(
          (a) => a.vehicles[0]?.id === i.train?.vehicles[0]?.id,
        )?.vehicles[0]?.position ?? i;
      const f = feed.alpha(t);
      const pos = {
        x: old.x + (i.x - old.x) * f,
        z: old.z + (i.z - old.z) * f,
      };
      if (pos.x !== map.camera.x || pos.z !== map.camera.z) map.center(pos);
    }
    map.draw(t);
    if (t - lastStats > 300) {
      lastStats = t;
      const a = map.stats,
        p = map.world(pointer.value.x, pointer.value.y);
      age.value = frame.value
        ? Date.now() - frame.value.timestamp + " ms"
        : "—";
      if (ui.dev)
        metrics.value = [
          a.fps + " FPS · " + a.ms.toFixed(2) + " ms",
          a.rails +
            " / " +
            map.plan.rails.length +
            " Gleise · " +
            a.cars +
            " Fahrzeuge",
          feed.hz + " Hz · " + age.value,
          "X " +
            p.x.toFixed(1) +
            "  Z " +
            p.z.toFixed(1) +
            " · " +
            map.camera.scale.toFixed(2) +
            " px/m",
        ].join("\n");
    }
  }
  raf = requestAnimationFrame(render);
}
onMounted(() => {
  resize = new ResizeObserver(() => map?.resize());
  resize.observe(area.value!);
  window.addEventListener("keydown", keyboard);
  window.addEventListener("pagehide", persist);
  raf = requestAnimationFrame(render);
});
onUnmounted(() => {
  cancelAnimationFrame(raf);
  clearTimeout(timer);
  clearTimeout(saveTimer);
  persist();
  resize.disconnect();
  window.removeEventListener("keydown", keyboard);
  window.removeEventListener("pagehide", persist);
});
</script>
<template>
  <main @pointerdown="close">
    <header>
      <button class="brand" @click="clear">
        <UIcon name="i-lucide-infinity" /><span>Infinity Rails</span>
      </button>
      <div class="world">
        <UIcon name="i-lucide-map" />{{ plan?.name || "Spielstand" }}
      </div>
      <button class="search" aria-label="Suche" @click="toggle('Suche')">
        <UIcon name="i-lucide-search" /><span>Suchen…</span><kbd>Strg K</kbd>
      </button>
      <div class="right row" @pointerdown.stop>
        <button
          v-if="!unlocked"
          :disabled="!enabled"
          title="Steuerung freischalten"
          aria-label="Steuerung freischalten"
          @click="dialog?.showModal()"
        >
          <UIcon name="i-lucide-lock" />
        </button>
        <button class="connection" @click="toggle('Verbindung')">
          <i
            :class="{
              ok: ui.status === 'Verbunden',
              bad: ui.status === 'Getrennt',
            }"
          /><span>{{ ui.status }}</span>
        </button>
        <span class="time" title="Spielzeit">{{ clock }}</span>
        <button title="Meldungen" @click="toggle('Meldungen')">
          <UIcon name="i-lucide-bell" /><em v-if="ui.unread">{{
            ui.unread
          }}</em>
        </button>
        <button
          title="Darstellung wechseln"
          @click="color.preference = dark ? 'light' : 'dark'"
        >
          <UIcon :name="dark ? 'i-lucide-sun' : 'i-lucide-moon'" />
        </button>
        <button title="Einstellungen" @click="toggle('Einstellungen')">
          <UIcon name="i-lucide-settings" />
        </button>
      </div>
    </header>
    <dialog
      ref="dialog"
      class="unlock"
      aria-labelledby="unlock-title"
      @close="
        password = '';
        loginError = '';
      "
      @cancel="loggingIn && $event.preventDefault()"
      @pointerdown.stop
    >
      <form @submit.prevent="submitLogin">
        <h2 id="unlock-title" class="row">
          <UIcon name="i-lucide-lock" /> Steuerung freischalten
        </h2>
        <label for="control-password">Passwort</label>
        <input
          id="control-password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          autofocus
          required
          :disabled="loggingIn"
        />
        <p v-if="loginError" role="alert">{{ loginError }}</p>
        <div class="row justify-end">
          <button type="button" :disabled="loggingIn" @click="dialog?.close()">
            Abbrechen
          </button>
          <button
            type="submit"
            class="bg-primary text-white"
            :disabled="loggingIn || !password"
          >
            Freischalten
          </button>
        </div>
      </form>
    </dialog>
    <div class="workspace">
      <nav :class="{ wide: ui.prefs.wide }" @pointerdown.stop>
        <button title="Menü" @click="ui.prefs.wide = !ui.prefs.wide">
          <UIcon name="i-lucide-menu" /><span>Navigation</span>
        </button>
        <button
          v-for="[icon, title] in nav"
          :key="title"
          :title="title"
          :class="{
            active:
              ui.panel === title ||
              (title === 'Gleisplan' && !nav.some((n) => n[1] === ui.panel)),
          }"
          @click="title === 'Gleisplan' ? clear() : toggle(title)"
        >
          <UIcon :name="'i-lucide-' + icon" /><span>{{ title }}</span>
        </button>
      </nav>
      <div
        ref="area"
        class="surface"
        :class="{ hover }"
        @pointerdown="down"
        @pointermove="move"
        @pointerleave="hover = tip = ''"
        @pointerup="up"
        @pointercancel="drag = undefined"
        @dblclick.prevent="double"
        @wheel.prevent="wheel"
        @contextmenu.prevent="contextMenu"
      >
        <canvas v-for="i in 3" :key="i" />
        <div v-if="!plan" class="empty card" @pointerdown.stop>
          <UIcon name="i-lucide-map" /><b>{{
            error ? "Spielstand nicht verfügbar" : "Gleisplan wird geladen …"
          }}</b>
          <p>{{ error }}</p>
          <UButton v-if="error" @click="connect">Erneut versuchen</UButton>
        </div>
        <div
          v-if="tip"
          class="tooltip"
          :style="{ left: pointer.x + 10 + 'px', top: pointer.y + 10 + 'px' }"
        >
          {{ tip }}
        </div>
        <pre v-if="ui.dev" class="card metrics">{{ metrics }}</pre>
      </div>
      <Details
        v-if="selected"
        :key="ui.selected"
        :item="selected"
        :frame="frame"
        :online="online"
        :pending="pending"
        @close="clear"
        @follow="follow(selected)"
        @center="focusItem(selected)"
        @command="(m, v) => selected && command(selected, m, v)"
      />
      <div class="card tools" @pointerdown.stop>
        <button
          v-for="([icon, title], n) in tools"
          :key="title"
          :title="title"
          @click="tool(n)"
        >
          <UIcon :name="'i-lucide-' + icon" />
        </button>
      </div>
      <div
        v-if="menu"
        class="card popup"
        :style="{ left: menu.x + 'px', top: menu.y + 'px' }"
        @pointerdown.stop
        @click="close"
      >
        <template v-if="context">
          <b>{{ context.name }}</b><button @click="choose(context)">
            Details anzeigen
          </button>
          <button @click="focusItem(context)">Zentrieren</button>
          <button v-if="context.train" @click="follow(context)">
            Verfolgung umschalten
          </button>
          <button
            v-if="context.point"
            :disabled="!online || !!pending || !!locked(context.point, frame)"
            @click="change(context)"
          >
            Umstellen
          </button>
          <button
            v-if="context.cab"
            :disabled="!online"
            @click="command(context, 'stop')"
          >
            Anhalten
          </button>
          <button
            v-if="context.job"
            :disabled="!online"
            @click="
              command(
                context,
                context.job.state === 'paused' ? 'resume' : 'pause',
              )
            "
          >
            {{ context.job.state === "paused" ? "Fortsetzen" : "Pausieren" }}
          </button>
          <button
            v-if="context.job"
            @click="
              choose(context);
              ui.layers.routes = true;
            "
          >
            Fahrweg anzeigen
          </button>
        </template>
        <template v-else>
          <button
            @click="
              ui.follow = '';
              map?.center(menu.at);
              save();
            "
          >
            Hier zentrieren
          </button>
          <button @click="home(menu.at)">Als Heimatposition speichern</button>
          <button @click="tool(3)">Gesamtansicht</button>
          <button @click="copyAt(menu.at)">Koordinaten kopieren</button>
          <button @click.stop="toggle('Kartenebenen')">Kartenebenen</button>
        </template>
      </div>
      <aside
        v-if="ui.panel"
        class="card drawer"
        :class="{
          left: nav.some((n) => n[1] === ui.panel),
          finder: ui.panel === 'Suche',
        }"
        @pointerdown.stop
      >
        <div class="heading row">
          <b>{{ ui.panel }}</b><button aria-label="Schließen" @click="close">
            <UIcon name="i-lucide-x" />
          </button>
        </div>
        <Layers v-if="ui.panel === 'Kartenebenen'" />
        <template v-else-if="['Suche', 'Züge', 'Bahnhöfe'].includes(ui.panel)">
          <input
            v-if="ui.panel === 'Suche'"
            ref="searchBox"
            v-model="query"
            placeholder="Zug, Weiche oder Bahnhof"
            @keydown.enter="matches[0] && choose(matches[0], true)"
          />
          <div class="list">
            <button
              v-for="entry in entries"
              :key="entry.id"
              @click="choose(entry.item, true)"
            >
              {{ entry.name }}<small>{{ entry.type }}</small>
            </button>
            <p v-if="!entries.length">Keine Einträge</p>
          </div>
        </template>
        <template v-else-if="ui.panel === 'Einstellungen'">
          <label
            ><input
              type="checkbox"
              :checked="dark"
              @change="color.preference = dark ? 'light' : 'dark'"
            />Dark Mode</label
          >
          <label
            ><input v-model="ui.dev" type="checkbox" />Entwicklermodus</label
          >
          <template v-if="ui.dev"
            ><label v-for="(label, k) in debugLabels" :key="k"
              ><input v-model="ui.debug[k]" type="checkbox" />{{ label }}</label
            ></template
          >
          <UButton variant="soft" @click="toggle('Kartenebenen')"
            >Kartenebenen</UButton
          >
        </template>
        <template v-else-if="ui.panel === 'Verbindung'">
          <div class="pair">
            Status <b>{{ ui.status }}</b>
          </div>
          <div class="pair">
            Spielstand <b>{{ plan?.saved ?? "—" }}</b>
          </div>
          <div class="pair">
            Live-Daten <b>{{ ui.status === "Verbunden" ? feed.hz : 0 }} Hz</b>
          </div>
          <div class="pair">
            Steuerung <b>{{ online ? "Aktiv" : "Nur Anzeige" }}</b>
          </div>
          <div class="pair">
            Quelle <b>{{ frame?.sw.source ?? (frame ? "Plugin" : "—") }}</b>
          </div>
          <div class="pair">
            Letzter Stand <b>{{ age }}</b>
          </div>
          <p v-if="error">{{ error }}</p>
          <UButton @click="connect">Neu verbinden</UButton></template
        >
        <template v-else-if="ui.panel === 'Meldungen'"
          ><p v-if="!ui.messages.length">Keine neuen Meldungen</p>
          <p v-for="(m, i) in ui.messages" :key="i" class="pair">
            {{ m }}
          </p></template
        >
        <p v-else>Für eine spätere Version vorgesehen.</p>
      </aside>
    </div>
  </main>
</template>
