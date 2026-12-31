var e=globalThis,t=e.ShadowRoot&&(e.ShadyCSS===void 0||e.ShadyCSS.nativeShadow)&&`adoptedStyleSheets`in Document.prototype&&`replace`in CSSStyleSheet.prototype,n=Symbol(),r=new WeakMap,i=class{constructor(e,t,r){if(this._$cssResult$=!0,r!==n)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,n=this.t;if(t&&e===void 0){let t=n!==void 0&&n.length===1;t&&(e=r.get(n)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),t&&r.set(n,e))}return e}toString(){return this.cssText}},a=e=>new i(typeof e==`string`?e:e+``,void 0,n),o=(e,...t)=>new i(e.length===1?e[0]:t.reduce((t,n,r)=>t+(e=>{if(!0===e._$cssResult$)return e.cssText;if(typeof e==`number`)return e;throw Error(`Value passed to 'css' function must be a 'css' function result: `+e+`. Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.`)})(n)+e[r+1],e[0]),e,n),s=(n,r)=>{if(t)n.adoptedStyleSheets=r.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let t of r){let r=document.createElement(`style`),i=e.litNonce;i!==void 0&&r.setAttribute(`nonce`,i),r.textContent=t.cssText,n.appendChild(r)}},c=t?e=>e:e=>e instanceof CSSStyleSheet?(e=>{let t=``;for(let n of e.cssRules)t+=n.cssText;return a(t)})(e):e,{is:l,defineProperty:u,getOwnPropertyDescriptor:d,getOwnPropertyNames:f,getOwnPropertySymbols:p,getPrototypeOf:ee}=Object,m=globalThis,te=m.trustedTypes,ne=te?te.emptyScript:``,re=m.reactiveElementPolyfillSupport,h=(e,t)=>e,g={toAttribute(e,t){switch(t){case Boolean:e=e?ne:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,t){let n=e;switch(t){case Boolean:n=e!==null;break;case Number:n=e===null?null:Number(e);break;case Object:case Array:try{n=JSON.parse(e)}catch{n=null}}return n}},_=(e,t)=>!l(e,t),v={attribute:!0,type:String,converter:g,reflect:!1,useDefault:!1,hasChanged:_};Symbol.metadata??=Symbol(`metadata`),m.litPropertyMetadata??=new WeakMap;var y=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=v){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),r=this.getPropertyDescriptor(e,n,t);r!==void 0&&u(this.prototype,e,r)}}static getPropertyDescriptor(e,t,n){let{get:r,set:i}=d(this.prototype,e)??{get(){return this[t]},set(e){this[t]=e}};return{get:r,set(t){let a=r?.call(this);i?.call(this,t),this.requestUpdate(e,a,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??v}static _$Ei(){if(this.hasOwnProperty(h(`elementProperties`)))return;let e=ee(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(h(`finalized`)))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(h(`properties`))){let e=this.properties,t=[...f(e),...p(e)];for(let n of t)this.createProperty(n,e[n])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[e,n]of t)this.elementProperties.set(e,n)}this._$Eh=new Map;for(let[e,t]of this.elementProperties){let n=this._$Eu(e,t);n!==void 0&&this._$Eh.set(n,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let e of n)t.unshift(c(e))}else e!==void 0&&t.push(c(e));return t}static _$Eu(e,t){let n=t.attribute;return!1===n?void 0:typeof n==`string`?n:typeof e==`string`?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return s(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),r=this.constructor._$Eu(e,n);if(r!==void 0&&!0===n.reflect){let i=(n.converter?.toAttribute===void 0?g:n.converter).toAttribute(t,n.type);this._$Em=e,i==null?this.removeAttribute(r):this.setAttribute(r,i),this._$Em=null}}_$AK(e,t){let n=this.constructor,r=n._$Eh.get(e);if(r!==void 0&&this._$Em!==r){let e=n.getPropertyOptions(r),i=typeof e.converter==`function`?{fromAttribute:e.converter}:e.converter?.fromAttribute===void 0?g:e.converter;this._$Em=r;let a=i.fromAttribute(t,e.type);this[r]=a??this._$Ej?.get(r)??a,this._$Em=null}}requestUpdate(e,t,n,r=!1,i){if(e!==void 0){let a=this.constructor;if(!1===r&&(i=this[e]),n??=a.getPropertyOptions(e),!((n.hasChanged??_)(i,t)||n.useDefault&&n.reflect&&i===this._$Ej?.get(e)&&!this.hasAttribute(a._$Eu(e,n))))return;this.C(e,t,n)}!1===this.isUpdatePending&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:r,wrapped:i},a){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,a??t??this[e]),!0!==i||a!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),!0===r&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[e,t]of this._$Ep)this[e]=t;this._$Ep=void 0}let e=this.constructor.elementProperties;if(e.size>0)for(let[t,n]of e){let{wrapped:e}=n,r=this[t];!0!==e||this._$AL.has(t)||r===void 0||this.C(t,void 0,n,r)}}let e=!1,t=this._$AL;try{(e=this.shouldUpdate(t))?(this.willUpdate(t),this._$EO?.forEach(e=>e.hostUpdate?.()),this.update(t)):this._$EM()}catch(t){throw e=!1,this._$EM(),t}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(e){}firstUpdated(e){}};y.elementStyles=[],y.shadowRootOptions={mode:`open`},y[h(`elementProperties`)]=new Map,y[h(`finalized`)]=new Map,re?.({ReactiveElement:y}),(m.reactiveElementVersions??=[]).push(`2.1.2`);var b=globalThis,ie=e=>e,x=b.trustedTypes,S=x?x.createPolicy(`lit-html`,{createHTML:e=>e}):void 0,C=`$lit$`,w=`lit$${Math.random().toFixed(9).slice(2)}$`,T=`?`+w,ae=`<${T}>`,E=document,D=()=>E.createComment(``),O=e=>e===null||typeof e!=`object`&&typeof e!=`function`,k=Array.isArray,oe=e=>k(e)||typeof e?.[Symbol.iterator]==`function`,A=`[ 	
\f\r]`,j=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,M=/-->/g,se=/>/g,N=RegExp(`>|${A}(?:([^\\s"'>=/]+)(${A}*=${A}*(?:[^ 	
\r"'\`<>=]|("|')|))|$)`,`g`),P=/'/g,F=/"/g,I=/^(?:script|style|textarea|title)$/i,L=e=>(t,...n)=>({_$litType$:e,strings:t,values:n}),R=L(1),z=L(2),B=Symbol.for(`lit-noChange`),V=Symbol.for(`lit-nothing`),H=new WeakMap,U=E.createTreeWalker(E,129);function W(e,t){if(!k(e)||!e.hasOwnProperty(`raw`))throw Error(`invalid template strings array`);return S===void 0?t:S.createHTML(t)}var ce=(e,t)=>{let n=e.length-1,r=[],i,a=t===2?`<svg>`:t===3?`<math>`:``,o=j;for(let t=0;t<n;t++){let n=e[t],s,c,l=-1,u=0;for(;u<n.length&&(o.lastIndex=u,(c=o.exec(n))!==null);)u=o.lastIndex,o===j?c[1]===`!--`?o=M:c[1]===void 0?c[2]===void 0?c[3]!==void 0&&(o=N):(I.test(c[2])&&(i=RegExp(`</`+c[2],`g`)),o=N):o=se:o===N?c[0]===`>`?(o=i??j,l=-1):c[1]===void 0?l=-2:(l=o.lastIndex-c[2].length,s=c[1],o=c[3]===void 0?N:c[3]===`"`?F:P):o===F||o===P?o=N:o===M||o===se?o=j:(o=N,i=void 0);let d=o===N&&e[t+1].startsWith(`/>`)?` `:``;a+=o===j?n+ae:l>=0?(r.push(s),n.slice(0,l)+C+n.slice(l)+w+d):n+w+(l===-2?t:d)}return[W(e,a+(e[n]||`<?>`)+(t===2?`</svg>`:t===3?`</math>`:``)),r]},G=class e{constructor({strings:t,_$litType$:n},r){let i;this.parts=[];let a=0,o=0,s=t.length-1,c=this.parts,[l,u]=ce(t,n);if(this.el=e.createElement(l,r),U.currentNode=this.el.content,n===2||n===3){let e=this.el.content.firstChild;e.replaceWith(...e.childNodes)}for(;(i=U.nextNode())!==null&&c.length<s;){if(i.nodeType===1){if(i.hasAttributes())for(let e of i.getAttributeNames())if(e.endsWith(C)){let t=u[o++],n=i.getAttribute(e).split(w),r=/([.?@])?(.*)/.exec(t);c.push({type:1,index:a,name:r[2],strings:n,ctor:r[1]===`.`?ue:r[1]===`?`?de:r[1]===`@`?et:J}),i.removeAttribute(e)}else e.startsWith(w)&&(c.push({type:6,index:a}),i.removeAttribute(e));if(I.test(i.tagName)){let e=i.textContent.split(w),t=e.length-1;if(t>0){i.textContent=x?x.emptyScript:``;for(let n=0;n<t;n++)i.append(e[n],D()),U.nextNode(),c.push({type:2,index:++a});i.append(e[t],D())}}}else if(i.nodeType===8){if(i.data===T)c.push({type:2,index:a});else{let e=-1;for(;(e=i.data.indexOf(w,e+1))!==-1;)c.push({type:7,index:a}),e+=w.length-1}}a++}}static createElement(e,t){let n=E.createElement(`template`);return n.innerHTML=e,n}};function K(e,t,n=e,r){if(t===B)return t;let i=r===void 0?n._$Cl:n._$Co?.[r],a=O(t)?void 0:t._$litDirective$;return i?.constructor!==a&&(i?._$AO?.(!1),a===void 0?i=void 0:(i=new a(e))._$AT(e,n,r),r===void 0?n._$Cl=i:(n._$Co??=[])[r]=i),i!==void 0&&(t=K(e,i._$AS(e,t.values),i,r)),t}var le=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,r=(e?.creationScope??E).importNode(t,!0);U.currentNode=r;let i=U.nextNode(),a=0,o=0,s=n[0];for(;s!==void 0;){if(a===s.index){let t;s.type===2?t=new q(i,i.nextSibling,this,e):s.type===1?t=new s.ctor(i,s.name,s.strings,this,e):s.type===6&&(t=new tt(i,this,e)),this._$AV.push(t),s=n[++o]}a!==s?.index&&(i=U.nextNode(),a++)}return U.currentNode=E,r}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings===void 0?n._$AI(e[t]):(n._$AI(e,n,t),t+=n.strings.length-2)),t++}},q=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,r){this.type=2,this._$AH=V,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=r,this._$Cv=r?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=K(this,e,t),O(e)?e===V||e==null||e===``?(this._$AH!==V&&this._$AR(),this._$AH=V):e!==this._$AH&&e!==B&&this._(e):e._$litType$===void 0?e.nodeType===void 0?oe(e)?this.k(e):this._(e):this.T(e):this.$(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==V&&O(this._$AH)?this._$AA.nextSibling.data=e:this.T(E.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,r=typeof n==`number`?this._$AC(e):(n.el===void 0&&(n.el=G.createElement(W(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===r)this._$AH.p(t);else{let e=new le(r,this),n=e.u(this.options);e.p(t),this.T(n),this._$AH=e}}_$AC(e){let t=H.get(e.strings);return t===void 0&&H.set(e.strings,t=new G(e)),t}k(t){k(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,i=0;for(let a of t)i===n.length?n.push(r=new e(this.O(D()),this.O(D()),this,this.options)):r=n[i],r._$AI(a),i++;i<n.length&&(this._$AR(r&&r._$AB.nextSibling,i),n.length=i)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let t=ie(e).nextSibling;ie(e).remove(),e=t}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},J=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,r,i){this.type=1,this._$AH=V,this._$AN=void 0,this.element=e,this.name=t,this._$AM=r,this.options=i,n.length>2||n[0]!==``||n[1]!==``?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=V}_$AI(e,t=this,n,r){let i=this.strings,a=!1;if(i===void 0)e=K(this,e,t,0),(a=!O(e)||e!==this._$AH&&e!==B)&&(this._$AH=e);else{let r=e,o,s;for(e=i[0],o=0;o<i.length-1;o++)(s=K(this,r[n+o],t,o))===B&&(s=this._$AH[o]),a||=!O(s)||s!==this._$AH[o],s===V?e=V:e!==V&&(e+=(s??``)+i[o+1]),this._$AH[o]=s}a&&!r&&this.j(e)}j(e){e===V?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??``)}},ue=class extends J{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===V?void 0:e}},de=class extends J{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==V)}},et=class extends J{constructor(e,t,n,r,i){super(e,t,n,r,i),this.type=5}_$AI(e,t=this){if((e=K(this,e,t,0)??V)===B)return;let n=this._$AH,r=e===V&&n!==V||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,i=e!==V&&(n===V||r);r&&this.element.removeEventListener(this.name,this,n),i&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH==`function`?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},tt=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){K(this,e)}};(0,b.litHtmlPolyfillSupport)?.(G,q),(b.litHtmlVersions??=[]).push(`3.3.3`);var nt=(e,t,n)=>{let r=n?.renderBefore??t,i=r._$litPart$;if(i===void 0){let e=n?.renderBefore??null;r._$litPart$=i=new q(t.insertBefore(D(),e),e,void 0,n??{})}return i._$AI(e),i},Y=globalThis,X=class extends y{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=nt(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return B}};X._$litElement$=!0,X.finalized=!0,Y.litElementHydrateSupport?.({LitElement:X}),(0,Y.litElementPolyfillSupport)?.({LitElement:X}),(Y.litElementVersions??=[]).push(`4.2.2`);var Z={Linear:[0,0,1,1,1,1],"Ease in":[.42,0,1,1,1,1],"Ease out":[0,0,.58,1,1,1],"Ease in-out":[.42,0,.58,1,1,1]},Q=e=>`M0 0 `+e.map(e=>`C`+e.join(` `)).join(` `),rt=class extends X{constructor(...e){super(...e),this.segments=[]}static{this.properties={segments:{attribute:!1}}}change(e){this.dispatchEvent(new CustomEvent(`edit`,{detail:e}))}move(e,t,n,r){let i=structuredClone(this.segments),a=i[e],o=t===4?Math.max(a[0],a[2],(i[e-1]?.[4]??0)+.001):i[e-1]?.[4]??0,s=t===4?Math.min(i[e+1][0],i[e+1][2],i[e+1][4]-.001):a[4];a[t]=Math.min(s,Math.max(o,n)),a[t+1]=Math.min(1,Math.max(0,r)),this.change(i)}pointer(e){if(!this.drag)return;let t=e.currentTarget.getBoundingClientRect(),n=e=>Math.round(e*1e3)/1e3;this.move(...this.drag,n((e.clientX-t.left)/t.width),n(1-(e.clientY-t.top)/t.height))}split(e){let t=structuredClone(this.segments),n=t[e],r=t[e-1]?.slice(4)??[0,0],i=n.slice(0,2),a=n.slice(2,4),o=n.slice(4),s=(e,t)=>e.map((e,n)=>(e+t[n])/2),c=s(r,i),l=s(a,o),u=s(i,a),d=s(c,u),f=s(u,l),p=s(d,f);t.splice(e,1,[...c,...d,...p],[...f,...l,...o]),this.change(t)}join(e){let t=structuredClone(this.segments);t.splice(e,2,[...t[e].slice(0,2),...t[e+1].slice(2)]),this.change(t)}render(){let e=this.segments;return R`<div class="plot">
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
              d=${Q(e)+` L1 0 Z`}
              fill="currentColor"
              opacity=".09"
            />
            <path
              d=${Q(e)}
              stroke="currentColor"
              fill="none"
              stroke-width=".01"
            />
            ${e.map((t,n)=>z`<path d=${`M`+(e[n-1]?.slice(4)??[0,0]).join(` `)+`L`+t.slice(0,2).join(` `)+`M`+t.slice(2).join(` `)} stroke="currentColor" stroke-width=".005"/>
 ${(n===e.length-1?[0,2]:[0,2,4]).map(e=>z`<circle cx=${t[e]} cy=${t[e+1]} r=".021" stroke="currentColor" stroke-width=".009" fill=${e===4?`currentColor`:`var(--card-background-color)`} @pointerdown=${t=>{this.drag=[n,e],t.currentTarget.setPointerCapture(t.pointerId)}}/>`)}`)}
          </g>
        </svg>
      </div>
      ${e.map((t,n)=>R`<div class="row">
            ${t.slice(0,n===e.length-1?4:6).map((e,r)=>R`<label
                  >${[`X₁`,`Y₁`,`X₂`,`Y₂`,`End X`,`End Y`][r]}
                  <input
                    type="number"
                    min="0"
                    max="1"
                    step=".001"
                    .value=${String(+e.toFixed(5))}
                    @change=${i=>{let a=i.target,o=a.valueAsNumber;a.value=String(+e.toFixed(5)),Number.isFinite(o)&&this.move(n,r-r%2,r%2?t[r-1]:o,r%2?o:t[r+1])}}
                /></label>`)}
            <button
              ?disabled=${e.length>=16||t[4]-(e[n-1]?.[4]??0)<.01}
              @click=${()=>this.split(n)}
            >
              Split
            </button>
            ${n<e.length-1?R`<button @click=${()=>this.join(n)}>Join next</button>`:``}
          </div>`)} `}static{this.styles=o`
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
  `}};customElements.define(`lightflow-editor`,rt);var $={daylight_curve:`Daylight response`,dimming_curve:`Dimming warmth`},it=class extends X{constructor(...e){super(...e),this.draft={name:``,segments:[Z[`Ease in-out`]]},this.dirty=!1,this.busy=!1,this.message=``,this.usage=!1,this.refresh=()=>this.send(`refresh`)}static{this.properties={hass:{attribute:!1},narrow:{type:Boolean,reflect:!0}}}reactivateHub(e){this.usage&&(e instanceof KeyboardEvent&&![`Enter`,` `].includes(e.key)||this.refresh())}connectedCallback(){super.connectedCallback(),window.addEventListener(`focus`,this.refresh)}disconnectedCallback(){window.removeEventListener(`focus`,this.refresh),super.disconnectedCallback()}firstUpdated(){this.send()}select(e,t=!1){if(this.dirty&&!confirm(`Discard unsaved changes?`))return;let n=e?this.library.curves[e]:void 0;this.key=t?void 0:e,this.draft=n?{...n,name:t?n.name.slice(0,59).toWellFormed()+` copy`:n.name}:{name:``,segments:[Z[`Ease in-out`]]},this.dirty=t,this.message=``,this.requestUpdate()}edit(e){this.draft={...this.draft,...e},this.dirty=!0,this.message=``,this.requestUpdate()}async send(e){if(!(this.busy||e===`delete`&&!confirm(`Delete this curve?`))){this.busy=!0,this.requestUpdate();try{if(this.library=await this.hass.callWS({type:`lightflow/curves`,...e===`refresh`?{}:{key:this.key,revision:this.draft.revision},...e===`save`?this.draft:{},delete:e===`delete`}),e===`refresh`){!this.dirty&&this.key&&this.select(this.library.curves[this.key]?this.key:void 0);return}this.dirty=!1,this.select(e===`save`?this.library.key:Object.keys(this.library.curves)[0]),this.message=e===`save`?`Saved`:``}catch(e){this.message=e.message}finally{this.busy=!1,this.requestUpdate()}}}render(){let{curves:e={},bindings:t={}}=this.library??{},n=Object.keys($).filter(e=>this.key&&t[e]===this.key);return R`<header>
        <ha-menu-button .hass=${this.hass}></ha-menu-button>
        <ha-tab-group
          .active=${this.usage?`hub`:`curves`}
          @wa-tab-show=${e=>{this.usage=e.detail.name===`hub`,this.usage&&this.refresh(),this.requestUpdate()}}
        >
          <ha-tab-group-tab slot="nav" panel="curves">Curves</ha-tab-group-tab>
          <ha-tab-group-tab
            slot="nav"
            panel="hub"
            @click=${this.reactivateHub}
            @keydown=${this.reactivateHub}
            >Hub settings</ha-tab-group-tab
          >
        </ha-tab-group>
      </header>
      ${this.usage?R`<article>
              <h2>Hub settings</h2>
              ${Object.entries(t).map(([t,n])=>R`<p>${$[t]} · <strong>${e[n]?.name??`Linear`}</strong></p>`)}
              <p>Choose curves under Reconfigure on the Lightflow hub.</p>
              <a href="/config/integrations/integration/lightflow"
                >Open integration →</a
              >
            </article>`:R` <main ?inert=${this.busy}>
              <aside>
                <h2>My curves</h2>
                ${Object.entries(e).map(([e,t])=>R`<button
                      class=${e===this.key?`selected`:``}
                      @click=${()=>this.select(e)}
                    >
                      <svg viewBox="0 0 1 1">
                        <path
                          d=${Q(t.segments)}
                          transform="translate(0 1) scale(1 -1)"
                          fill="none"
                          stroke="currentColor"
                          stroke-width=".075"
                        /></svg
                      >${t.name}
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
                  ${n.length?`Used by `+n.map(e=>$[e]).join(` and `):`Drag the handles or enter coordinates below.`}
                </p>
                <div>
                  ${Object.entries(Z).map(([e,t])=>R`<button @click=${()=>this.edit({segments:[t]})}>${e}</button>`)}
                </div>
                <lightflow-editor
                  .segments=${this.draft.segments}
                  @edit=${e=>this.edit({segments:e.detail})}
                ></lightflow-editor>
                <div class="bottom">
                  <span role="status">${this.message}</span>
                  ${this.key?R`<button @click=${()=>this.select(this.key,!0)}>Duplicate</button><button ?disabled=${n.length>0} @click=${()=>this.send(`delete`)}>Delete</button>`:``}
                </div>
              </section>
            </main>`}`}static{this.styles=o`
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
  `}};customElements.define(`lightflow-panel`,it);