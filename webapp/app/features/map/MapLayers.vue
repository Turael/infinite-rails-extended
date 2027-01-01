<script setup lang="ts">
import { useUI } from "~/stores/ui";
import { defaults, type Layers } from "~/types/rail";
const ui = useUI();
const groups: { title: string; keys: [keyof Layers, string][] }[] = [
  {
    title: "Allgemein",
    keys: [
      ["grid", "Punktraster"],
      ["rails", "Gleise"],
      ["blocks", "Blockbelegung"],
      ["routes", "Fahrwege"],
    ],
  },
  {
    title: "Weichen",
    keys: [
      ["points", "Weichenpunkte"],
      ["numbers", "Weichennummern"],
      ["branches", "Weichenstellungen"],
    ],
  },
  {
    title: "Signale",
    keys: [
      ["signals", "Signale"],
      ["signalIds", "Signalnummern"],
    ],
  },
  {
    title: "Züge",
    keys: [
      ["cars", "Fahrzeuge"],
      ["names", "Zugbeschriftung"],
    ],
  },
  {
    title: "Betriebsstellen",
    keys: [
      ["stations", "Bahnhöfe"],
      ["industry", "Industrieanlagen"],
      ["depot", "Betriebswerke"],
      ["labels", "Beschriftungen"],
    ],
  },
];
</script>
<template>
  <div v-for="group in groups" :key="group.title" class="section">
    <button
      class="sub"
      @click="
        () => {
          const on = !group.keys.every(([k]) => ui.layers[k]);
          group.keys.forEach(([k]) => (ui.layers[k] = on));
        }
      "
    >
      {{ group.title }}
    </button>
    <label v-for="[k, name] in group.keys" :key="k"
      ><input v-model="ui.layers[k]" type="checkbox" />{{ name }}</label
    >
    <select
      v-if="group.title === 'Allgemein' && ui.layers.routes"
      v-model="ui.prefs.mode"
      aria-label="Fahrwege"
    >
      <option value="combined">Reservierte + ausgewählter Zug</option>
      <option value="all">Alle Fahrwege</option>
      <option value="selected">Nur ausgewählter Zug</option>
    </select>
  </div>
  <UButton
    variant="soft"
    @click="
      Object.assign(ui.layers, defaults);
      ui.prefs.mode = 'combined';
    "
    >Standard wiederherstellen</UButton
  >
</template>
