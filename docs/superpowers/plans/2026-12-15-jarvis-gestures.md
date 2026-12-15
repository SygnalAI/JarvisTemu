# Jarvis Gesture Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Windows program that watches one hand through the webcam and controls the PC: cursor, click and drag, scroll, swipe to minimize, maximize or switch windows, palm-hold radial app menu, and grab to close a window.

**Architecture:** A pure, OS-free core (`poses`, `geometry`, `menu`, `engine`) turns timestamped 21-point hand landmarks into `Command`s and a render `EngineState`. A camera worker thread runs MediaPipe → engine → `Executor` (which calls a `Platform`: real Windows via ctypes and pynput, or a logging fake). A Tk main thread draws the click-through overlay and the camera window from the latest snapshot.

**Tech Stack:** Python 3.10–3.13, mediapipe 1.x Tasks `HandLandmarker` (VIDEO mode), opencv-python, numpy, pynput, Pillow, PyYAML, Tkinter, ctypes/user32, pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-jarvis-gestures-design.md`

## Global Constraints

- Windows 10/11 is the runtime target. The core and the tests must also run on Linux; Windows-only imports happen only inside `platform_win.py` and `overlay.py`'s Win32 calls, guarded by `sys.platform == "win32"`.
- No pywin32; Win32 is accessed through `ctypes`.
- Landmarks are in mirrored, normalized image coordinates: x to the right, y down, each in 0..1 (they can fall slightly outside that range). The tracker flips the frame horizontally before detection.
- All user-facing text (toasts, errors, README) is in Russian.
- Every threshold lives in `config.yaml` / `Config` with the defaults named in this plan.
- Model URL (pinned): `https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task`, SHA-256 `fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1`.
- Pause hotkey: Ctrl+Alt+J (pynput format `<ctrl>+<alt>+j`).
- Window close is `PostMessageW(hwnd, WM_CLOSE)`; never send Alt+F4. Never act on window classes `Progman`, `WorkerW`, `Shell_TrayWnd`, `Shell_SecondaryTrayWnd` or on Jarvis's own windows.

## Review Focus

1. Hand at or past the frame edge (landmarks < 0 or > 1) → the cursor clamps to the screen edge with no exception. Test in Task 2.
2. Hand disappears in the middle of a drag (pinch held) → `MouseUp` is emitted at once, so the button never stays stuck. The same applies to pausing in the middle of a drag. Test in Task 5.
3. Slow camera (15 fps, uneven frame gaps) → swipes and holds still trigger, because timing uses timestamps. Test in Task 6.
4. Broken `config.yaml` (bad YAML, unknown key, missing keys) → missing keys fall back to defaults; bad YAML or an unknown key raises `ConfigError` with a Russian message that names the key or line. Test in Task 1.
5. No camera, wrong camera index, or no internet for the first model download → a clear Russian error instead of a traceback. Tests in Task 7 (model) and Task 9 (camera).

---

### Task 1: Scaffold + config

**Files:**
- Create: `jarvis/__init__.py`, `jarvis/config.py`, `config.yaml`, `requirements.txt`, `requirements-dev.txt`, `pyproject.toml` (pytest config only: `testpaths = ["tests"]`), `.gitignore` (`.venv/`, `models/`, `__pycache__/`)
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `class ConfigError(Exception)`
  - Frozen dataclasses with these defaults:
    - `CameraConfig(index=0, width=640, height=480)`
    - `ZoneConfig(x0=0.2, x1=0.8, y0=0.15, y1=0.75)`
    - `CursorConfig(min_cutoff=1.0, beta=0.5, click_freeze_s=0.15)`
    - `PoseConfig(extend_ratio=1.1, thumb_ratio=0.6, pinch_on=0.35, pinch_off=0.5, pose_frames=3)`
    - `GestureConfig(swipe_dist=0.18, swipe_window_s=0.35, swipe_axis_ratio=2.0, swipe_cooldown_s=0.8, menu_hold_s=1.0, menu_progress_show_s=0.3, still_speed=0.15, grab_window_s=0.5, grab_hold_s=0.2, grab_cooldown_s=1.5, scroll_step=0.04)`
    - `MenuItem(name: str, run: str)`
    - `MenuConfig(radius=170, item_radius=60, timeout_s=8.0, lost_close_s=2.0, items: tuple[MenuItem, ...])`
    - `Config(camera, zone, cursor, poses, gestures, menu, hotkey="<ctrl>+<alt>+j")`
  - `load_config(path: Path | None) -> Config`: `None` or a missing file gives the defaults; otherwise it deep-merges the YAML over the defaults.
  - `thumb_ratio` (and possibly `extend_ratio`) is re-tuned in Task 3 from the real-photo fixtures.
- The default menu items, exactly: Браузер → `https://ya.ru`, Проводник → `explorer.exe`, Telegram → `%APPDATA%\Telegram Desktop\Telegram.exe`, Музыка → `https://music.yandex.ru`, Блокнот → `notepad.exe`, Калькулятор → `calc.exe`.

