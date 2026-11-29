const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
class Element{constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.handlers={};}append(...nodes){this.children.push(...nodes);}replaceChildren(){this.children=[];}setAttribute(){}addEventListener(name,fn){this.handlers[name]=fn;}contains(node){return this.children.includes(node);}}
const box=new Element('aside');box.dataset.url='/alerts';let midnight,resolveFetch,opened;
const RealDate=Date;class Clock extends RealDate{constructor(...args){super(...(args.length?args:['2026-11-29T23:00:00Z']));}}
const window={addEventListener(){},openDigitalisationBundle:id=>opened=id};
const context={window,document:{querySelector:()=>box,createElement:tag=>new Element(tag),addEventListener(){}},Date:Clock,setTimeout:(fn,delay)=>midnight={fn,delay},setInterval:fn=>context.refresh=fn,fetch:()=>new Promise(resolve=>resolveFetch=resolve)};
vm.runInNewContext(fs.readFileSync('app/static/js/digitalisation_alerts.js','utf8'),context);
assert.equal(midnight.delay,4*3600000+50);
const alert={id:4,color:'red',href:'/bundle/4',message:'Bundle D4-26 should have been shipped by 28/11/2026',overdue:true};
window.updateDigitalisationAlerts([alert]);assert.equal(box.hidden,false);assert.equal(box.children[0].className,'dsa-alert dsa-red');assert.equal(box.children[0].children[2].textContent,'Overdue');
let prevented=false;box.handlers.click({target:{closest:()=>box.children[0]},preventDefault:()=>prevented=true});assert.equal(opened,'4');assert.equal(prevented,true);
(async()=>{const pending=context.refresh();window.updateDigitalisationAlerts([]);resolveFetch({ok:true,json:async()=>({ok:true,alerts:[alert]})});await pending;assert.equal(box.hidden,true);assert.equal(box.children.length,0);console.log('Digitalisation alert rendering, modal access, Argentina midnight and stale-response protection passed');})().catch(error=>{console.error(error);process.exitCode=1;});
