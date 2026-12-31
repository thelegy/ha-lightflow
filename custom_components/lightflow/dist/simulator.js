var e=globalThis,t=e.ShadowRoot&&(e.ShadyCSS===void 0||e.ShadyCSS.nativeShadow)&&`adoptedStyleSheets`in Document.prototype&&`replace`in CSSStyleSheet.prototype,n=Symbol(),r=new WeakMap,i=class{constructor(e,t,r){if(this._$cssResult$=!0,r!==n)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,n=this.t;if(t&&e===void 0){let t=n!==void 0&&n.length===1;t&&(e=r.get(n)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),t&&r.set(n,e))}return e}toString(){return this.cssText}},a=e=>new i(typeof e==`string`?e:e+``,void 0,n),o=(e,...t)=>new i(e.length===1?e[0]:t.reduce((t,n,r)=>t+(e=>{if(!0===e._$cssResult$)return e.cssText;if(typeof e==`number`)return e;throw Error(`Value passed to 'css' function must be a 'css' function result: `+e+`. Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.`)})(n)+e[r+1],e[0]),e,n),s=(n,r)=>{if(t)n.adoptedStyleSheets=r.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let t of r){let r=document.createElement(`style`),i=e.litNonce;i!==void 0&&r.setAttribute(`nonce`,i),r.textContent=t.cssText,n.appendChild(r)}},c=t?e=>e:e=>e instanceof CSSStyleSheet?(e=>{let t=``;for(let n of e.cssRules)t+=n.cssText;return a(t)})(e):e,{is:l,defineProperty:u,getOwnPropertyDescriptor:d,getOwnPropertyNames:ee,getOwnPropertySymbols:te,getPrototypeOf:ne}=Object,f=globalThis,re=f.trustedTypes,ie=re?re.emptyScript:``,ae=f.reactiveElementPolyfillSupport,p=(e,t)=>e,m={toAttribute(e,t){switch(t){case Boolean:e=e?ie:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,t){let n=e;switch(t){case Boolean:n=e!==null;break;case Number:n=e===null?null:Number(e);break;case Object:case Array:try{n=JSON.parse(e)}catch{n=null}}return n}},oe=(e,t)=>!l(e,t),se={attribute:!0,type:String,converter:m,reflect:!1,useDefault:!1,hasChanged:oe};Symbol.metadata??=Symbol(`metadata`),f.litPropertyMetadata??=new WeakMap;var h=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=se){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),r=this.getPropertyDescriptor(e,n,t);r!==void 0&&u(this.prototype,e,r)}}static getPropertyDescriptor(e,t,n){let{get:r,set:i}=d(this.prototype,e)??{get(){return this[t]},set(e){this[t]=e}};return{get:r,set(t){let a=r?.call(this);i?.call(this,t),this.requestUpdate(e,a,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??se}static _$Ei(){if(this.hasOwnProperty(p(`elementProperties`)))return;let e=ne(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(p(`finalized`)))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(p(`properties`))){let e=this.properties,t=[...ee(e),...te(e)];for(let n of t)this.createProperty(n,e[n])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[e,n]of t)this.elementProperties.set(e,n)}this._$Eh=new Map;for(let[e,t]of this.elementProperties){let n=this._$Eu(e,t);n!==void 0&&this._$Eh.set(n,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let e of n)t.unshift(c(e))}else e!==void 0&&t.push(c(e));return t}static _$Eu(e,t){let n=t.attribute;return!1===n?void 0:typeof n==`string`?n:typeof e==`string`?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return s(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),r=this.constructor._$Eu(e,n);if(r!==void 0&&!0===n.reflect){let i=(n.converter?.toAttribute===void 0?m:n.converter).toAttribute(t,n.type);this._$Em=e,i==null?this.removeAttribute(r):this.setAttribute(r,i),this._$Em=null}}_$AK(e,t){let n=this.constructor,r=n._$Eh.get(e);if(r!==void 0&&this._$Em!==r){let e=n.getPropertyOptions(r),i=typeof e.converter==`function`?{fromAttribute:e.converter}:e.converter?.fromAttribute===void 0?m:e.converter;this._$Em=r;let a=i.fromAttribute(t,e.type);this[r]=a??this._$Ej?.get(r)??a,this._$Em=null}}requestUpdate(e,t,n,r=!1,i){if(e!==void 0){let a=this.constructor;if(!1===r&&(i=this[e]),n??=a.getPropertyOptions(e),!((n.hasChanged??oe)(i,t)||n.useDefault&&n.reflect&&i===this._$Ej?.get(e)&&!this.hasAttribute(a._$Eu(e,n))))return;this.C(e,t,n)}!1===this.isUpdatePending&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:r,wrapped:i},a){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,a??t??this[e]),!0!==i||a!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),!0===r&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[e,t]of this._$Ep)this[e]=t;this._$Ep=void 0}let e=this.constructor.elementProperties;if(e.size>0)for(let[t,n]of e){let{wrapped:e}=n,r=this[t];!0!==e||this._$AL.has(t)||r===void 0||this.C(t,void 0,n,r)}}let e=!1,t=this._$AL;try{(e=this.shouldUpdate(t))?(this.willUpdate(t),this._$EO?.forEach(e=>e.hostUpdate?.()),this.update(t)):this._$EM()}catch(t){throw e=!1,this._$EM(),t}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(e){}firstUpdated(e){}};h.elementStyles=[],h.shadowRootOptions={mode:`open`},h[p(`elementProperties`)]=new Map,h[p(`finalized`)]=new Map,ae?.({ReactiveElement:h}),(f.reactiveElementVersions??=[]).push(`2.1.2`);var g=globalThis,ce=e=>e,_=g.trustedTypes,v=_?_.createPolicy(`lit-html`,{createHTML:e=>e}):void 0,y=`$lit$`,b=`lit$${Math.random().toFixed(9).slice(2)}$`,x=`?`+b,le=`<${x}>`,S=document,C=()=>S.createComment(``),w=e=>e===null||typeof e!=`object`&&typeof e!=`function`,T=Array.isArray,ue=e=>T(e)||typeof e?.[Symbol.iterator]==`function`,E=`[ 	
\f\r]`,D=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,de=/-->/g,et=/>/g,O=RegExp(`>|${E}(?:([^\\s"'>=/]+)(${E}*=${E}*(?:[^ 	
\r"'\`<>=]|("|')|))|$)`,`g`),tt=/'/g,nt=/"/g,rt=/^(?:script|style|textarea|title)$/i,it=e=>(t,...n)=>({_$litType$:e,strings:t,values:n}),k=it(1),at=it(2),A=Symbol.for(`lit-noChange`),j=Symbol.for(`lit-nothing`),M=new WeakMap,N=S.createTreeWalker(S,129);function ot(e,t){if(!T(e)||!e.hasOwnProperty(`raw`))throw Error(`invalid template strings array`);return v===void 0?t:v.createHTML(t)}var st=(e,t)=>{let n=e.length-1,r=[],i,a=t===2?`<svg>`:t===3?`<math>`:``,o=D;for(let t=0;t<n;t++){let n=e[t],s,c,l=-1,u=0;for(;u<n.length&&(o.lastIndex=u,(c=o.exec(n))!==null);)u=o.lastIndex,o===D?c[1]===`!--`?o=de:c[1]===void 0?c[2]===void 0?c[3]!==void 0&&(o=O):(rt.test(c[2])&&(i=RegExp(`</`+c[2],`g`)),o=O):o=et:o===O?c[0]===`>`?(o=i??D,l=-1):c[1]===void 0?l=-2:(l=o.lastIndex-c[2].length,s=c[1],o=c[3]===void 0?O:c[3]===`"`?nt:tt):o===nt||o===tt?o=O:o===de||o===et?o=D:(o=O,i=void 0);let d=o===O&&e[t+1].startsWith(`/>`)?` `:``;a+=o===D?n+le:l>=0?(r.push(s),n.slice(0,l)+y+n.slice(l)+b+d):n+b+(l===-2?t:d)}return[ot(e,a+(e[n]||`<?>`)+(t===2?`</svg>`:t===3?`</math>`:``)),r]},P=class e{constructor({strings:t,_$litType$:n},r){let i;this.parts=[];let a=0,o=0,s=t.length-1,c=this.parts,[l,u]=st(t,n);if(this.el=e.createElement(l,r),N.currentNode=this.el.content,n===2||n===3){let e=this.el.content.firstChild;e.replaceWith(...e.childNodes)}for(;(i=N.nextNode())!==null&&c.length<s;){if(i.nodeType===1){if(i.hasAttributes())for(let e of i.getAttributeNames())if(e.endsWith(y)){let t=u[o++],n=i.getAttribute(e).split(b),r=/([.?@])?(.*)/.exec(t);c.push({type:1,index:a,name:r[2],strings:n,ctor:r[1]===`.`?lt:r[1]===`?`?ut:r[1]===`@`?dt:L}),i.removeAttribute(e)}else e.startsWith(b)&&(c.push({type:6,index:a}),i.removeAttribute(e));if(rt.test(i.tagName)){let e=i.textContent.split(b),t=e.length-1;if(t>0){i.textContent=_?_.emptyScript:``;for(let n=0;n<t;n++)i.append(e[n],C()),N.nextNode(),c.push({type:2,index:++a});i.append(e[t],C())}}}else if(i.nodeType===8){if(i.data===x)c.push({type:2,index:a});else{let e=-1;for(;(e=i.data.indexOf(b,e+1))!==-1;)c.push({type:7,index:a}),e+=b.length-1}}a++}}static createElement(e,t){let n=S.createElement(`template`);return n.innerHTML=e,n}};function F(e,t,n=e,r){if(t===A)return t;let i=r===void 0?n._$Cl:n._$Co?.[r],a=w(t)?void 0:t._$litDirective$;return i?.constructor!==a&&(i?._$AO?.(!1),a===void 0?i=void 0:(i=new a(e))._$AT(e,n,r),r===void 0?n._$Cl=i:(n._$Co??=[])[r]=i),i!==void 0&&(t=F(e,i._$AS(e,t.values),i,r)),t}var ct=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,r=(e?.creationScope??S).importNode(t,!0);N.currentNode=r;let i=N.nextNode(),a=0,o=0,s=n[0];for(;s!==void 0;){if(a===s.index){let t;s.type===2?t=new I(i,i.nextSibling,this,e):s.type===1?t=new s.ctor(i,s.name,s.strings,this,e):s.type===6&&(t=new en(i,this,e)),this._$AV.push(t),s=n[++o]}a!==s?.index&&(i=N.nextNode(),a++)}return N.currentNode=S,r}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings===void 0?n._$AI(e[t]):(n._$AI(e,n,t),t+=n.strings.length-2)),t++}},I=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,r){this.type=2,this._$AH=j,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=r,this._$Cv=r?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=F(this,e,t),w(e)?e===j||e==null||e===``?(this._$AH!==j&&this._$AR(),this._$AH=j):e!==this._$AH&&e!==A&&this._(e):e._$litType$===void 0?e.nodeType===void 0?ue(e)?this.k(e):this._(e):this.T(e):this.$(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==j&&w(this._$AH)?this._$AA.nextSibling.data=e:this.T(S.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,r=typeof n==`number`?this._$AC(e):(n.el===void 0&&(n.el=P.createElement(ot(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===r)this._$AH.p(t);else{let e=new ct(r,this),n=e.u(this.options);e.p(t),this.T(n),this._$AH=e}}_$AC(e){let t=M.get(e.strings);return t===void 0&&M.set(e.strings,t=new P(e)),t}k(t){T(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,i=0;for(let a of t)i===n.length?n.push(r=new e(this.O(C()),this.O(C()),this,this.options)):r=n[i],r._$AI(a),i++;i<n.length&&(this._$AR(r&&r._$AB.nextSibling,i),n.length=i)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let t=ce(e).nextSibling;ce(e).remove(),e=t}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},L=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,r,i){this.type=1,this._$AH=j,this._$AN=void 0,this.element=e,this.name=t,this._$AM=r,this.options=i,n.length>2||n[0]!==``||n[1]!==``?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=j}_$AI(e,t=this,n,r){let i=this.strings,a=!1;if(i===void 0)e=F(this,e,t,0),(a=!w(e)||e!==this._$AH&&e!==A)&&(this._$AH=e);else{let r=e,o,s;for(e=i[0],o=0;o<i.length-1;o++)(s=F(this,r[n+o],t,o))===A&&(s=this._$AH[o]),a||=!w(s)||s!==this._$AH[o],s===j?e=j:e!==j&&(e+=(s??``)+i[o+1]),this._$AH[o]=s}a&&!r&&this.j(e)}j(e){e===j?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??``)}},lt=class extends L{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===j?void 0:e}},ut=class extends L{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==j)}},dt=class extends L{constructor(e,t,n,r,i){super(e,t,n,r,i),this.type=5}_$AI(e,t=this){if((e=F(this,e,t,0)??j)===A)return;let n=this._$AH,r=e===j&&n!==j||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,i=e!==j&&(n===j||r);r&&this.element.removeEventListener(this.name,this,n),i&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH==`function`?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},en=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){F(this,e)}};(0,g.litHtmlPolyfillSupport)?.(P,I),(g.litHtmlVersions??=[]).push(`3.3.3`);var tn=(e,t,n)=>{let r=n?.renderBefore??t,i=r._$litPart$;if(i===void 0){let e=n?.renderBefore??null;r._$litPart$=i=new I(t.insertBefore(C(),e),e,void 0,n??{})}return i._$AI(e),i},R=globalThis,z=class extends h{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=tn(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return A}};z._$litElement$=!0,z.finalized=!0,R.litElementHydrateSupport?.({LitElement:z}),(0,R.litElementPolyfillSupport)?.({LitElement:z}),(R.litElementVersions??=[]).push(`4.2.2`);var B=(e,t=0,n=1)=>Math.max(t,Math.min(n,e));function V(e,t=0){if(t){if(Number.isInteger(e*2**(t+1))){let n=10**t;return V(e*n)/n}return Number(e.toFixed(t))}let n=Math.floor(e);return e-n===.5&&n%2==0?n:Math.round(e)}function H(e,t){let n=e%t;return n<0?n+t:n}function U(e){let t=B(e,1e3,4e4)/100;return[t<=66?255:B(329.698727446*(t-60)**-.1332047592,0,255),B(t<=66?99.4708025861*Math.log(t)-161.1195681661:288.1221695283*(t-60)**-.0755148492,0,255),t<=19?0:t>=66?255:B(138.5177312231*Math.log(t-10)-305.0447927307,0,255)]}U(5e3);function nn([e,t]){let n=e/360*6,r=t/100,i=Math.floor(n),a=n-i,o=1-r,s=1-r*a,c=1-r*(1-a);switch(i%6){case 0:return[1,c,o];case 1:return[s,1,o];case 2:return[o,1,c];case 3:return[o,s,1];case 4:return[c,o,1];default:return[1,o,s]}}function rn(e,t,n){let r=Math.max(e,t,n),i=r-Math.min(e,t,n);if(!i)return[0,0];let a=(r-e)/i,o=(r-t)/i,s=(r-n)/i;return[V(H((e===r?s-o:t===r?2+a-s:4+o-a)/6,1)*360,3),V(i/r*100,3)]}function W(e){return e>.04045?((e+.055)/1.055)**2.4:e/12.92}function an(e){if(typeof e!=`number`&&`x`in e)return e;let[t,n,r]=typeof e==`number`?U(e):nn(e).map(e=>V(e*255)),i=W(t/255),a=W(n/255),o=W(r/255),s=i*.664511+a*.154324+o*.162028,c=i*.283881+a*.668433+o*.047685,l=i*88e-6+a*.07231+o*.986039,u=s+c+l;return{x:V(s/u,3),y:V(c/u,3)}}function on(e){return e<=.0031308?Math.max(0,12.92*e):1.055*e**(1/2.4)-.055}function G(e,t,n){let r=t-e;return Number.isFinite(r)?e+r*n:(1-n)*e+n*t}function K(e,t,n){if(n===0)return e;if(n===1)return t;if(typeof e==`number`&&typeof t==`number`)return G(e,t,n);if(Array.isArray(e)&&Array.isArray(t)&&e.length===t.length)return e.map((e,r)=>K(e,t[r],n));if(typeof e==`object`&&`L`in e&&typeof t==`object`&&`L`in t)return{L:G(e.L,t.L,n),a:G(e.a,t.a,n),b:G(e.b,t.b,n)};throw TypeError(`Curve values must have the same shape`)}var sn=Object.freeze({L:0,a:0,b:0});function q(e,t){if(!Number.isFinite(e))throw RangeError(`Expected finite ${t}`);return B(e)}function cn(e,t,n){let r=Math.cbrt(.819022438*e+.36190626*t-.128873782*n),i=Math.cbrt(.032983654*e+.929286862*t+.036144666*n),a=Math.cbrt(.048177189*e+.264239532*t+.633547828*n);return function(e,t,n){if(![e,t,n].every(Number.isFinite))throw RangeError(`Invalid Oklab color`);return{L:e,a:t,b:n}}(.210454268*r+.793617775*i-.004072043*a,1.977998532*r-2.428592242*i+.45059371*a,.025904042*r+.782771712*i-.808675755*a)}function J({L:e,a:t,b:n}){let r=(e+.396337777*t+.215803757*n)**3,i=(e-.105561346*t-.063854173*n)**3,a=(e-.089484178*t-1.291485548*n)**3;return[1.226879876*r-.557814994*i+.281391046*a,-.040575745*r+1.112286803*i-.071711058*a,-.076372937*r-.421493332*i+1.58692402*a]}function Y(e,t,n){return[3.240969942*e-1.537383178*t-.49861076*n,-.969243636*e+1.875967502*t+.041555057*n,.05563008*e-.203976959*t+1.056971514*n]}function ln(e,t,n){let r=W(q(e,`sRGB red`)),i=W(q(t,`sRGB green`)),a=W(q(n,`sRGB blue`));return cn(.412390799*r+.357584339*i+.180480788*a,.212639006*r+.715168679*i+.072192315*a,.019330819*r+.11919478*i+.950532152*a)}function X(e,t){let n=q(t,`brightness`);return n===1?e:K(sn,e,Math.cbrt(n/function(e){return Math.max(...Y(...J(e)))}(e)))}function un(e,t,n){if(!Number.isFinite(e))throw RangeError(`Expected finite hue`);let r=H(e,360)/60,i=e=>t-n*B(2-Math.abs(H(r+e,6)-3));return ln(i(0),i(4),i(2))}function dn(e,t=1,n=1){return X(un(e,1,q(t,`saturation`)),n)}function er(e,t=1){if(!(e>=1e3&&e<=1e4))throw RangeError(`Expected 1000–10000 K`);let[n,r,i]=U(e);return X(ln(n/255,r/255,i/255),t)}function tr(e,t,n=1){if(e=q(e,`x`),(t=q(t,`y`))===0||e+t>1)throw RangeError(`Invalid xy chromaticity`);let r=1-e-t,i=Math.max(...Y(e,t,r));return X(cn(e/i,t/i,r/i),n)}function nr(e){return function(e){let{L:t,a:n,b:r}=e,i=Math.max(1,Math.abs(t),Math.abs(n),Math.abs(r));return{color:i===1?e:{L:t/i,a:n/i,b:r/i},scale:i}}(e.L>=0&&e.L<=1?e:{...e,L:B(e.L)})}function rr(e){let[t,n,r]=J(nr(e).color).map(e=>Math.max(0,e)),i=t+n+r;if(!i||!n)return{x:.3127,y:.329};let a=V(t/i,6);return{x:a,y:V(Math.min(1-a,n/i),6)}}function ir(e){let t=Y(...J(nr(e).color)),n=Math.max(...t,1e-10),[r,i]=rn(...t.map(e=>on(B(e/n))));return i<.001?[0,0]:[V(r,4),V(i,4)]}er(2700);function ar(e,t=1){return typeof e==`number`?er(B(e,1e3,1e4),t):`x`in e?tr(e.x,e.y,t):dn(e[0],e[1]/100,t)}function or(e,t){return e.kind===`binary`||t===null?null:typeof t==`number`&&e.kelvin?B(t,...e.kelvin):e.xy?an(t):e.chromatic?t:null}var sr=(e,t)=>H(t-e+180,360)-180;function cr(e,t,n){if(typeof t==`number`&&typeof n==`number`)return[`white`,t,n];if(e.xy){let e=e=>typeof e==`object`&&`x`in e?e:rr(ar(e));return[`xy`,e(t),e(n)]}let r=e=>typeof e==`object`&&!(`x`in e)?e:ir(ar(e));return[`hs`,r(t),r(n)]}function lr(e,t,n,r){if(!t||r>=1)return n;if(!n||r<=0)return t;let[i,a,o]=cr(e,t,n);return i===`white`?1/K(1/a,1/o,r):i===`xy`?{x:K(a.x,o.x,r),y:K(a.y,o.y,r)}:[H(a[0]+r*sr(a[0],o[0]),360),K(a[1],o[1],r)]}function ur(e,t,n){if(!t)return{brightness:e.on?e.brightness??255:0,color:e.on?or(e,e.color??null):null};let{from:r,at:i,end:a,brightness:o,color:s}=t,c={brightness:o,color:s??(o?r.color:null)};return n>=a?c:function(e,t,n,r){return{brightness:K(t.brightness,n.brightness,r),color:lr(e,t.color,n.color,r)}}(e,r,c,Math.max(0,(n-i)/(a-i)))}var Z=Array.from({length:6},(e,t)=>({circadian:!1,members:[{id:String(t),kind:`fade`,on:!1,xy:!0,chromatic:!0}]}));function dr(e,t,n){let{brightness:r,color:i}=ur(Z[e].members[0],t,n);if(!i||typeof i==`number`||!(`x`in i))return[0,0,0];let{x:a,y:o}=i,s=Y(a,o,1-a-o),c=r/255/Math.max(...s);return s.map(e=>Math.round(255*on(e*c)))}var Q=`import {
  animation,
  curve,
  from,
  fade,
  hold,
  kelvin,
  mix,
  loop,
  rgb,
  type GroupSequence,
} from "lightflow/v1"