- [ ] **Step 1: Write failing tests** `test_defaults_when_no_file` (`load_config(None).gestures.swipe_dist == 0.18`, `len(menu.items) == 6`, `menu.items[0] == MenuItem("Браузер", "https://ya.ru")`); `test_partial_override` (YAML `gestures: {swipe_dist: 0.25}` → 0.25, and `menu_hold_s` stays 1.0); `test_unknown_key_raises` (`gestures: {swip_dist: 1}` → `ConfigError` whose message contains `"swip_dist"`); `test_bad_yaml_raises` (`"a: [1,"` → `ConfigError`); `test_menu_items_override` (YAML list of `{name, run}` replaces the items); `test_shipped_config_yaml_loads` (`load_config(Path("config.yaml")) == load_config(None)`).
- [ ] **Step 2: Run** `pytest tests/test_config.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `jarvis/config.py`.** Write `config.yaml` with every default and a Russian comment on each section. `requirements.txt`: `mediapipe>=1.4,<2`, `opencv-python>=4.9`, `numpy`, `pynput>=1.7`, `Pillow`, `PyYAML`. `requirements-dev.txt`: `-r requirements.txt` and `pytest`.
- [ ] **Step 4: Run** `pytest tests/test_config.py -v`. Expected: 6 passed.
- [ ] **Step 5: Commit** "Add project scaffold and config loading".

### Task 2: Geometry

**Files:** Create `jarvis/geometry.py`. Test: `tests/test_geometry.py`.

**Interfaces:**
- Produces:
  - `Point = tuple[float, float]`
  - `dist(a: Sequence[float], b: Sequence[float]) -> float` (2D, uses x and y only)
  - `class ZoneMapper(zone: ZoneConfig, screen: tuple[int, int])` with `to_screen(p: Point) -> tuple[int, int]` (linear from the zone rectangle to `0..w-1`, `0..h-1`, clamped) and `scale() -> tuple[float, float]` (screen pixels per normalized unit, for relative moves)
  - `class OneEuroFilter(min_cutoff: float, beta: float, d_cutoff: float = 1.0)` with `__call__(t: float, p: Point) -> Point` and `reset() -> None`; this is the standard 1€ filter applied per axis

- [ ] **Step 1: Write failing tests.** `test_zone_center_maps_to_screen_center` (zone default, screen 1920×1080, `(0.5, 0.45)` → `(959 or 960, 539 or 540)`); `test_zone_corners` (`(0.2, 0.15)` → `(0, 0)`; `(0.8, 0.75)` → `(1919, 1079)`); `test_outside_frame_clamps` (`(-0.3, 1.4)` → `(0, 1079)`, and `(5, -5)` → `(1919, 0)`) [Review Focus 1]; `test_one_euro_still_input_converges` (constant point → output equals it after 10 samples at 30 fps); `test_one_euro_reduces_jitter` (±0.005 alternating noise around 0.5 → output variance < 25 % of input variance); `test_one_euro_follows_fast_move` (jump from 0.2 to 0.8, then 5 frames at 30 fps → output > 0.7).
- [ ] **Step 2: Run** `pytest tests/test_geometry.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `jarvis/geometry.py`.**
- [ ] **Step 4: Run.** Expected: 6 passed.
- [ ] **Step 5: Commit** "Add zone mapping and One Euro filter".

