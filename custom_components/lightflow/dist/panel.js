import{i as e,n as t,r as n,t as r}from"./simulator.js";var i={Linear:[0,0,1,1,1,1],"Ease in":[.42,0,1,1,1,1],"Ease out":[0,0,.58,1,1,1],"Ease in-out":[.42,0,.58,1,1,1]},a=e=>`M0 0 `+e.map(e=>`C`+e.join(` `)).join(` `),o=class extends r{constructor(...e){super(...e),this.segments=[]}static{this.properties={segments:{attribute:!1}}}change(e){this.dispatchEvent(new CustomEvent(`edit`,{detail:e}))}move(e,t,n,r){let i=structuredClone(this.segments),a=i[e],o=t===4?Math.max(a[0],a[2],(i[e-1]?.[4]??0)+.001):i[e-1]?.[4]??0,s=t===4?Math.min(i[e+1][0],i[e+1][2],i[e+1][4]-.001):a[4];a[t]=Math.min(s,Math.max(o,n)),a[t+1]=Math.min(1,Math.max(0,r)),this.change(i)}pointer(e){if(!this.drag)return;let t=e.currentTarget.getBoundingClientRect(),n=e=>Math.round(e*1e3)/1e3;this.move(...this.drag,n((e.clientX-t.left)/t.width),n(1-(e.clientY-t.top)/t.height))}split(e){let t=structuredClone(this.segments),n=t[e],r=t[e-1]?.slice(4)??[0,0],i=n.slice(0,2),a=n.slice(2,4),o=n.slice(4),s=(e,t)=>e.map((e,n)=>(e+t[n])/2),c=s(r,i),l=s(a,o),u=s(i,a),d=s(c,u),f=s(u,l),p=s(d,f);t.splice(e,1,[...c,...d,...p],[...f,...l,...o]),this.change(t)}join(e){let t=structuredClone(this.segments);t.splice(e,2,[...t[e].slice(0,2),...t[e+1].slice(2)]),this.change(t)}render(){let e=this.segments;return t`<div class="plot">
        <span>100%</span><span>0%</span><span>100%</span>
        <svg
          viewBox="0 0 1 1"
          preserveAspectRatio="none"
          @pointermove=${this.pointer}
          @lostpointercapture=${()=>this.drag=void 0}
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
              d=${a(e)+` L1 0 Z`}
              fill="currentColor"
              opacity=".09"
            />
            <path
              d=${a(e)}
              stroke="currentColor"
              fill="none"
              stroke-width=".01"
            />
            ${e.map((t,r)=>n`<path d=${`M`+(e[r-1]?.slice(4)??[0,0]).join(` `)+`L`+t.slice(0,2).join(` `)+`M`+t.slice(2).join(` `)} stroke="currentColor" stroke-width=".005"/>
 ${(r===e.length-1?[0,2]:[0,2,4]).map(e=>n`<circle cx=${t[e]} cy=${t[e+1]} r=".021" stroke="currentColor" stroke-width=".009" fill=${e===4?`currentColor`:`var(--card-background-color)`} @pointerdown=${t=>{this.drag=[r,e],t.currentTarget.setPointerCapture(t.pointerId)}}/>`)}`)}
          </g>
        </svg>
      </div>
      ${e.map((n,r)=>t`<div class="row">
            ${n.slice(0,r===e.length-1?4:6).map((e,i)=>t`<label
                  >${[`X₁`,`Y₁`,`X₂`,`Y₂`,`End X`,`End Y`][i]}
                  <input
                    type="number"
                    min="0"
                    max="1"
                    step=".001"
                    .value=${String(+e.toFixed(5))}
                    @change=${t=>{let a=t.target,o=a.valueAsNumber;a.value=String(+e.toFixed(5)),Number.isFinite(o)&&this.move(r,i-i%2,i%2?n[i-1]:o,i%2?o:n[i+1])}}
                /></label>`)}
            <button
              ?disabled=${e.length>=16||n[4]-(e[r-1]?.[4]??0)<.01}
              @click=${()=>this.split(r)}
            >
              Split
            </button>
            ${r<e.length-1?t`<button @click=${()=>this.join(r)}>Join next</button>`:``}
          </div>`)} `}static{this.styles=e`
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
  `}};customElements.define(`lightflow-editor`,o);var s={daylight_curve:`Daylight response`,dimming_curve:`Dimming warmth`},c=class extends r{constructor(...e){super(...e),this.draft={name:``,segments:[i[`Ease in-out`]]},this.dirty=!1,this.busy=!1,this.message=``,this.tab=`curves`,this.refresh=()=>this.send(`refresh`)}static{this.properties={hass:{attribute:!1},narrow:{type:Boolean,reflect:!0}}}reactivateHub(e){this.tab===`hub`&&(e instanceof KeyboardEvent&&![`Enter`,` `].includes(e.key)||this.refresh())}connectedCallback(){super.connectedCallback(),window.addEventListener(`focus`,this.refresh)}disconnectedCallback(){window.removeEventListener(`focus`,this.refresh),super.disconnectedCallback()}firstUpdated(){this.send()}select(e,t=!1){if(this.dirty&&!confirm(`Discard unsaved changes?`))return;let n=e?this.library.curves[e]:void 0;this.key=t?void 0:e,this.draft=n?{...n,name:t?n.name.slice(0,59).toWellFormed()+` copy`:n.name}:{name:``,segments:[i[`Ease in-out`]]},this.dirty=t,this.message=``,this.requestUpdate()}edit(e){this.draft={...this.draft,...e},this.dirty=!0,this.message=``,this.requestUpdate()}async send(e){if(!(this.busy||e===`delete`&&!confirm(`Delete this curve?`))){this.busy=!0,this.requestUpdate();try{if(this.library=await this.hass.callWS({type:`lightflow/curves`,...e===`refresh`?{}:{key:this.key,revision:this.draft.revision},...e===`save`?this.draft:{},delete:e===`delete`}),e===`refresh`){!this.dirty&&this.key&&this.select(this.library.curves[this.key]?this.key:void 0);return}this.dirty=!1,this.select(e===`save`?this.library.key:Object.keys(this.library.curves)[0]),this.message=e===`save`?`Saved`:``}catch(e){this.message=e.message}finally{this.busy=!1,this.requestUpdate()}}}render(){let{curves:e={},bindings:n={}}=this.library??{},r=Object.keys(s).filter(e=>this.key&&n[e]===this.key);return t`<header>
        <ha-menu-button .hass=${this.hass}></ha-menu-button>
        <ha-tab-group
          .active=${this.tab}
          @wa-tab-show=${e=>{this.tab=e.detail.name,this.tab===`hub`&&this.refresh(),this.requestUpdate()}}
        >
          <ha-tab-group-tab slot="nav" panel="curves">Curves</ha-tab-group-tab>
          <ha-tab-group-tab slot="nav" panel="simulator"
            >Simulator</ha-tab-group-tab
          >
          <ha-tab-group-tab
            slot="nav"
            panel="hub"
            @click=${this.reactivateHub}
            @keydown=${this.reactivateHub}
            >Hub settings</ha-tab-group-tab
          >
        </ha-tab-group>
      </header>
      ${this.tab===`simulator`?t`<lightflow-simulator .hass=${this.hass}></lightflow-simulator>`:this.tab===`hub`?t`<article>
              <h2>Hub settings</h2>
              ${Object.entries(n).map(([n,r])=>t`<p>${s[n]} · <strong>${e[r]?.name??`Linear`}</strong></p>`)}
              <p>Choose curves under Reconfigure on the Lightflow hub.</p>
              <a href="/config/integrations/integration/lightflow"
                >Open integration →</a
              >
            </article>`:t` <main ?inert=${this.busy}>
              <aside>
                <h2>My curves</h2>
                ${Object.entries(e).map(([e,n])=>t`<button
                      class=${e===this.key?`selected`:``}
                      @click=${()=>this.select(e)}
                    >
                      <svg viewBox="0 0 1 1">
                        <path
                          d=${a(n.segments)}
                          transform="translate(0 1) scale(1 -1)"
                          fill="none"
                          stroke="currentColor"
                          stroke-width=".075"
                        /></svg
                      >${n.name}
                    </button>`)}
                <button @click=${()=>this.select()}>＋ New curve</button>
              </aside>
              <section>
                <div>
                  <input
                    aria-label="Curve name"
                    placeholder="Name your curve"
                    maxlength="64"
                    .value=${this.draft.name}
                    @input=${e=>this.edit({name:e.target.value})}
                  />
                  <button
                    class="save"
                    ?disabled=${!this.dirty||!this.draft.name.trim()}
                    @click=${()=>this.send(`save`)}
                  >
                    Save
                  </button>
                </div>
                <p>
                  ${r.length?`Used by `+r.map(e=>s[e]).join(` and `):`Drag the handles or enter coordinates below.`}
                </p>
                <div>
                  ${Object.entries(i).map(([e,n])=>t`<button @click=${()=>this.edit({segments:[n]})}>${e}</button>`)}
                </div>
                <lightflow-editor
                  .segments=${this.draft.segments}
                  @edit=${e=>this.edit({segments:e.detail})}
                ></lightflow-editor>
                <div class="bottom">
                  <span role="status">${this.message}</span>
                  ${this.key?t`<button @click=${()=>this.select(this.key,!0)}>Duplicate</button><button ?disabled=${r.length>0} @click=${()=>this.send(`delete`)}>Delete</button>`:``}
                </div>
              </section>
            </main>`}`}static{this.styles=e`
    :host {
      display: block;
      height: 100%;
      overflow: auto;
      background: var(--primary-background-color);
      color: var(--primary-text-color);
    }
    div,
    button {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    header {
      display: flex;
      align-items: center;
      box-sizing: border-box;
      position: sticky;
      top: 0;
      z-index: 1;
      height: var(--header-height, 56px);
      padding: 0 12px;
      background: var(--app-header-background-color);
      color: var(--app-header-text-color);
      border-bottom: var(--app-header-border-bottom, none);
    }
    :host([narrow]) header {
      padding: 0 4px;
    }
    ha-tab-group {
      --ha-tab-indicator-color: var(
        --app-header-selection-bar-color,
        var(--app-header-text-color)
      );
      --ha-tab-active-text-color: var(--app-header-text-color);
      --ha-tab-track-color: transparent;
      min-width: 0;
      height: 100%;
    }
    ha-tab-group::part(nav) {
      padding: 0;
    }
    ha-tab-group-tab {
      line-height: var(--ha-line-height-normal, 1.6);
      height: var(--header-height, 56px);
    }
    ha-tab-group-tab::part(base) {
      padding-inline-start: var(--ha-tab-padding-start, var(--wa-space-l));
      padding-inline-end: var(--ha-tab-padding-end, var(--wa-space-l));
      padding-top: calc((var(--header-height, 56px) - 20px) / 2);
    }
    lightflow-simulator,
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
      button {
        padding: 9px 7px;
      }
    }
  `}};customElements.define(`lightflow-panel`,c);