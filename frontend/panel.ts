import { LitElement, html, css } from "lit";
import { presets, path } from "./editor";

type Curve = { name: string; segments: number[][]; revision?: string };
type Library = {
  curves: Record<string, Curve>;
  bindings: Record<string, string>;
  key?: string;
};
const labels: Record<string, string> = {
  daylight_curve: "Daylight response",
  dimming_curve: "Dimming warmth",
};
class LightflowPanel extends LitElement {
  static properties = { hass: { attribute: false } };
  declare hass: { callWS: (msg: object) => Promise<Library> };
  private library?: Library;
  private key?: string;
  private draft: Curve = { name: "", segments: [presets["Ease in-out"]] };
  private dirty = false;
  private busy = false;
  private message = "";
  private usage = false;

  private refresh = () => this.send("refresh");

  connectedCallback() {
    super.connectedCallback();
    window.addEventListener("focus", this.refresh);
  }
  disconnectedCallback() {
    window.removeEventListener("focus", this.refresh);
    super.disconnectedCallback();
  }
  firstUpdated() {
    this.send();
  }
  private select(key?: string, copy = false) {
    if (this.dirty && !confirm("Discard unsaved changes?")) return;
    const curve = key ? this.library!.curves[key] : undefined;
    this.key = copy ? undefined : key;
    this.draft = curve
      ? {
          ...curve,
          name: copy
            ? curve.name.slice(0, 59).toWellFormed() + " copy"
            : curve.name,
        }
      : { name: "", segments: [presets["Ease in-out"]] };
    this.dirty = copy;
    this.message = "";
    this.requestUpdate();
  }
  private edit(change: Partial<Curve>) {
    this.draft = { ...this.draft, ...change };
    this.dirty = true;
    this.message = "";
    this.requestUpdate();
  }
  private async send(action?: "save" | "delete" | "refresh") {
    if (this.busy || (action === "delete" && !confirm("Delete this curve?")))
      return;
    this.busy = true;
    this.requestUpdate();
    try {
      this.library = await this.hass.callWS({
        type: "lightflow/curves",
        ...(action === "refresh"
          ? {}
          : { key: this.key, revision: this.draft.revision }),
        ...(action === "save" ? this.draft : {}),
        delete: action === "delete",
      });
      if (action === "refresh") {
        if (!this.dirty && this.key)
          this.select(this.library.curves[this.key] ? this.key : undefined);
        return;
      }
      this.dirty = false;
      this.select(
        action === "save"
          ? this.library.key
          : Object.keys(this.library.curves)[0],
      );
      this.message = action === "save" ? "Saved" : "";
    } catch (e) {
      this.message = (e as Error).message;
    } finally {
      this.busy = false;
      this.requestUpdate();
    }
  }
  render() {
    const { curves = {}, bindings = {} } = this.library ?? {};
    const used = Object.keys(labels).filter(
      (k) => this.key && bindings[k] === this.key,
    );
    return html`<header>
        <ha-menu-button .hass=${this.hass}></ha-menu-button>Lightflow
        ${["Curves", "Hub settings"].map(
          (name, i) =>
            html`<button
              class=${this.usage === !!i ? "selected" : ""}
              @click=${() => {
                this.usage = !!i;
                if (this.usage) this.refresh();
                this.requestUpdate();
              }}
            >
              ${name}
            </button>`,
        )}
      </header>
      ${
        this.usage
          ? html`<article>
              <h2>Hub settings</h2>
              ${Object.entries(bindings).map(([field, id]) => html`<p>${labels[field]} · <strong>${curves[id]?.name ?? "Linear"}</strong></p>`)}
              <p>Choose curves under Reconfigure on the Lightflow hub.</p>
              <a href="/config/integrations/integration/lightflow"
                >Open integration →</a
              >
            </article>`
          : html` <main ?inert=${this.busy}>
              <aside>
                <h2>My curves</h2>
                ${Object.entries(curves).map(
                  ([id, c]) =>
                    html`<button
                      class=${id === this.key ? "selected" : ""}
                      @click=${() => this.select(id)}
                    >
                      <svg viewBox="0 0 1 1">
                        <path
                          d=${path(c.segments)}
                          transform="translate(0 1) scale(1 -1)"
                          fill="none"
                          stroke="currentColor"
                          stroke-width=".075"
                        /></svg
                      >${c.name}
                    </button>`,
                )}
                <button @click=${() => this.select()}>＋ New curve</button>
              </aside>
              <section>
                <div>
                  <input
                    aria-label="Curve name"
                    placeholder="Name your curve"
                    maxlength="64"
                    .value=${this.draft.name}
                    @input=${(e: Event) => this.edit({ name: (e.target as HTMLInputElement).value })}
                  />
                  <button
                    class="save"
                    ?disabled=${!this.dirty || !this.draft.name.trim()}
                    @click=${() => this.send("save")}
                  >
                    Save
                  </button>
                </div>
                <p>
                  ${used.length ? "Used by " + used.map((k) => labels[k]).join(" and ") : "Drag the handles or enter coordinates below."}
                </p>
                <div>
                  ${Object.entries(presets).map(([label, s]) => html`<button @click=${() => this.edit({ segments: [s] })}>${label}</button>`)}
                </div>
                <lightflow-editor
                  .segments=${this.draft.segments}
                  @edit=${(e: CustomEvent) => this.edit({ segments: e.detail })}
                ></lightflow-editor>
                <div class="bottom">
                  <span role="status">${this.message}</span>
                  ${this.key ? html`<button @click=${() => this.select(this.key, true)}>Duplicate</button><button ?disabled=${used.length > 0} @click=${() => this.send("delete")}>Delete</button>` : ""}
                </div>
              </section>
            </main>`
      }`;
  }
  static styles = css`
    :host {
      display: block;
      height: 100%;
      overflow: auto;
      background: var(--primary-background-color);
      color: var(--primary-text-color);
    }
    header,
    div,
    button {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    header {
      box-sizing: border-box;
      height: var(--header-height, 56px);
      background: var(--card-background-color);
      font-size: 20px;
      border-bottom: 1px solid var(--divider-color);
    }
    header button:first-of-type {
      margin-left: 20px;
    }
    main,
    article {
      margin: 28px auto;
      max-width: 980px;
      width: 94%;
    }
    main {
      display: grid;
      grid-template-columns: minmax(190px, 29%) 1fr;
      gap: 20px;
      align-items: start;
    }
    aside,
    section,
    article {
      box-sizing: border-box;
      padding: 22px;
      border: 1px solid var(--divider-color);
      border-radius: 16px;
      background: var(--card-background-color);
    }
    h2 {
      margin: 0 0 16px;
      font-size: 18px;
      font-weight: 500;
    }
    button,
    input {
      border: 0;
      border-radius: 10px;
      padding: 10px 12px;
      color: inherit;
      background: transparent;
      font: 500 14px var(--ha-font-family-body, sans-serif);
      cursor: pointer;
    }
    button:hover,
    .selected,
    section div:first-of-type + p + div button {
      background: color-mix(in srgb, var(--primary-color) 10%, transparent);
    }
    a,
    .selected,
    aside button:last-child,
    span {
      color: var(--primary-color);
    }
    button:disabled {
      opacity: 0.55;
      cursor: default;
    }
    aside button {
      width: 100%;
      text-align: left;
      overflow-wrap: anywhere;
      min-height: 48px;
    }
    svg {
      width: 30px;
      height: 30px;
      flex-shrink: 0;
      overflow: visible;
      margin-right: 6px;
      color: var(--primary-color);
    }
    input {
      border: 1px solid var(--divider-color);
      font-size: 18px;
      flex: 1;
      min-width: 0;
      cursor: text;
    }
    .save {
      background: var(--primary-color);
      color: var(--text-primary-color);
      padding: 12px 24px;
    }
    p {
      color: var(--secondary-text-color);
      line-height: 1.5;
    }
    div {
      flex-wrap: wrap;
    }
    .bottom {
      margin-top: 16px;
    }
    span {
      margin-right: auto;
    }
    @media (max-width: 700px) {
      main {
        grid-template-columns: 1fr;
        margin: 12px auto;
        gap: 12px;
      }
      aside,
      section {
        padding: 14px;
      }
      aside {
        max-height: 220px;
        overflow: auto;
      }
      header button:first-of-type {
        margin-left: auto;
      }
      button {
        padding: 9px 7px;
      }
      header {
        font-size: 17px;
        gap: 2px;
      }
    }
  `;
}
customElements.define("lightflow-panel", LightflowPanel);
