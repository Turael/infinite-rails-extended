import { defineStore } from "pinia";
import { defaults, diagnostics } from "~/types/rail";
export const useUI = defineStore("ui", () => {
  const layers = reactive({ ...defaults }),
    debug = reactive({ ...diagnostics });
  const prefs = reactive({ mode: "combined", wide: false });
  try {
    const saved = JSON.parse(localStorage.getItem("rails.settings") || "{}");
    Object.assign(layers, saved.layers);
    Object.assign(prefs, saved.prefs);
  } catch {
    localStorage.removeItem("rails.settings");
  }
  watch([layers, prefs], () =>
    localStorage.setItem("rails.settings", JSON.stringify({ layers, prefs })),
  );
  const messages = ref<string[]>([]),
    unread = ref(0);
  function notify(line: string) {
    messages.value = [line, ...messages.value].slice(0, 50);
    unread.value++;
  }
  return {
    layers,
    prefs,
    debug,
    messages,
    unread,
    notify,
    dev: ref(false),
    selected: ref(""),
    follow: ref(""),
    panel: ref(""),
    status: ref("Synchronisierung"),
  };
});
