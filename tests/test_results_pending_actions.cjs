const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag,text){this.tag=tag;this.textContent=text;this.children=[];this.handlers={};this.dataset={};}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}
 addEventListener(key,fn){this.handlers[key]=fn;}
 walk(){return this.children.flatMap(child=>[child,...child.walk()]);}
}
const target=new Node('section'),focused={dataset:{dppRowId:'one'},scrollIntoView(){this.scrolled=true;},focus(){this.focused=true;}};
const context={root:{querySelector:()=>target},body:{querySelectorAll:()=>[focused]},t:text=>text,make:(tag,text,cls)=>{const node=new Node(tag,text);node.className=cls;return node;}};
const source=fs.readFileSync('app/static/js/digitalisation_process.js','utf8');
vm.runInNewContext(source.slice(source.indexOf('  const renderPendingActions='),source.indexOf('  const render=()=>{'))+'globalThis.render=renderPendingActions;',context);
const row=(id,kind,owner='company',title='NEXT ACTION')=>({id,name:'Session <img>',module:'Reading and Writing',results_action:{kind,owner,title,lead:'Required next step.'}});
const bundle={rows:[row('one','digitisation'),row('two','digitisation','company','ACTION IN PROGRESS'),row('three','results_file'),row('four','sinapsis_upload'),row('five','','MANAGEMENT'),row('six','','')]};
context.render(bundle);
const texts=()=>target.walk().map(node=>node.textContent);
for(const label of ['Pending actions','Digitisation & closed-ended marking','Results file preparation','Sinapsis upload','In progress'])assert(texts().includes(label));
assert.equal(target.walk().filter(node=>node.tag==='details').length,3);
assert.equal(target.walk().filter(node=>node.tag==='li').length,4,'Management and completed rows are excluded from company tasks');
const button=target.walk().find(node=>node.tag==='button');button.handlers.click();assert(focused.scrolled&&focused.focused);
bundle.rows.forEach(row=>row.results_action.owner='');context.render(bundle);
assert(texts().includes('No pending actions for the digitalisation company in this bundle.'));
const many={rows:Array.from({length:5},(_,i)=>row(String(i),'digitisation'))};context.render(many);
assert.equal(target.walk().find(node=>node.tag==='details').open,false,'Large task groups start collapsed to preserve access to the records');
console.log('Company pending actions: workflow groups, live state, progress labels, safe labels, row navigation and compact large groups passed.');