const blue = rgb(16 / 255, 52 / 255, 97 / 255)
const green = rgb(16 / 255, 93 / 255, 82 / 255)
const sky = from(blue, loop(curve([blue, green, green], 15), fade(blue, 15)))

animation({ id: "sky", name: "Northern sky", run: sky })

const sparks: GroupSequence<number> = function* () {
  const { lamps } = yield
  while (true) {
    yield hold(1 + Math.random() * 3)
    const chosen = Math.floor(Math.random() * lamps.length)
    yield fade(
      lamps.map((lamp) => Number(lamp.index === chosen)),
      0.3,
    )
    yield fade(0, 0.9)
  }
}

animation({
  id: "sparkle",
  name: "Sparkle",
  run: mix(sky, kelvin(3600), from(0, sparks)),
})

animation({
  id: "pairs",
  name: "Alternating pairs",
  run: from([blue, green], loop(fade([green, blue], 4), fade([blue, green], 4))),
})
`,ei=`import { animation, from, fade, hold, hsb, kelvin, loop } from "lightflow/v1"

const low = hsb(210, 0.8, 0.2)
const high = hsb(210, 0.8, 0.8)
animation({
  id: "tide",
  name: "Rising tide",
  run: from(low, loop(fade(high, 3), fade(low, 5), hold(2))),
})

