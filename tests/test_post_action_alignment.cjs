const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/js/post_action_alignment.js','utf8');
const slots=['attendance','receipt','materials'];
const descriptions=slots.map((slot,index)=>({hidden:index===1,style:{},naturalHeight:index===0?54:18}));
function height(item){return Math.max(item.naturalHeight,parseFloat(item.style.minHeight)||0);}
const departments=slots.map(()=>({style:{},getBoundingClientRect(){return {height:Math.max(25,parseFloat(this.style.minHeight)||0)};}}));
const stack={style:{}};
const actions={getBoundingClientRect(){return {top:100,height:descriptions.filter(d=>!d.hidden).reduce((sum,d)=>sum+height(d),0)+12};}};
descriptions.forEach((item,index)=>{item.getBoundingClientRect=()=>({height:height(item),top:100+descriptions.slice(0,index).filter(d=>!d.hidden).reduce((sum,d)=>sum+height(d)+12,0)});});
const row={querySelector(selector){if(selector==='[data-post-actions]')return actions;if(selector==='.pa-department-stack')return stack;const key=selector.match(/="(.*?)"/)[1];return (selector.includes('department')?departments:descriptions)[slots.indexOf(key)];}};
const context={slots};vm.runInNewContext(source.slice(source.indexOf('  const align=row=>{'),source.indexOf('  window.syncPostActionDepartments'))+'globalThis.align=align;',context);
context.align(row);
assert.equal(departments[2].style.top,'66px','Logistics follows the full wrapped attendance action and skips inactive actions');
assert.equal(stack.style.height,'91px');
descriptions[0].naturalHeight=90;context.align(row);assert.equal(departments[2].style.top,'102px','Resizing keeps Logistics aligned with its action');
descriptions[0].hidden=true;context.align(row);assert.equal(departments[2].style.top,'0px','Completed actions leave no empty department rows');
descriptions[0].hidden=false;descriptions[0].naturalHeight=18;context.align(row);assert.equal(departments[2].style.top,'37px','Short descriptions leave room for the department chip');
console.log('Post action alignment: wrapped text, resizing, inactive tasks and chip heights passed.');
