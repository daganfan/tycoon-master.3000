type Modal =
  | { kind: 'offline'; time: string; cash: string }
  | { kind: 'export'; code: string }
  | { kind: 'import'; error?: string; onImport: (code: string) => void }
  | { kind: 'reset' };

/** The main menu shows on a normal launch; automated browsers (e2e) skip it unless `?menu` is in the URL. */
function wantMenu(): boolean {
  if (typeof location === 'undefined') return false;
  const q = new URLSearchParams(location.search);
  if (q.has('join')) return false;
  return q.has('menu') || !navigator.webdriver;
}

/** Shared reactive UI state between the HUD and the game/world. */
export const ui = $state<{
  loading: string;
  /** 0..1 download progress of the 3D room assets while `loading` is set (-1 = unknown). Read-only for the loading screen. */
  loadProgress: number;
  /** Main menu open (before the first Play click). */
  menu: boolean;
  hint: string;
  focused: boolean;
  tree: boolean;
  modal: Modal | null;
  focusMain?: () => void;
  unfocus?: () => void;
  /** Return all furniture/props to their home spots. */
  tidy?: () => void;
  /** Crosshair context hint ('' = nothing in view). */
  aimHint: string;
  /** Mouse captured (pointer lock) / pointer lock usable at all. */
  locked: boolean;
  lockable: boolean;
  /** True while Tidy Up is running or cooling down. */
  tidyBusy?: () => boolean;
  /** Capture / free the mouse. */
  capture?: () => void;
  releasePointer?: () => void;
  /** On-screen joystick (touch): forward / right axes in -1..1. */
  joy?: (f: number, r: number) => void;
  /** On-screen action buttons (touch): press a key code (Space, KeyF, KeyV, KeyG). */
  act?: (code: string) => void;
}>({ loading: 'Booting up…', loadProgress: -1, menu: wantMenu(), hint: '', focused: false, tree: false, modal: null, aimHint: '', locked: false, lockable: false });
