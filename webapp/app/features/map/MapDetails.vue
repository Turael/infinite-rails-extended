<script setup lang="ts">
import {
  locked,
  stateOf,
  type Item,
  type Frame,
  type Point,
} from "~/types/rail";
import { useUI } from "~/stores/ui";
const props = defineProps<{
  item: Item;
  frame?: Frame;
  online: boolean;
  pending: string;
}>();
defineEmits<{
  command: [mode: string, value?: number];
  center: [];
  follow: [];
  close: [];
}>();
const ui = useUI(),
  tab = ref("Übersicht"),
  power = ref(0),
  speed = ref(40);
const p = computed(() => props.item.point),
  blocked = computed(() => !props.online || !!props.pending);
const reason = computed(() => (p.value ? locked(p.value, props.frame) : ""));
const preview = computed(() => {
  const q = p.value;
  if (!q) return { paths: [], labels: [] };
  const scale =
    (q.slipPorts ? 62 : 76) /
    Math.max(1, ...q.routes.map((r) => Math.hypot(r.x - q.x, r.z - q.z)));
  const xy = (r: Point, k = 1) =>
    [110 + (r.x - q.x) * scale * k, 85 - (r.z - q.z) * scale * k].join(" ");
  const paths = q.routes
    .map((r, n) => ({
      n,
      d:
        "M " +
        xy(r.from ?? q) +
        (r.via ? " Q " + xy(r.via) + " " : " L ") +
        xy(r),
      active: n === stateOf(q, props.frame),
    }))
    .sort((a, b) => Number(a.active) - Number(b.active));
  const labels =
    q.slipPorts?.map((port, n) => ({
      name: "ABCD"[n],
      position: "translate(" + xy(port, n === 1 || n === 3 ? 1 : 1.2) + ")",
    })) ?? [];
  return { paths, labels };
});
</script>
<template>
  <aside class="card detail" @pointerdown.stop>
    <div class="row heading">
      <UIcon
        :name="
          item.train
            ? 'i-lucide-train-front'
            : p
              ? 'i-lucide-git-fork'
              : 'i-lucide-warehouse'
        "
      /><b>{{ item.name }}</b
      ><button aria-label="Schließen" @click="$emit('close')">
        <UIcon name="i-lucide-x" />
      </button>
    </div>
    <template v-if="item.train">
      <div class="statusline">
        <i :class="{ ok: online }" />{{
          item.job?.state ??
          (Math.abs(item.train.speedKmh) > 0.1 ? "In Fahrt" : "Stillstand")
        }}
      </div>
      <div class="tabs">
        <button
          v-for="t in ['Übersicht', 'Steuerung', 'Wagen', 'Route']"
          :key="t"
          :class="{ active: tab === t }"
          @click="tab = t"
        >
          {{ t }}
        </button>
      </div>
      <template v-if="tab === 'Übersicht'">
        <h2 class="speed">
          {{ Math.round(Math.abs(item.train.speedKmh)) }} km/h
        </h2>
        <p class="sub">Zugdaten</p>
        <div class="pair">
          Länge
          <b
            >{{
              Math.round(item.train.vehicles.reduce((s, v) => s + v.length, 0))
            }}
            m</b
          >
        </div>
        <div class="pair">
          Fahrzeuge <b>{{ item.train.vehicles.length }}</b>
        </div>
        <div class="pair">
          Leistung <b>{{ item.cab ? item.cab.power + " %" : "—" }}</b>
        </div>
        <div class="pair">
          Bremse <b>{{ item.cab ? item.cab.brake + " %" : "—" }}</b>
        </div>
        <div v-if="item.job" class="pair">
          Ziel <b>{{ item.job.target }}</b>
        </div>
      </template>
      <template v-if="tab === 'Steuerung'">
        <p v-if="!item.cab">Kein steuerbarer Führerstand.</p>
        <p v-else-if="!online" class="section">
          Nur Anzeige · Die Steuerung erfordert eine Anmeldung über das Schloss
          und die Freigabe durch die Mod.
        </p>
        <fieldset v-if="item.cab" :disabled="blocked || !!item.job" class="section">
          <p class="sub">Fahrstufe · {{ item.cab.gear }}</p>
          <div class="row">
            <button
              v-for="(g, n) in ['Zurück', 'Neutral', 'Vorwärts']"
              :key="g"
              :disabled="
                !!item.cab.session || Math.abs(item.train.speedKmh) > 0.036
              "
              @click="$emit('command', 'gear', n)"
            >
              {{ g }}
            </button>
          </div>
          <p class="sub">Bremse / Leistung · {{ power }} %</p>
          <input v-model.number="power" type="range" min="-100" max="100" />
          <UButton @click="$emit('command', 'manual', power)"
            >Übernehmen</UButton
          >
          <p class="sub">Geschwindigkeit · {{ speed }} km/h</p>
          <input v-model.number="speed" type="range" min="1" max="120" />
          <UButton @click="$emit('command', 'cruise', speed)"
            >Tempo halten</UButton
          >
          <UButton variant="outline" @click="$emit('command', 'release')"
            >Fernsteuerung abgeben</UButton
          >
        </fieldset></template
      >
      <template v-if="tab === 'Wagen'"
        ><div v-for="v in item.train.vehicles" :key="v.id" class="pair">
          {{ v.locomotiveName || (v.model || "Fahrzeug") + " " + v.id }}
          <b>{{ v.length.toFixed(1) }} m</b>
        </div></template
      >
      <template v-if="tab === 'Route'"
        ><template v-if="item.job"
          ><div class="pair">
            Ziel <b>{{ item.job.target }}</b>
          </div>
          <div class="pair">
            Entfernung <b>{{ item.job.distance }} m</b>
          </div>
          <p>{{ item.job.message }}</p></template
        >
        <p v-else>Kein aktiver Fahrweg.</p></template
      >
      <div class="actions">
        <UButton icon="i-lucide-locate-fixed" @click="$emit('follow')">{{
          ui.follow ? "Lösen" : "Verfolgen"
        }}</UButton>
        <UButton
          v-if="item.job"
          variant="outline"
          :disabled="blocked"
          @click="
            $emit('command', item.job.state === 'paused' ? 'resume' : 'pause')
          "
          >{{
            item.job.state === "paused" ? "Fortsetzen" : "Pausieren"
          }}</UButton
        >
        <UButton
          v-if="item.cab"
          color="error"
          variant="soft"
          :disabled="!online"
          @click="$emit('command', 'stop')"
          >Stopp</UButton
        >
      </div>
    </template>
    <template v-else-if="p">
      <svg viewBox="0 0 220 170" class="preview">
        <path
          v-for="r in preview.paths"
          :key="r.n"
          :d="r.d"
          fill="none"
          stroke-width="4"
          stroke-linecap="round"
          :stroke="r.active ? 'var(--accent)' : 'var(--rail)'"
          :stroke-dasharray="r.active ? '' : '5 5'"
        />
        <g
          v-for="port in preview.labels"
          :key="port.name"
          :transform="port.position"
        >
          <circle r="8" fill="var(--paper)" />
          <text text-anchor="middle" y="4" fill="currentColor" font-size="12">
            {{ port.name }}
          </text>
        </g>
        <circle
          cx="110"
          cy="85"
          r="6"
          fill="var(--paper)"
          stroke="currentColor"
        />
      </svg>
      <p class="sub">
        {{
          frame?.sw.states[p.id] === undefined
            ? "Gespeicherte Stellung"
            : "Stellung"
        }}
      </p>
      <div class="row">
        <UButton
          v-for="(r, n) in p.routes"
          :key="n"
          :variant="stateOf(p, frame) === n ? 'solid' : 'outline'"
          :disabled="blocked || !!reason || stateOf(p, frame) === n"
          @click="$emit('command', 'switch', n)"
          >{{ r.name }}</UButton
        >
      </div>
      <div class="pair">
        Weiche <b>{{ p.label }}</b>
      </div>
      <div class="pair">
        Steuerung <b>{{ !online ? "Nur Anzeige" : reason || "Verfügbar" }}</b>
      </div>
    </template>
    <template v-else
      ><div class="pair">
        Typ
        <b>{{
          item.station?.category === "industry"
            ? "Industrie"
            : item.station?.category === "depot"
              ? "Depot"
              : "Bahnhof"
        }}</b>
      </div>
      <div class="pair">
        Position <b>{{ item.x.toFixed(1) }} / {{ item.z.toFixed(1) }}</b>
      </div></template
    >
    <p v-if="pending === item.id" class="sub">Warte auf Bestätigung …</p>
    <UButton
      v-if="!item.train"
      block
      variant="soft"
      icon="i-lucide-crosshair"
      @click="$emit('center')"
      >Zentrieren</UButton
    >
  </aside>
</template>
