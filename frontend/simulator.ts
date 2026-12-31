import { css, html, LitElement } from "lit";
import type { discover } from "./playback";
import type { Transition } from "../engine/native.ts";
import { lampRGB, lamps } from "./lamps";
import dusk from "../animations/dusk.ts?raw";
import aurora from "../animations/aurora.ts?raw";
import ocean from "../animations/ocean.ts?raw";
import presets from "../custom_components/lightflow/animations/presets.ts?raw";
import logo from "../logo.svg";
import { stageStyles } from "./stage";

type Animation = { id: string; source: string };
type Hass = { callWS<T>(msg: object): Promise<T> };
const examples = [
  { id: "dusk", name: "Dusk", source: dusk },
  { id: "wave", name: "Wave", source: ocean },
  { id: "tide", name: "Rising tide", source: ocean },
  { id: "sky", name: "Northern sky", source: aurora },
  { id: "pairs", name: "Alternating pairs", source: aurora },
  { id: "sparkle", name: "Sparkle", source: aurora },
  { id: "spectrum", name: "Spectrum", source: presets },
  { id: "breathe", name: "Breathe", source: presets },
];

function createWorker() {
  return new Worker(new URL("./worker.ts", import.meta.url), {
    type: "module",
  });
}

class LightflowSimulator extends LitElement {
  declare hass?: Hass;
  private installed: string[] = [];
  private local = new Map<string, Animation>();
  private cancelImport?: () => void;
  private selection = examples[0].id;
  private worker?: Worker;
  private timeout?: number;
  private frame = 0;
  private paused = false;
  private elapsed = 0;
  private last = 0;
  private until = 0;
  private error = "";
  private libraryError = "";
  private fades: Transition[][] = [];
  private bulbs: HTMLElement[] = [];

  connectedCallback() {
    super.connectedCallback();
    void this.updateComplete.then(() => {
      if (!this.isConnected) return;
      this.bulbs = Array.from(this.renderRoot.querySelectorAll(".pendant"));
      this.start();
      this.hass
        ?.callWS<string[]>({ type: "lightflow/animations" })
        .then((effects) => {
          this.installed = effects;
          this.requestUpdate();
        })
        .catch(() => {
          this.libraryError = "Could not load installed animations.";
          this.requestUpdate();
        });
    });
  }

  disconnectedCallback() {
    this.cancelImport?.();
    this.stop();
    super.disconnectedCallback();
  }

  private openFiles(event: Event) {
    const input = event.target as HTMLInputElement;
    const files = new Map(
      Array.from(input.files ?? [], (file) => [file.name, file]),
    );
    input.value = ""; // Allow reopening the same file after editing.
    if (!files.size) return;

    // Discovery is disposable. Keep the current preview running on failure.
    const worker = createWorker();
    const finish = (error = "") => {
      clearTimeout(timer);
      worker.terminate();
      this.cancelImport = undefined;
      this.libraryError = error;
      this.requestUpdate();
    };
    const timer = window.setTimeout(
      () => finish("Opening files timed out."),
      10000,
    );
    this.cancelImport = finish;
    this.libraryError = "";
    this.requestUpdate();
    worker.onerror = () => finish("Could not read the animation files.");
    worker.onmessage = ({ data }) => {
      if (data.error) return finish(data.error);
      const collections: Awaited<ReturnType<typeof discover>>[] =
        data.collections;
      for (const { name, source, ids } of collections) {
        for (const key of this.local.keys()) {
          if (key.startsWith(name + "/")) this.local.delete(key);
        }
        for (const id of ids) this.local.set(name + "/" + id, { source, id });
      }
      finish(data.errors.join(" "));
      if (collections.length) {
        const { name, ids } = collections[0];
        this.selection = name + "/" + ids[0];
        this.start();
      }
    };
    worker.postMessage({ files: [...files.values()] });
  }

  private stop() {
    cancelAnimationFrame(this.frame);
    clearTimeout(this.timeout);
    this.timeout = undefined;
    this.worker?.terminate();
    this.worker = undefined;
  }

  private fail(message: string) {
    this.stop();
    this.error = message;
    this.requestUpdate();
  }

  private requestWindow(animation?: Animation) {
    this.timeout = window.setTimeout(
      () => this.fail("Animation timed out"),
      10000,
    );
    this.worker!.postMessage(animation);
  }

