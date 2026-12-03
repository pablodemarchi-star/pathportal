const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag='div'){this.tag=tag;this.children=[];this.events={};this.dataset={};this.value='';this.checked=false;}
 append(...nodes){nodes.forEach(node=>{node.parentElement=this;this.children.push(node);});}
 setAttribute(key,value){(this.attrs||={})[key]=value;}addEventListener(key,handler){this.events[key]=handler;}focus(){this.focused=true;}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}querySelectorAll(selector){return selector==='input'?this.walk().filter(node=>node.tag==='input'):[];}
 closest(){return this;}remove(){this.parentElement.children=this.parentElement.children.filter(node=>node!==this);}
}
const root=new Node(),toggle=new Node('input'),list=new Node(),fields=new Node(),help=new Node(),label=new Node(),missing=new Node(),add=new Node('button');
const radios=[new Node('input'),new Node('input')];let organiser='the exam centre';
const form={querySelector(){return{value:organiser};},querySelectorAll(){return radios;}};
root.closest=()=>form;root.querySelector=selector=>({'[data-external-feedback-toggle]':toggle,'[data-external-feedback-list]':list,'[data-external-feedback-fields]':fields,'[data-external-feedback-path-help]':help,'[data-external-feedback-label]':label,'[data-external-feedback-missing]':missing,'[data-add-feedback-institution]':add}[selector]);
vm.runInNewContext(fs.readFileSync('app/static/js/external_feedback_config.js','utf8'),{document:{querySelectorAll:()=>[root],createElement:tag=>new Node(tag)}});
assert(fields.hidden);assert(!toggle.disabled);assert(missing.hidden);
organiser='Path Examinations';radios[1].events.change();assert(toggle.checked);assert(toggle.disabled);assert(!fields.hidden);assert(!help.hidden);assert(!missing.hidden);assert.equal(label.textContent,'Feedback from external institutions');
add.events.click();const input=list.querySelectorAll('input')[0];assert(input.focused);assert.equal(input.name,'external_feedback_names');input.value='North Institute';list.events.input();assert(missing.hidden);
list.events.click({target:list.children[0].children[1]});assert.equal(list.children.length,0);assert(!missing.hidden);
organiser='the exam centre';radios[0].events.change();assert(!toggle.disabled);assert(help.hidden);assert.equal(label.textContent,'Additional feedback from external institutions');toggle.checked=false;toggle.events.change();assert(fields.hidden);
console.log('External feedback configuration: optional centre mode, required Path mode, institution names, removal and empty-configuration notice passed.');
