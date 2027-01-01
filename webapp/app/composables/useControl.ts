import { endpoint, post as send } from "~/core/api/client";
import type { Frame } from "~/types/rail";

export function useControl(onLock: () => void) {
  const storage = "rails.session";
  const key = ref("");
  let deadline = 0;
  let timer: number;
  let closed = false;

  function lock() {
    clearTimeout(timer);
    sessionStorage.removeItem(storage);
    key.value = "";
    deadline = 0;
    onLock();
  }

  function schedule(remaining: number, started: number) {
    deadline = Math.max(deadline, started + remaining * 1000);
    clearTimeout(timer);
    timer = window.setTimeout(
      verify,
      Math.min(30000, Math.max(100, deadline - performance.now())),
    );
  }

  async function verify() {
    const token = key.value || sessionStorage.getItem(storage);
    if (!token) return;
    const started = performance.now();
    try {
      const response = await fetch(endpoint + "auth/session", {
        headers: { "X-Rails-Key": token },
        signal: AbortSignal.timeout(4000),
      });
      const data = await response.json();
      if (closed || token !== sessionStorage.getItem(storage)) return;
      if (response.status === 401) return lock();
      if (!response.ok) throw Error();
      key.value = token;
      schedule(data.remaining, started);
    } catch {
      if (closed || token !== sessionStorage.getItem(storage)) return;
      if (deadline && performance.now() >= deadline) return lock();
      timer = window.setTimeout(verify, 3000);
    }
  }

  async function login(password: string) {
    const started = performance.now();
    const response = await fetch(endpoint + "auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
      signal: AbortSignal.timeout(5000),
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.message);
    sessionStorage.setItem(storage, data.key);
    key.value = data.key;
    schedule(data.remaining, started);
  }

  async function post(
    f: Frame,
    route: Parameters<typeof send>[2],
    body: object,
  ) {
    const token = key.value;
    const started = performance.now();
    const response = await send(token, f, route, body);
    if (response.status === 401 && token === key.value) lock();
    const data = await response.json();
    if (!response.ok) throw Error(data.message);
    if (token === key.value) schedule(data.remaining, started);
    return data.message as string;
  }

  onMounted(verify);
  onUnmounted(() => {
    closed = true;
    clearTimeout(timer);
  });
  return { unlocked: computed(() => !!key.value), login, post };
}