### Task 3: Pose classifier with real-photo fixtures

**Files:** Create `jarvis/poses.py`, `tools/make_fixtures.py`, `tests/fixtures/hands.json`. Test: `tests/test_poses.py`.

**Interfaces:**
- Consumes: `PoseConfig`, `dist`.
- Produces:
  - `Landmarks = Sequence[Sequence[float]]` (21 × (x, y, z))
  - `class Pose(str, Enum)`: `POINT, PINCH, TWO, PALM, FIST, OTHER`
  - `hand_scale(lm) -> float` = `dist(lm[0], lm[9])`
  - `pinch_ratio(lm) -> float` = `dist(lm[4], lm[8]) / hand_scale(lm)`
  - `fingers_extended(lm, cfg) -> tuple[bool, bool, bool, bool, bool]` (thumb, index, middle, ring, pinky)
  - `palm_center(lm) -> Point` = mean of points 0, 5, 9, 13 and 17
  - `classify(lm, cfg, was_pinching: bool = False) -> Pose`

Rules: index through pinky are extended when `dist(wrist, tip) > extend_ratio * dist(wrist, pip)`, with tip/pip pairs 8/6, 12/10, 16/14 and 20/18. The thumb is extended when `dist(lm[4], lm[5]) / hand_scale > thumb_ratio`. Priority:
1. **PINCH** if `pinch_ratio < pinch_on` (or `< pinch_off` when `was_pinching`) and the index is not folded (`dist(wrist, lm[8]) > dist(wrist, lm[6])`).
2. **PALM** if index, middle, ring and pinky are all extended.
3. **FIST** if none of the four are extended and the thumb is not extended.
4. **TWO** if index and middle are extended and ring and pinky are not.
5. **POINT** if only the index of the four is extended.
6. Otherwise **OTHER**.

`tools/make_fixtures.py <image_dir> <model_path> <out_json>`: runs HandLandmarker in IMAGE mode with `num_hands=2` on `fist.jpg`, `pointing_up.jpg`, `pointing_up_rotated.jpg`, `victory.jpg`, `thumb_up.jpg`, `right_hands.jpg` and `left_hands.jpg` (from `https://storage.googleapis.com/mediapipe-assets/<name>`), and writes `{name: [hand1_landmarks, ...]}`. Images are not committed; only the JSON is.

