// A debouncer that only keeps the latest value: while someone drags a slider, nothing is asked of
// the server; when they stop for `ms`, it is asked once. Framework-free, so it is tested with
// fake timers (debounce.test.ts) and used by the valuation sliders (WT-53).

export type Debouncer<T> = {
  /** Settle on `value` after `ms` of quiet; a newer push replaces it. */
  push: (value: T) => void;
  /** Settle on `value` now, dropping any pending one (Reset, which has nothing to wait for). */
  flush: (value: T) => void;
  cancel: () => void;
};

export function createDebouncer<T>(ms: number, onSettle: (value: T) => void): Debouncer<T> {
  let timer: ReturnType<typeof setTimeout> | null = null;
  const cancel = () => {
    if (timer !== null) clearTimeout(timer);
    timer = null;
  };
  return {
    push(value) {
      cancel();
      timer = setTimeout(() => {
        timer = null;
        onSettle(value);
      }, ms);
    },
    flush(value) {
      cancel();
      onSettle(value);
    },
    cancel,
  };
}