  private async start() {
    this.stop();
    this.error = "";
    this.paused = false;
    this.elapsed = this.until = 0;
    this.fades = lamps.map(() => []);
    this.requestUpdate();
    this.bulbs.forEach((bulb) => bulb.removeAttribute("style"));
    let worker: Worker | undefined;
    try {
      worker = this.worker = createWorker();
      worker.onerror = () => {
        if (worker === this.worker) this.fail("Could not run the simulator");
      };
      worker.onmessage = ({ data }) => {
        if (worker !== this.worker) return;
        clearTimeout(this.timeout);
        this.timeout = undefined;
        if (data.error) return this.fail(data.error);
        this.fades.forEach((list, i) => list.push(...data.fades[i]));
        const first = !this.until;
        this.until = data.until;
        if (first) {
          this.last = performance.now();
          this.frame = requestAnimationFrame(this.draw);
          this.requestUpdate();
        }
      };
      const animation =
        this.local.get(this.selection) ??
        examples.find((a) => a.id === this.selection) ??
        (await this.hass!.callWS<Animation>({
          type: "lightflow/animations",
          effect: this.selection,
        }));
      if (worker === this.worker) this.requestWindow(animation);
    } catch (error) {
      if (worker === this.worker) this.fail((error as Error).message);
    }
  }

  private draw = (now: number) => {
    const seconds = Math.min(
      this.until,
      this.elapsed + Math.max(0, now - this.last) / 1000,
    );
    if (Math.floor(seconds) !== Math.floor(this.elapsed)) this.requestUpdate();
    this.elapsed = seconds;
    this.last = now;
    if (seconds >= this.until - 5 && this.timeout === undefined)
      this.requestWindow();
    this.bulbs.forEach((bulb, i) => {
      const queue = this.fades[i];
      while (queue.length > 1 && queue[1].at <= seconds) queue.shift();
      const rgb = lampRGB(
        i,
        queue[0]?.at <= seconds ? queue[0] : undefined,
        seconds,
      );
      bulb.style.setProperty("--light", rgb.join(" "));
      bulb.style.setProperty("--level", String(Math.max(...rgb) / 255));
    });
    this.frame = requestAnimationFrame(this.draw);
  };

  private toggle() {
    this.paused = !this.paused;
    if (this.paused) cancelAnimationFrame(this.frame);
    else {
      this.last = performance.now();
      this.frame = requestAnimationFrame(this.draw);
    }
    this.requestUpdate();
  }

  render() {
    const format = (n: number) => String(Math.floor(n)).padStart(2, "0");
    const action = this.paused ? "Play" : "Pause";
    return html`
      <header>
        <h1>
          ${this.hass ? "Animation simulator" : html`<img src=${logo} alt="" />Lightflow <span>Simulator</span>`}
        </h1>
        <span>
          <svg viewBox="0 0 24 24">
            <path
              d="M10 21h4m-5-4h6c0-3 3.5-4 3.5-8a6.5 6.5 0 0 0-13 0c0 4 3.5 5 3.5 8Z"
            />
          </svg>
          ${lamps.length} virtual lamps
        </span>
      </header>
      <section>
        <div class="stage" role="img" aria-label="Six simulated pendant lights">
          ${lamps.map(
            () =>
              html` <div class="pendant">
                <div class="cord"></div>
                <div class="socket"></div>
                <div class="globe"></div>
                <div class="pool"></div>
              </div>`,
          )}
        </div>
        <footer>
          <label>
            <svg viewBox="0 0 24 24">
              <path d="M2 12h3l3-8 5 16 3-10 2 4h4" />
            </svg>
            <select
              aria-label="Animation"
              @change=${(e: Event) => {
                this.selection = (e.target as HTMLSelectElement).value;
                this.start();
              }}
            >
              <optgroup label="Examples">
                ${examples.map((a) => html`<option value=${a.id}>${a.name}</option>`)}
              </optgroup>
              ${
                this.local.size
                  ? html` <optgroup label="Local files">
                      ${Array.from(this.local.keys(), (key) => html`<option value=${key} .selected=${key === this.selection}>${key}</option>`)}
                    </optgroup>`
                  : ""
              }
              ${
                this.installed.length
                  ? html` <optgroup label="Home Assistant">
                      ${this.installed.map((effect) => html`<option value=${effect}>${effect}</option>`)}
                    </optgroup>`
                  : ""
              }
            </select>
            <svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6" /></svg>
          </label>
          ${
            this.hass
              ? ""
              : html` <input
                    hidden
                    type="file"
                    accept=".ts,.js"
                    multiple
                    @change=${this.openFiles}
                  />
                  <button
                    class="open"
                    title="Open local animation files"
                    aria-label="Open files"
                    ?disabled=${!!this.cancelImport}
                    @click=${() => this.renderRoot.querySelector("input")!.click()}
                  >
                    <svg viewBox="0 0 24 24">
                      <path
                        d="M3 19V5a1 1 0 0 1 1-1h5l2 3h8a1 1 0 0 1 1 1v2M3 19l3-9h16l-3 9Z"
                      />
                    </svg>
                    <span
                      >${this.cancelImport ? "Opening…" : "Open files"}</span
                    >
                  </button>`
          }
          <time
            >${this.until || this.error ? format(this.elapsed / 60) + ":" + format(this.elapsed % 60) : "Loading…"}</time
          >
          <button title="Restart" aria-label="Restart" @click=${this.start}>
            <svg viewBox="0 0 24 24">
              <path d="M3 4v6h6M3.3 10a9 9 0 1 1 .8 6" />
            </svg>
          </button>
          <button
            class="play"
            title=${action}
            aria-label=${action}
            ?disabled=${!this.until || !!this.error}
            @click=${this.toggle}
          >
            <svg viewBox="0 0 24 24">
              <path
                fill="currentColor"
                stroke="none"
                d=${this.paused ? "M6 3v18l15-9Z" : "M5 4h5v16H5zm9 0h5v16h-5z"}
              />
            </svg>
          </button>
        </footer>
        ${this.error ? html`<p role="alert">${this.error}</p>` : ""}
        ${this.libraryError ? html`<p role="alert">${this.libraryError}</p>` : ""}
      </section>
    `;
  }