- [ ] **Step 1: Generate the fixtures** with the script into `tests/fixtures/hands.json`. Check that every image yields ≥1 hand, and that `right_hands`/`left_hands` yield 2.
- [ ] **Step 2: Write failing tests.** Parametrized `test_real_photo_pose`: fist → FIST, pointing_up and pointing_up_rotated → POINT, victory → TWO, thumb_up → OTHER, every hand in right_hands and left_hands → PALM. `test_synthetic_pinch` (pointing_up with lm[4] moved onto lm[8] + (0.01, 0.01) → PINCH); `test_pinch_hysteresis` (pinch_ratio placed at 0.42: `was_pinching=False` → not PINCH, `True` → PINCH); `test_fist_is_not_pinch` (fist fixture → FIST even though the thumb sits near the index); `test_mirror_invariant` (x → 1−x gives the same pose for every fixture).
- [ ] **Step 3: Run** `pytest tests/test_poses.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement `jarvis/poses.py`.** Print `pinch_ratio`, per-finger ratios and the thumb ratio for every fixture. Set `thumb_ratio` (and `extend_ratio`, if needed) in `PoseConfig` and `config.yaml` with a margin from both sides.
- [ ] **Step 5: Run.** Expected: all pass. The config tests still pass.
- [ ] **Step 6: Commit** "Add pose classifier tested on real hand landmarks".

### Task 4: Radial menu geometry

**Files:** Create `jarvis/menu.py`. Test: `tests/test_menu.py`.

**Interfaces:**
- Produces:
  - `layout(center: tuple[int, int], n: int, radius: int) -> list[tuple[int, int]]`: item 0 is at the top (−90°), the rest go clockwise, evenly spaced
  - `clamp_center(center, screen: tuple[int, int], margin: int) -> tuple[int, int]`, where `margin = radius + item_radius`
  - `hit(items: list[tuple[int, int]], p: tuple[int, int], item_radius: int) -> int | None`: the nearest item within `item_radius`

- [ ] **Step 1: Write failing tests.** `test_layout_first_item_on_top` (center (500,500), n=4, r=100 → `[(500,400),(600,500),(500,600),(400,500)]`); `test_layout_six_items_equidistant`; `test_clamp_near_corner` ((10,10), screen 1920×1080, margin 230 → (230,230)); `test_hit_inside_and_outside` (inside item_radius → index; center of the menu → None).
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run.** Expected: PASS. **Step 5: Commit** "Add radial menu geometry".

### Task 5: Engine — commands, cursor, pinch, scroll

**Files:** Create `jarvis/commands.py`, `jarvis/engine.py`. Test: `tests/test_engine_pointer.py`, with helpers in `tests/handgen.py`.

**Interfaces:**
- Consumes: `Config`, `ZoneMapper`, `OneEuroFilter`, `classify`, `palm_center`, `Pose`, `menu.*`.
- Produces (`commands.py`, frozen dataclasses):
  - `MoveCursor(x: int, y: int)`, `MouseDown()`, `MouseUp()`, `Scroll(clicks: int)` (positive = up)
  - `WindowAction(kind: Literal["minimize", "maximize", "prev", "next", "close"])`
  - `Launch(index: int)`
  - `Command = Union[...]`
- Produces (`engine.py`):
  - `MenuState(center: tuple[int, int], items: list[tuple[int, int]], labels: list[str], hover: int | None, opened_at: float)`
  - `EngineState(pose: Pose | None, cursor: tuple[int, int] | None, pinching: bool, menu_progress: float | None, menu: MenuState | None, paused: bool)`
  - `class Engine(cfg: Config, screen: tuple[int, int])` with `update(t: float, lm: Landmarks | None) -> list[Command]`, `set_paused(p: bool) -> list[Command]` (returns `[MouseUp()]` if the button was down), and a `state: EngineState` property
- `tests/handgen.py` builds synthetic hands: `hand(pose: str, at: Point = (0.5, 0.45), size: float = 0.25) -> list[list[float]]` for `"point"`, `"pinch"`, `"two"`, `"palm"`, `"fist"` and `"relaxed"` (OTHER). Each one must classify correctly with the defaults. `at` places the index tip for point/pinch/two and the palm center for palm/fist. `feed(engine, frames: list[tuple[float, lm | None]]) -> list[Command]` collects the commands.

Behavior:
- Stable pose = the raw pose seen for `pose_frames` consecutive samples; until then the previous stable pose holds. `None` landmarks make the stable pose `None` immediately.
- **POINT:** the cursor is the index tip (lm[8]) → `OneEuroFilter` → `ZoneMapper`. Emit `MoveCursor` only when the integer position changes.
- **Entering PINCH:** emit `MouseDown` (unless the menu is open). The cursor freezes for `click_freeze_s`. After that it moves relative to the pinch-start position by `(midpoint(lm[4], lm[8]) − anchor) * mapper.scale()`, clamped to the screen.
- **Leaving PINCH** (any other pose, or `None`): emit `MouseUp`. Absolute pointing resumes after `click_freeze_s`.
- **TWO:** `y = mean(lm[8].y, lm[12].y)`. On entry, `anchor = y`. Each update, `n = int((anchor − y) / scroll_step)`; if `n != 0`, emit `Scroll(n)` and set `anchor -= n * scroll_step`.
- **Paused:** `update` returns `[]` and keeps state reset.

- [ ] **Step 1: Write failing tests** (30 fps timestamps unless noted). `test_point_moves_cursor` (point at (0.5, 0.45) for 10 frames → last `MoveCursor` within 3 px of the screen center); `test_jitter_does_not_spam_moves` (±0.001 noise for 30 frames → ≤3 `MoveCursor` after settling); `test_pinch_click` (point 5 frames → pinch 5 → point 5 → exactly one `MouseDown` then one `MouseUp`, in order); `test_cursor_frozen_at_click` (no `MoveCursor` within 0.15 s after `MouseDown` even if the pinch midpoint drifts by 0.01); `test_drag_moves_cursor` (pinch held 1 s, moving 0.1 to the right → `MoveCursor` x increases by ≈ `0.1 * scale_x` ± 10 %); `test_hand_lost_mid_drag_releases` (pinch, then `None` → `MouseUp` on that same update) [Review Focus 2]; `test_pause_mid_drag_releases` (`set_paused(True)` while pinching returns `[MouseUp()]`) [Review Focus 2]; `test_scroll_up_and_down` (two moving up by 0.12 → total `Scroll` = +3; back down by 0.12 → total −3); `test_single_frame_glitch_ignored` (point stream with one "pinch" frame → no `MouseDown`).
- [ ] **Step 2: Run** `pytest tests/test_engine_pointer.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `jarvis/commands.py` and the pointer half of `jarvis/engine.py`.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** "Add gesture engine: cursor, click/drag, scroll".

