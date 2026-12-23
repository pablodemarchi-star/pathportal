const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/js/post_control_cards.js','utf8');
const configurations=new WeakMap(),scheduled=[],icons=[];
const context={configurations,window:{},schedule:row=>scheduled.push(row),icon:(gate,value)=>icons.push(value)};
vm.runInNewContext(source.slice(source.indexOf('  window.updatePostControlCard='),source.indexOf("  for(const [selector,kind,title]")),context);
function setup(kind){
 const chips=[{textContent:'Deadline 23/12/2026'},{textContent:'Timing unavailable · 23/12/2026'}];
 const classes={};const row={};const button={classList:{toggle:(name,value)=>classes[name]=value},closest:()=>row,querySelectorAll:()=>chips};
 const config={kind,gate:{dataset:{}},counter:{},meter:{attrs:{},setAttribute(k,v){this.attrs[k]=v;}},fill:{style:{}},footerLabel:{},arrow:{}};
 configurations.set(button,config);return {button,config,classes,chips};
}
for(const kind of ['attendance','return','results']){
 const {button,config,classes,chips}=setup(kind);
 context.window.updatePostControlCard(button,{gate:'BLOCKED',completed:0,total:4});
 assert(button.disabled);assert(classes['is-blocked']);assert.equal(config.footerLabel.textContent,'Not available yet');assert(config.arrow.hidden);assert.equal(config.fill.style.width,'0%');
 context.window.updatePostControlCard(button,{gate:'SEMI-UNBLOCKED',completed:3,total:4});
 assert(!button.disabled);assert(!classes['is-blocked']);assert.equal(config.fill.style.width,'75%');assert.equal(config.footerLabel.textContent,'Open details');assert.equal(config.meter.attrs['aria-valuenow'],'3');assert.equal(config.gate.dataset.postCardGate,'semi-unblocked');
 assert.equal(chips[0].textContent,'23/12/2026');assert.equal(chips[1].textContent,'Timing unavailable · 23/12/2026');
 if(kind==='results'){context.window.updatePostControlCard(button,{gate:'SEMI-UNBLOCKED',completed:4,total:4});assert(!button.disabled);assert.equal(config.fill.style.width,'100%');assert.equal(config.counter.textContent,'4/4 results');}
}
const empty=setup('results');context.window.updatePostControlCard(empty.button,{gate:'BLOCKED',completed:0,total:0});assert.equal(empty.config.counter.textContent,'Not configured');assert.equal(empty.config.fill.style.width,'0%');
const online={disabled:false};context.window.updatePostControlCard(online,{gate:'BLOCKED',completed:0,total:1});assert.equal(online.disabled,false,'Unconfigured Online controls keep their current behavior');
console.log('Common Onsite cards: gate styling, counters, live progress, dates, disabled controls and Online isolation passed.');
