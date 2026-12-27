const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/js/results_celebration.js','utf8');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function setup({webm=false,unsupported=false,reduced=false,locked=false}={}){
 const events=()=>({handlers:{},addEventListener(name,fn){this.handlers[name]=fn;},setAttribute(){}});
 const gradient={addColorStop(){}},texts=[];
 const ctx=new Proxy({measureText:text=>({width:text.length*16}),createLinearGradient:()=>gradient,createRadialGradient:()=>gradient,fillText:text=>texts.push(text)}, {get:(target,key)=>key in target?target[key]:()=>{}});
 const track={stopped:false,stop(){this.stopped=true;}},stream={getTracks:()=>[track]};
 const canvas={...events(),getContext:()=>ctx,captureStream:fps=>{assert.equal(fps,30);return stream;}};
 const nodes={};for(const name of ['download','share','motion','status','progress','cancel','poster','copy'])nodes[name]={...events(),hidden:true};
 const controls={'[data-celebration-canvas]':canvas};for(const [name,node]of Object.entries(nodes))controls[`[data-celebration-${name}]`]=node;
 const timers=[],records=[],saved=[],requests=[],revoke=[];
 const copy={heading:['Your effort','deserves','a celebration.'],title:'Congratulations!',eyebrow:'YOUR NEXT CHAPTER',available:'RESULTS ARE HERE',sinapsis:'View results in Sinapsis.',footer:'Keep growing.',play:'Play',pause:'Pause',download:'Download',saving:'Saving',saved:'Saved',failed:'Try again',unsupported:'Unsupported',locked:'Locked',checking:'Checking',progress:'Recording',cancelled:'Cancelled',copied:'Copied',share_text:'Congratulations'};
 const data={copy,session_name:'School <script>',institution_name:'Institute',date:'17/11/2026',language:'en',logo_url:'/logo.png',share_url:'/exam-results/public?lang=en',status_url:'/exam-results/public/status?lang=en'};
 class Recorder{
  static isTypeSupported(type){return !unsupported&&(webm?type==='video/webm':type==='video/mp4');}
  constructor(stream,options){this.handlers={};this.mimeType=options.mimeType;this.state='inactive';records.push(this);}
  addEventListener(name,fn){this.handlers[name]=fn;}
  start(){this.state='recording';}
  stop(){this.state='inactive';this.handlers.dataavailable({data:new Blob(['video'])});this.handlers.stop();}
 }
 class Image{constructor(){this.complete=true;this.naturalWidth=200;this.naturalHeight=100;}decode(){return Promise.resolve();}}
 const document={hidden:false,handlers:{},querySelector:()=>({querySelector:selector=>controls[selector]}),getElementById:()=>({textContent:JSON.stringify(data)}),addEventListener(name,fn){this.handlers[name]=fn;},createElement(){return {click(){saved.push({name:this.download,href:this.href});},remove(){}};},body:{append(){}}};
 const window={handlers:{},matchMedia:()=>({matches:reduced}),requestAnimationFrame:()=>1,cancelAnimationFrame(){},setTimeout(fn,ms){timers.push({fn,ms});return timers.length;},clearTimeout(){},addEventListener(name,fn){this.handlers[name]=fn;}};
 vm.runInNewContext(source,{document,window,performance:{now:()=>1000},MediaRecorder:Recorder,Image,Blob,URL:{createObjectURL:blob=>{assert(blob.size>0);return 'blob:video';},revokeObjectURL:value=>revoke.push(value)},navigator:{clipboard:{writeText:async text=>requests.push({copied:text})}},fetch:async(url,options)=>{requests.push({url,options});return {ok:!locked,json:async()=>({ok:!locked})};}});
 return {nodes,canvas,timers,records,saved,requests,track,document,window,texts};
}
(async()=>{
 const main=setup();await settle();assert.equal(main.canvas.hidden,false);assert(!main.nodes.download.disabled);assert(main.texts.includes('School <script>'),'Names are rendered as text');
 await main.nodes.download.handlers.click();assert.equal(main.records[0].mimeType,'video/mp4');assert.equal(main.requests[0].options.cache,'no-store');assert.equal(main.requests[0].options.credentials,'omit');assert(!main.nodes.progress.hidden);
 main.timers.find(timer=>timer.ms===8000).fn();assert(main.saved[0].name.endsWith('.mp4'));assert(!main.saved[0].name.includes('<'));assert(main.track.stopped);assert.equal(main.nodes.status.textContent,'Saved');assert(!main.nodes.download.disabled);
 await main.nodes.share.handlers.click();assert.equal(main.nodes.status.textContent,'Copied');assert(main.requests.some(item=>item.copied==='/exam-results/public?lang=en'));
 const cancel=setup();await settle();await cancel.nodes.download.handlers.click();cancel.nodes.cancel.handlers.click();assert.equal(cancel.saved.length,0);assert.equal(cancel.nodes.status.textContent,'Cancelled');assert(cancel.track.stopped);
 const hidden=setup();await settle();await hidden.nodes.download.handlers.click();hidden.document.hidden=true;hidden.document.handlers.visibilitychange();assert.equal(hidden.saved.length,0);assert(hidden.track.stopped);
 const fallback=setup({webm:true});await settle();await fallback.nodes.download.handlers.click();fallback.timers.find(timer=>timer.ms===8000).fn();assert(fallback.saved[0].name.endsWith('.webm'));
 const unsupported=setup({unsupported:true});await settle();assert(unsupported.nodes.download.disabled);assert.equal(unsupported.nodes.status.textContent,'Unsupported');
 const locked=setup({locked:true});await settle();await locked.nodes.download.handlers.click();assert.equal(locked.records.length,0);assert.equal(locked.nodes.status.textContent,'Locked');
 const reduced=setup({reduced:true});await settle();assert.equal(reduced.nodes.motion.textContent,'Play');reduced.nodes.motion.handlers.click();assert.equal(reduced.nodes.motion.textContent,'Pause');
 console.log('Results celebration: MP4/WebM export, release recheck, cancellation, background cleanup, safe names, share fallback and reduced motion passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