### Task 6: Engine — swipes, palm-hold menu, grab

**Files:** Modify `jarvis/engine.py`. Test: `tests/test_engine_actions.py`.

**Interfaces:** As in Task 5. Labels in `MenuState.labels` come from `cfg.menu.items[i].name`.

Behavior:
- **Swipe:** keep `(t, palm_center)` for samples whose raw pose is PALM within the last `swipe_window_s` (clear it on any other raw pose). When ≥3 samples are held, `d = newest − oldest`. If `max(|dx|, |dy|) ≥ swipe_dist` and the dominant axis ≥ `swipe_axis_ratio` × the other, emit `WindowAction`: dy > 0 → `"minimize"`, dy < 0 → `"maximize"`, dx < 0 → `"prev"`, dx > 0 → `"next"`. Then clear the history and block window actions until `t + swipe_cooldown_s`. Ignore swipes while the menu is open.
- **Hold → menu:** stable PALM with palm speed (displacement over the last ~0.2 s divided by the time) < `still_speed` starts or continues `hold_start`. `progress = (t − hold_start) / menu_hold_s`, shown as `state.menu_progress` only once `t − hold_start ≥ menu_progress_show_s`. At progress ≥ 1, open the menu centered at `clamp_center(mapper.to_screen(palm_center), screen, radius + item_radius)`. Moving, a pose change or a swipe resets the hold.
- **Menu open:** POINT still moves the cursor, and `hover = hit(...)` at the cursor. Entering PINCH emits `Launch(hover)` if `hover` is not None (no `MouseDown` either way), then closes the menu. The menu also closes with no command on grab, when the hand has been lost for > `lost_close_s`, or when `t − opened_at > timeout_s`.
- **Grab:** stable FIST that began ≤ `grab_window_s` after the last stable PALM sample, held for `grab_hold_s`, where the palm moved less than `swipe_dist / 2` during the `0.3 s` before the fist. If the menu is open, close it; otherwise emit `WindowAction("close")` and block window actions until `t + grab_cooldown_s`. A fist without a recent palm does nothing.

