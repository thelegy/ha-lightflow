import { LitElement, html, svg, css } from "lit";

export const presets: Record<string, number[]> = {
  Linear: [0, 0, 1, 1, 1, 1],
  "Ease in": [0.42, 0, 1, 1, 1, 1],
  "Ease out": [0, 0, 0.58, 1, 1, 1],
  "Ease in-out": [0.42, 0, 0.58, 1, 1, 1],
};
export const path = (segments: number[][]) =>
  "M0 0 " + segments.map((s) => "C" + s.join(" ")).join(" ");

export class CurveEditor extends LitElement {
  static properties = { segments: { attribute: false } };
  segments: number[][] = [];
  private drag?: [number, number];
  private change(next: number[][]) {
    this.dispatchEvent(new CustomEvent("edit", { detail: next }));
  }
  private move(i: number, j: number, x: number, y: number) {
    const rows = structuredClone(this.segments);
    const row = rows[i];
    const min =
      j === 4
        ? Math.max(row[0], row[2], (rows[i - 1]?.[4] ?? 0) + 0.001)
        : (rows[i - 1]?.[4] ?? 0);
    const max =
      j === 4
        ? Math.min(rows[i + 1][0], rows[i + 1][2], rows[i + 1][4] - 0.001)
        : row[4];
    row[j] = Math.min(max, Math.max(min, x));
    row[j + 1] = Math.min(1, Math.max(0, y));
    this.change(rows);
  }
  private pointer(e: PointerEvent) {
    if (!this.drag) return;
    const rect = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
    const round = (v: number) => Math.round(v * 1000) / 1000;
    this.move(
      ...this.drag,
      round((e.clientX - rect.left) / rect.width),
      round(1 - (e.clientY - rect.top) / rect.height),
    );
  }
  private split(i: number) {
    const rows = structuredClone(this.segments);
    const s = rows[i],
      a = rows[i - 1]?.slice(4) ?? [0, 0],
      b = s.slice(0, 2),
      c = s.slice(2, 4),
      d = s.slice(4);
    const mid = (p: number[], q: number[]) => p.map((v, k) => (v + q[k]) / 2);
    const l = mid(a, b),
      r = mid(c, d),
      m = mid(b, c),
      u = mid(l, m),
      v = mid(m, r),
      center = mid(u, v);
    rows.splice(i, 1, [...l, ...u, ...center], [...v, ...r, ...d]);
    this.change(rows);
  }
  private join(i: number) {
    const rows = structuredClone(this.segments);
    rows.splice(i, 2, [...rows[i].slice(0, 2), ...rows[i + 1].slice(2)]);
    this.change(rows);
  }
  render() {
    const rows = this.segments;
    return html`<div class="plot">
        <span>100%</span><span>0%</span><span>100%</span>
        <svg
          viewBox="0 0 1 1"
          preserveAspectRatio="none"
          @pointermove=${this.pointer}
          @lostpointercapture=${() => (this.drag = undefined)}
        >
          <g transform="translate(0 1) scale(1 -1)">
            <path
              d="M0 0L1 1"
              stroke-dasharray=".015 .015"
              stroke="var(--secondary-text-color)"
              opacity=".5"
              stroke-width=".004"
            />
            <path
              d=${path(rows) + " L1 0 Z"}
              fill="currentColor"
              opacity=".09"
            />
            <path
              d=${path(rows)}
              stroke="currentColor"
              fill="none"
              stroke-width=".01"
            />
            ${rows.map(
              (
                s,
                i,
              ) => svg`<path d=${"M" + (rows[i - 1]?.slice(4) ?? [0, 0]).join(" ") + "L" + s.slice(0, 2).join(" ") + "M" + s.slice(2).join(" ")} stroke="currentColor" stroke-width=".005"/>
 ${(i === rows.length - 1 ? [0, 2] : [0, 2, 4]).map(
   (j) =>
     svg`<circle cx=${s[j]} cy=${s[j + 1]} r=".021" stroke="currentColor" stroke-width=".009" fill=${j === 4 ? "currentColor" : "var(--card-background-color)"} @pointerdown=${(
       e: PointerEvent,
     ) => {
       this.drag = [i, j];
       (e.currentTarget as Element).setPointerCapture(e.pointerId);
     }}/>`,
 )}`,
            )}
          </g>
        </svg>
      </div>
      ${rows.map(
        (s, i) =>
          html`<div class="row">
            ${s.slice(0, i === rows.length - 1 ? 4 : 6).map(
              (n, j) =>
                html`<label
                  >${["X₁", "Y₁", "X₂", "Y₂", "End X", "End Y"][j]}
                  <input
                    type="number"
                    min="0"
                    max="1"
                    step=".001"
                    .value=${String(+n.toFixed(5))}
                    @change=${(e: Event) => {
                      const el = e.target as HTMLInputElement;
                      const value = el.valueAsNumber;
                      el.value = String(+n.toFixed(5));
                      if (Number.isFinite(value))
                        this.move(
                          i,
                          j - (j % 2),
                          j % 2 ? s[j - 1] : value,
                          j % 2 ? value : s[j + 1],
                        );
                    }}
                /></label>`,
            )}
            <button
              ?disabled=${rows.length >= 16 || s[4] - (rows[i - 1]?.[4] ?? 0) < 0.01}
              @click=${() => this.split(i)}
            >
              Split
            </button>
            ${i < rows.length - 1 ? html`<button @click=${() => this.join(i)}>Join next</button>` : ""}
          </div>`,
      )} `;
  }
  static styles = css`
    .plot {
      position: relative;
      margin: 28px auto 34px;
      width: min(78%, 40vh, 400px);
      aspect-ratio: 1;
      color: var(--primary-color);
      background:
        linear-gradient(var(--divider-color) 1px, transparent 1px),
        linear-gradient(90deg, var(--divider-color) 1px, transparent 1px);
      background-size: 10% 10%;
      border: 1px solid var(--divider-color);
    }
    span {
      position: absolute;
      font-size: 12px;
      color: var(--secondary-text-color);
      right: 104%;
      top: -6px;
    }
    span + span {
      top: 102%;
    }
    span:last-of-type {
      right: -12px;
    }
    svg {
      width: 100%;
      height: 100%;
      overflow: visible;
      touch-action: none;
    }
    circle {
      cursor: grab;
    }
    .row {
      display: flex;
      align-items: end;
      gap: 8px;
      flex-wrap: wrap;
      margin-top: 12px;
    }
    label {
      font-size: 13px;
      flex: 1;
      min-width: 64px;
      color: var(--secondary-text-color);
    }
    input,
    button {
      box-sizing: border-box;
      font: inherit;
      color: var(--primary-text-color);
      background: transparent;
      padding: 8px;
      border: 1px solid var(--divider-color);
      border-radius: 8px;
      height: 40px;
    }
    input {
      width: 100%;
      margin-top: 5px;
      font-size: 15px;
    }
    button {
      cursor: pointer;
      color: var(--primary-color);
    }
  `;
}
customElements.define("lightflow-editor", CurveEditor);