animation({
  id: "wave",
  name: "Wave",
  *run() {
    yield fade(kelvin(2700, 0.2), 2)
    while (true) {
      const { lamps, time } = yield
      // Each lamp gets its own deadlines. The next wave starts once all finish.
      yield lamps.map(
        ({ index }) =>
          function* () {
            const offset = index * 0.5
            yield hold(offset)
            const hue = 180 + time + offset
            yield fade(hsb(hue, 0.9, 0.8), 3)
            yield fade(hsb(hue, 0.9, 0.2), 5)
          },
      )
    }
  },
})
`,ti=`import {
  animation,
  black,
  fade,
  hsb,
  kelvin,
  lerp,
  mix,
  type Animation,
  type Color,
  type Value,
} from "lightflow/v1"

function cycle<A extends Value>(
  points: readonly A[],
  secondsPerFade: number,
  elapsed: number,
  interpolate: (from: A, to: A, t: number) => A,
): Animation<A> {
  // On restore only the first fade can be partial. Keep its original deadline.
  const us = Math.round(elapsed * 1e6)
  const step = secondsPerFade * 1e6
  const index = Math.floor(us / step)
  const point = (i: number) => points[i % points.length]
  const offset = us % step
  const start = interpolate(point(index), point(index + 1), offset / step)
  return {
    start,
    *run() {
      yield fade(point(index + 1), (step - offset) / 1e6)
      for (let i = index + 2; ; i++) yield fade(point(i), secondsPerFade)
    },
  }
}