- [ ] **Step 1: Write failing tests.** `test_swipe_each_direction` (parametrized: palm moving 0.3 in 0.25 s down/up/left/right → minimize/maximize/prev/next, exactly one action); `test_slow_move_is_not_swipe` (0.3 over 2 s → nothing); `test_diagonal_is_not_swipe` (dx = dy = 0.25 → nothing); `test_swipe_cooldown` (two swipes 0.3 s apart → one action; 1.0 s apart → two); `test_swipe_at_15fps` (same as down-swipe with 15 fps uneven gaps 0.05/0.08 s → `"minimize"`) [Review Focus 3]; `test_hold_opens_menu` (still palm 1.1 s → `state.menu` is not None; `menu_progress` is None at 0.2 s and ≈0.5 at 0.5 s); `test_hold_at_15fps_opens_menu` [Review Focus 3]; `test_menu_select_launches` (open, point at `items[2]`, pinch → `[Launch(2)]`, no `MouseDown`, menu closed); `test_menu_pinch_on_empty_closes` (pinch at center → no commands, menu closed); `test_menu_timeout` (open, point idle 8.5 s → closed); `test_menu_lost_hand_closes` (open, `None` for 2.5 s → closed); `test_grab_closes_window` (palm still 0.4 s → fist 0.3 s → `[WindowAction("close")]`); `test_grab_closes_menu_not_window` (menu open → palm → fist → menu closed, no `WindowAction`); `test_fist_alone_does_nothing` (relaxed → fist 1 s → nothing); `test_swipe_then_fist_does_not_close` (down-swipe immediately followed by a fist → only `"minimize"`); `test_paused_ignores_everything`.
- [ ] **Step 2: Run** `pytest tests/test_engine_actions.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the action half of the engine.
- [ ] **Step 4: Run** `pytest -v`. Expected: all pass, Task 5 tests included.
- [ ] **Step 5: Commit** "Add swipes, palm-hold menu and grab-to-close".

### Task 7: Tracker + model download

**Files:** Create `jarvis/tracker.py`. Test: `tests/test_tracker.py`.

**Interfaces:**
- Produces:
  - `MODEL_URL`, `MODEL_SHA256` (Global Constraints)
  - `class ModelError(Exception)`
  - `ensure_model(path: Path, url: str = MODEL_URL, sha256: str = MODEL_SHA256) -> Path`: returns an existing file with a matching hash; otherwise downloads to `path.with_suffix(".part")`, verifies, renames. A network failure or hash mismatch raises `ModelError("Не удалось скачать модель руки: …")`.
  - `class HandTracker(model_path: Path, min_conf: float = 0.5)` with `detect(frame_bgr: np.ndarray, t_ms: int) -> list[list[float]] | None` (the caller passes a frame that is already mirrored) and `close()`, plus context-manager support
  - `draw_hand(frame_bgr, lm, color=(255, 200, 0)) -> None`: draws the skeleton using `HandLandmarksConnections.HAND_CONNECTIONS`

- [ ] **Step 1: Write failing tests.** `test_ensure_model_bad_hash_raises` (`file://` URL to a temp file with the wrong content → `ModelError`, and no `.part` left behind); `test_ensure_model_unreachable_raises` (url `http://127.0.0.1:9/x` → `ModelError`) [Review Focus 5]; `test_ensure_model_existing_ok` (an existing file with matching sha → returned, no download); `test_tracker_blank_frame_returns_none` and `test_tracker_finds_hand_in_photo` (victory fixture image → 21 points). The last two are marked `skipif` when the model file or mediapipe is unavailable; the model is cached in `models/`.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement** with `urllib.request`. **Step 4: Run.** Expected: PASS. **Step 5: Commit** "Add MediaPipe hand tracker and model download".

### Task 8: Executor + platforms

**Files:** Create `jarvis/platform_base.py` (the `Platform` Protocol), `jarvis/platform_fake.py`, `jarvis/platform_win.py`, `jarvis/executor.py`. Test: `tests/test_executor.py`.

**Interfaces:**
- Produces:
  - `Platform` Protocol with these methods:
    - `screen_size() -> tuple[int, int]`
    - `move_cursor(x, y)`, `mouse_down()`, `mouse_up()`, `scroll(clicks: int)`
    - `minimize_active() -> bool`, `maximize_active() -> bool`, `close_active() -> bool` (False = skipped as protected)
    - `switch_window(backwards: bool)`
    - `launch(target: str)` (raises `OSError` on failure)
    - `set_own_windows(hwnds: set[int])`
  - `FakePlatform(screen=(1920, 1080))`: records calls in `.calls: list[tuple]`
  - `WinPlatform()`:
    - calls `SetProcessDpiAwareness(2)` (falling back to `SetProcessDPIAware`);
    - mouse and scroll go through `pynput.mouse.Controller`;
    - window operations use `GetForegroundWindow` and `GetAncestor(GA_ROOT=2)`, then a protected check (`GetClassNameW` in the protected set or hwnd in own windows) → return False;
    - `ShowWindow` SW_MINIMIZE=6 / SW_MAXIMIZE=3, `PostMessageW` WM_CLOSE=0x0010;
    - `switch_window` sends Alt+Tab (with Shift when `backwards`) via `pynput.keyboard`;
    - `launch` = `os.startfile(os.path.expandvars(target))`.
  - `Executor(platform: Platform, items: tuple[MenuItem, ...])` with `run(cmd: Command) -> str | None` returning the toast text:
    - minimize → "Свёрнуто", maximize → "Развёрнуто", prev/next → "Переключение окна" (prev = `switch_window(False)` = Alt+Tab, next = `switch_window(True)` = Alt+Shift+Tab);
    - close → "Закрываю окно";
    - a protected window → None;
    - `Launch(i)` → "Открываю: {name}", or "Не удалось открыть: {name}" when `OSError` is raised;
    - pointer commands → None.