  static styles = [
    stageStyles,
    css`
      :host {
        display: block;
        --muted: var(--secondary-text-color, #a4acba);
        --line: var(--divider-color, #353940);
        --accent: var(--primary-color, #86e5d2);
        container-type: inline-size;
      }
      header,
      h1,
      span,
      footer,
      label,
      button {
        display: flex;
        align-items: center;
        gap: 10px;
      }
      header {
        justify-content: space-between;
        margin-bottom: 20px;
      }
      h1 {
        font-size: 24px;
        font-weight: 600;
        letter-spacing: -0.03em;
        margin: 0;
      }
      img {
        width: 40px;
      }
      span,
      time {
        color: var(--muted);
        font-size: 14px;
        font-weight: 450;
        gap: 6px;
      }
      h1 span {
        font-size: inherit;
        padding-left: 14px;
        margin-left: 4px;
        border-left: 1px solid var(--line);
      }
      svg {
        width: 20px;
        height: 20px;
        stroke: currentColor;
        fill: none;
        stroke-width: 1.8;
        stroke-linecap: round;
        stroke-linejoin: round;
      }
      section {
        border-radius: 20px;
        border: 1px solid var(--line);
        overflow: hidden;
        background: var(--card-background-color, #1c1f25);
        box-shadow: 0 8px 22px #0000000a;
      }
      footer {
        border-top: 1px solid var(--line);
        padding: 22px 26px;
        gap: 14px;
      }
      label {
        position: relative;
        min-width: 0;
        width: 265px;
        margin-right: auto;
      }
      label svg {
        position: absolute;
        pointer-events: none;
        left: 16px;
        color: var(--accent);
      }
      label svg:last-child {
        left: auto;
        right: 14px;
        color: var(--muted);
      }
      select,
      button {
        border: 1px solid var(--line);
        border-radius: 12px;
        cursor: pointer;
        height: 48px;
        background: var(--primary-background-color, #14171c);
        color: inherit;
      }
      select {
        width: 100%;
        appearance: none;
        padding: 0 42px 0 48px;
        text-overflow: ellipsis;
        font: inherit;
        font-weight: 500;
      }
      time {
        font-variant-numeric: tabular-nums;
        font-size: 16px;
        margin: 0 8px;
      }
      button {
        width: 48px;
        border-radius: 50%;
        flex: none;
        justify-content: center;
        background: transparent;
      }
      label:has(+ input) {
        margin-right: 0;
      }
      .open {
        margin-right: auto;
        width: auto;
        border-radius: 12px;
        padding: 0 16px;
      }
      .open span {
        font:
          500 14px system-ui,
          sans-serif;
        color: inherit;
      }
      .play {
        background: var(--accent);
        color: var(--text-primary-color, #101c20);
        border: none;
      }
      button:hover,
      select:hover {
        border-color: var(--accent);
      }
      button:disabled {
        opacity: 0.5;
        cursor: default;
      }
      p {
        margin: 0 24px 24px;
        overflow-wrap: anywhere;
      }
      @container (max-width: 700px) {
        .open {
          padding: 0;
          width: 48px;
        }
        .open span {
          display: none;
        }
      }
      @container (max-width: 560px) {
        h1 {
          font-size: 18px;
          gap: 6px;
        }
        img {
          width: 32px;
        }
        h1 span {
          padding-left: 10px;
        }
        header > span {
          font-size: 12px;
        }
        header > span svg,
        time {
          display: none;
        }
        footer {
          padding: 14px;
          gap: 8px;
        }
        button,
        .open {
          width: 42px;
          height: 42px;
        }
        select {
          font-size: 14px;
          height: 44px;
          padding: 0 32px 0 12px;
        }
        label svg:first-child {
          display: none;
        }
        label svg:last-child {
          right: 8px;
        }
        section {
          border-radius: 14px;
        }
      }
      @container (max-width: 330px) {
        header > span {
          display: none;
        }
      }
    `,
  ];
}
customElements.define("lightflow-simulator", LightflowSimulator);