// Oklab gain cubes into linear light.
const levels = [Math.cbrt(0.2), Math.cbrt(0.8)]
const hues = [0, 60, 120, 180, 240, 300].map((hue) => hsb(hue, 0.9))
const breathe = (time: number) => mix(black, kelvin(5000), cycle<number>(levels, 30, time, lerp))
const spectrum = (time: number) =>
  mix(black, cycle<Color>(hues, 10, time, lerp), cycle<number>(levels, 30, time, lerp))

animation({ id: "breathe", name: "Breathe", run: breathe(0), resume: breathe })
animation({ id: "spectrum", name: "Spectrum", run: spectrum(0), resume: spectrum })
`,ni=new URL(`assets/logo-Ctf8hAsD.svg`,import.meta.url).href,ri=o`
  .stage {
    display: flex;
    position: relative;
    isolation: isolate;
    overflow: hidden;
    height: clamp(330px, 45cqw, 550px);
    padding: 0 4%;
    background:
      linear-gradient(transparent 77%, #ffffff05 77.3%, transparent 98%),
      radial-gradient(ellipse at 50% 70%, #1a1b26, #0b0c13 72%, #090a10);
  }
  .pendant {
    --light: 0 0 0;
    --level: 0;
    --size: 9.5cqw;
    --height: 45%;
    flex: 1;
    position: relative;
    display: flex;
    justify-content: center;
  }
  .pendant:nth-child(2) {
    --height: 60%;
  }
  .pendant:nth-child(3) {
    --height: 36%;
  }
  .pendant:nth-child(4) {
    --height: 54%;
  }
  .pendant:nth-child(5) {
    --height: 40%;
  }
  .pendant:nth-child(6) {
    --height: 57%;
  }
  .cord,
  .socket,
  .globe,
  .pool,
  .pendant::before,
  .globe::before,
  .socket::before {
    position: absolute;
    content: "";
  }
  .pendant::before,
  .pool {
    z-index: -1;
    top: var(--height);
    transform: translateY(-50%);
    width: calc(5.5 * var(--size));
    aspect-ratio: 1;
    background: radial-gradient(
      closest-side,
      rgb(var(--light) / 0.48),
      rgb(var(--light) / 0.15) 40%,
      rgb(var(--light) / 0.05) 65%,
      transparent
    );
    mix-blend-mode: screen;
  }
  .pool {
    top: 85%;
    width: calc(3.5 * var(--size));
    aspect-ratio: 4;
    opacity: 0.58;
  }
  .cord {
    top: 0;
    width: max(2px, calc(0.034 * var(--size)));
    height: var(--height);
    background: linear-gradient(
      90deg,
      #020307,
      #3c3b42 38%,
      #101117 70%,
      #030307
    );
    box-shadow: 1px 0 1px #0005;
  }
  .socket {
    top: calc(var(--height) - 0.82 * var(--size));
    width: calc(0.29 * var(--size));
    height: calc(0.4 * var(--size));
    background:
      linear-gradient(
        transparent 65%,
        #0007 70%,
        #fff2 73%,
        transparent 76%,
        rgb(var(--light) / 0.5)
      ),
      linear-gradient(
        90deg,
        #121216,
        #535058 17%,
        #28272e 40%,
        #101015 76%,
        #38363c
      );
    border-radius: 22% 22% 8% 8% / 10% 10% 4% 4%;
    box-shadow: inset 0 1px 1px #ffffff38;
  }
  .socket::before {
    bottom: 100%;
    left: 31%;
    width: 38%;
    height: 22%;
    border-radius: 24% 24% 0 0;
    background: linear-gradient(
      90deg,
      #121216,
      #48454b 20%,
      #111116 65%,
      #25242a
    );
  }
  .globe {
    top: var(--height);
    transform: translateY(-50%);
    width: var(--size);
    aspect-ratio: 1;
    border-radius: 50%;
    background:
      radial-gradient(circle at 42% 35%, #ffffff15, transparent 78%),
      rgb(var(--light));
    border: 1px solid #ffffff0f;
    box-sizing: border-box;
    box-shadow:
      0 0 calc(0.28 * var(--size)) rgb(var(--light) / 0.48),
      0 0 var(--size) rgb(var(--light) / 0.42);
  }
  .globe::before {
    inset: 0;
    border-radius: inherit;
    opacity: var(--level);
    background:
      radial-gradient(ellipse at 34% 22%, #ffffff78, transparent 18%),
      radial-gradient(
        circle at 48% 54%,
        #fffffff0,
        #ffffff96 40%,
        #ffffff24 62%,
        #0002 74%
      );
    box-shadow: inset 0 0 calc(0.07 * var(--size)) #ffffff8a;
  }
  @container (max-width: 600px) {
    .stage {
      height: clamp(300px, 90cqw, 400px);
    }
    .pendant {
      --size: 14cqw;
    }
    .pendant:nth-child(odd) {
      --height: 34%;
    }
    .pendant:nth-child(even) {
      --height: 61%;
    }
  }
`,$=[{id:`dusk`,name:`Dusk`,source:`import { animation, fade, from, hsb, loop } from "lightflow/v1"

const evening = [36, 12, 340, 288, 238, 195].map((hue) => hsb(hue, 0.8, 0.85))
const night = [335, 295, 251, 219, 187, 162].map((hue) => hsb(hue, 0.9, 0.55))

animation({
  id: "dusk",
  name: "Dusk",
  run: from(evening, loop(fade(night, 8), fade(evening, 8))),
})
`},{id:`wave`,name:`Wave`,source:ei},{id:`tide`,name:`Rising tide`,source:ei},{id:`sky`,name:`Northern sky`,source:Q},{id:`pairs`,name:`Alternating pairs`,source:Q},{id:`sparkle`,name:`Sparkle`,source:Q},{id:`spectrum`,name:`Spectrum`,source:ti},{id:`breathe`,name:`Breathe`,source:ti}];function ii(){return new Worker(new URL(new URL(`worker.js`,import.meta.url).href,``+import.meta.url),{type:`module`})}var ai=class extends z{constructor(...e){super(...e),this.installed=[],this.local=new Map,this.selection=$[0].id,this.frame=0,this.paused=!1,this.elapsed=0,this.last=0,this.until=0,this.error=``,this.libraryError=``,this.fades=[],this.bulbs=[],this.draw=e=>{let t=Math.min(this.until,this.elapsed+Math.max(0,e-this.last)/1e3);Math.floor(t)!==Math.floor(this.elapsed)&&this.requestUpdate(),this.elapsed=t,this.last=e,t>=this.until-5&&this.timeout===void 0&&this.requestWindow(),this.bulbs.forEach((e,n)=>{let r=this.fades[n];for(;r.length>1&&r[1].at<=t;)r.shift();let i=dr(n,r[0]?.at<=t?r[0]:void 0,t);e.style.setProperty(`--light`,i.join(` `)),e.style.setProperty(`--level`,String(Math.max(...i)/255))}),this.frame=requestAnimationFrame(this.draw)}}connectedCallback(){super.connectedCallback(),this.updateComplete.then(()=>{this.isConnected&&(this.bulbs=Array.from(this.renderRoot.querySelectorAll(`.pendant`)),this.start(),this.hass?.callWS({type:`lightflow/animations`}).then(e=>{this.installed=e,this.requestUpdate()}).catch(()=>{this.libraryError=`Could not load installed animations.`,this.requestUpdate()}))})}disconnectedCallback(){this.cancelImport?.(),this.stop(),super.disconnectedCallback()}openFiles(e){let t=e.target,n=new Map(Array.from(t.files??[],e=>[e.name,e]));if(t.value=``,!n.size)return;let r=ii(),i=(e=``)=>{clearTimeout(a),r.terminate(),this.cancelImport=void 0,this.libraryError=e,this.requestUpdate()},a=window.setTimeout(()=>i(`Opening files timed out.`),1e4);this.cancelImport=i,this.libraryError=``,this.requestUpdate(),r.onerror=()=>i(`Could not read the animation files.`),r.onmessage=({data:e})=>{if(e.error)return i(e.error);let t=e.collections;for(let{name:e,source:n,ids:r}of t){for(let t of this.local.keys())t.startsWith(e+`/`)&&this.local.delete(t);for(let t of r)this.local.set(e+`/`+t,{source:n,id:t})}if(i(e.errors.join(` `)),t.length){let{name:e,ids:n}=t[0];this.selection=e+`/`+n[0],this.start()}},r.postMessage({files:[...n.values()]})}stop(){cancelAnimationFrame(this.frame),clearTimeout(this.timeout),this.timeout=void 0,this.worker?.terminate(),this.worker=void 0}fail(e){this.stop(),this.error=e,this.requestUpdate()}requestWindow(e){this.timeout=window.setTimeout(()=>this.fail(`Animation timed out`),1e4),this.worker.postMessage(e)}async start(){this.stop(),this.error=``,this.paused=!1,this.elapsed=this.until=0,this.fades=Z.map(()=>[]),this.requestUpdate(),this.bulbs.forEach(e=>e.removeAttribute(`style`));let e;try{e=this.worker=ii(),e.onerror=()=>{e===this.worker&&this.fail(`Could not run the simulator`)},e.onmessage=({data:t})=>{if(e!==this.worker)return;if(clearTimeout(this.timeout),this.timeout=void 0,t.error)return this.fail(t.error);this.fades.forEach((e,n)=>e.push(...t.fades[n]));let n=!this.until;this.until=t.until,n&&(this.last=performance.now(),this.frame=requestAnimationFrame(this.draw),this.requestUpdate())};let t=this.local.get(this.selection)??$.find(e=>e.id===this.selection)??await this.hass.callWS({type:`lightflow/animations`,effect:this.selection});e===this.worker&&this.requestWindow(t)}catch(t){e===this.worker&&this.fail(t.message)}}toggle(){this.paused=!this.paused,this.paused?cancelAnimationFrame(this.frame):(this.last=performance.now(),this.frame=requestAnimationFrame(this.draw)),this.requestUpdate()}render(){let e=e=>String(Math.floor(e)).padStart(2,`0`),t=this.paused?`Play`:`Pause`;return k`
      <header>
        <h1>
          ${this.hass?`Animation simulator`:k`<img src=${ni} alt="" />Lightflow <span>Simulator</span>`}
        </h1>
        <span>
          <svg viewBox="0 0 24 24">
            <path
              d="M10 21h4m-5-4h6c0-3 3.5-4 3.5-8a6.5 6.5 0 0 0-13 0c0 4 3.5 5 3.5 8Z"
            />
          </svg>
          ${Z.length} virtual lamps
        </span>
      </header>
      <section>
        <div class="stage" role="img" aria-label="Six simulated pendant lights">
          ${Z.map(()=>k` <div class="pendant">
                <div class="cord"></div>
                <div class="socket"></div>
                <div class="globe"></div>
                <div class="pool"></div>
              </div>`)}
        </div>
        <footer>
          <label>
            <svg viewBox="0 0 24 24">
              <path d="M2 12h3l3-8 5 16 3-10 2 4h4" />
            </svg>
            <select
              aria-label="Animation"
              @change=${e=>{this.selection=e.target.value,this.start()}}
            >
              <optgroup label="Examples">
                ${$.map(e=>k`<option value=${e.id}>${e.name}</option>`)}
              </optgroup>
              ${this.local.size?k` <optgroup label="Local files">
                      ${Array.from(this.local.keys(),e=>k`<option value=${e} .selected=${e===this.selection}>${e}</option>`)}
                    </optgroup>`:``}
              ${this.installed.length?k` <optgroup label="Home Assistant">
                      ${this.installed.map(e=>k`<option value=${e}>${e}</option>`)}
                    </optgroup>`:``}
            </select>
            <svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6" /></svg>
          </label>
          ${this.hass?``:k` <input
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
                    @click=${()=>this.renderRoot.querySelector(`input`).click()}
                  >
                    <svg viewBox="0 0 24 24">
                      <path
                        d="M3 19V5a1 1 0 0 1 1-1h5l2 3h8a1 1 0 0 1 1 1v2M3 19l3-9h16l-3 9Z"
                      />
                    </svg>
                    <span
                      >${this.cancelImport?`Opening…`:`Open files`}</span
                    >
                  </button>`}
          <time
            >${this.until||this.error?e(this.elapsed/60)+`:`+e(this.elapsed%60):`Loading…`}</time
          >
          <button title="Restart" aria-label="Restart" @click=${this.start}>
            <svg viewBox="0 0 24 24">
              <path d="M3 4v6h6M3.3 10a9 9 0 1 1 .8 6" />
            </svg>
          </button>
          <button
            class="play"
            title=${t}
            aria-label=${t}
            ?disabled=${!this.until||!!this.error}
            @click=${this.toggle}
          >
            <svg viewBox="0 0 24 24">
              <path
                fill="currentColor"
                stroke="none"
                d=${this.paused?`M6 3v18l15-9Z`:`M5 4h5v16H5zm9 0h5v16h-5z`}
              />
            </svg>
          </button>
        </footer>
        ${this.error?k`<p role="alert">${this.error}</p>`:``}
        ${this.libraryError?k`<p role="alert">${this.libraryError}</p>`:``}
      </section>
    `}static{this.styles=[ri,o`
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
    `]}};customElements.define(`lightflow-simulator`,ai);export{o as i,k as n,at as r,z as t};