- [ ] **Step 1: Write failing tests** with `FakePlatform`: each `WindowAction` maps to the right call and toast; `test_launch_expands_and_reports` (fake `launch` records the target; the toast is "Открываю: Браузер"); `test_launch_failure_toast` (fake raising `OSError` → "Не удалось открыть: Telegram"); `test_protected_window_no_toast` (fake `close_active` returns False → None); `test_pointer_commands_pass_through`. Also add `test_win_module_imports_on_linux` (`import jarvis.platform_win` does not crash on Linux; instantiation is skipped off Windows).
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run.** Expected: PASS. **Step 5: Commit** "Add executor and Windows/fake platforms".

### Task 9: Overlay, camera window, app wiring, launcher, README

**Files:** Create `jarvis/overlay.py`, `jarvis/app.py`, `jarvis/__main__.py`, `run.bat`, `README.md`. Test: `tests/test_app.py`.

**Interfaces:**
- Consumes everything above.
- Produces:
  - `class CameraError(Exception)`
  - `open_camera(cfg: CameraConfig) -> cv2.VideoCapture`: uses `cv2.CAP_DSHOW` on Windows; when the camera does not open or the first read fails, raises `CameraError("Камера {index} не найдена. Проверь, что она подключена и не занята другой программой, или поменяй camera.index в config.yaml")`.
  - `Snapshot(frame_bgr, state: EngineState, toast: str | None)`
  - `class Worker(threading.Thread)(cfg, cap, tracker, engine, executor)`: holds a `latest: Snapshot` under a lock and a `toggle_pause()` method.
  - `Overlay(root: tk.Tk, screen)`:
    - fullscreen, `-topmost`, `-transparentcolor` key `#010101`, with click-through ex-styles on Windows;
    - `render(state: EngineState, toast: str | None)` draws the cursor ring (cyan `#00E5FF`; filled orange `#FF9100` when pinching), the progress arc, the menu (circles + labels, hovered item highlighted) and the toast (bottom-right, 2 s);
    - `hwnds() -> set[int]`.
  - `CameraWindow(root)`: a Toplevel showing the frame with skeleton and pose name; closing it quits the app.
  - `main(argv=None) -> int`: loads `config.yaml` next to the package; on `ConfigError`, `ModelError` or `CameraError`, prints the Russian message and returns 1; otherwise runs the Tk loop. The hotkey goes through `pynput.keyboard.GlobalHotKeys({cfg.hotkey: worker.toggle_pause})`.
- `run.bat`: if `.venv` is missing, `py -3 -m venv .venv` and `pip install -r requirements.txt`; then `.venv\Scripts\python -m jarvis`.
- `README.md` (Russian): what it is, installing Python, launch, gesture table, config, troubleshooting (camera busy, lighting, tuning thresholds).

- [ ] **Step 1: Write failing tests.** `test_open_camera_missing_raises` (index 99 → `CameraError` with "Камера 99 не найдена") [Review Focus 5]; `test_main_returns_1_on_camera_error` (monkeypatch `open_camera` to raise → `main([])` returns 1 and prints the message); `test_worker_one_iteration_with_fakes` (fake capture yields 3 frames, fake tracker yields point landmarks → `FakePlatform` gets `move_cursor`, and the snapshot state has a cursor).
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** `pytest -v`. Expected: all pass.
- [ ] **Step 5: Visual check** (if Tk and Xvfb are available): render the overlay with a sample state (menu open, item 1 hovered, toast) under Xvfb, take a screenshot and look at it.
- [ ] **Step 6: Commit** "Add overlay, camera window and app entry point".
