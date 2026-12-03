const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
class Node{
 constructor(tag='div'){this.tag=tag;this.children=[];this.events={};this.attrs={};this.dataset={};this.value='';this.hidden=false;this.classList={toggle(){},add(){},remove(){}};}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}setAttribute(key,value){this.attrs[key]=value;}addEventListener(key,value){this.events[key]=value;}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}querySelector(selector){return(this.nodes||={})[selector]||=(new Node());}querySelectorAll(){return[];}
 showModal(){this.open=true;}close(){this.open=false;}remove(){this.removed=true;}getBoundingClientRect(){return{left:0,right:100,top:0,bottom:100};}
}
const storage=new Map(),root=new Node();root.dataset={external:'1',api:'/data',rowBase:'/rows/__row__',csrf:'token'};
const title=new Node('h1');title.dataset.dppI18n='Digitalisation process';const heading=new Node('th');heading.dataset.dppI18n='Shipped packaged';root.querySelectorAll=selector=>selector==='[data-dpp-i18n]'?[title,heading]:[];
const popupHost=new Node(),document={documentElement:{lang:'en'},title:'',body:popupHost,hidden:false,querySelector:selector=>selector.startsWith('[data-digital-process]')?root:null,createElement:tag=>new Node(tag)};
const row={id:'r1',name:'Original session',date:'10/11/2026',module:'Reading and writing',status:'Pending',can_edit:true,can_complete:false,external_open:true,revision:'1',submitted:[],shipped_packages:[{name:'Original filename.jpg',url:'https://drive.google.com/file/d/pkg/view',preview:'https://drive.google.com/file/d/pkg/preview'}],folder:'https://drive.google.com/folder',marking:[],results:[]};
const state={bundles:[{id:1,code:'D1-26',shipment_date:'01/12/2026',status:'Pending',rows:[row]}]};
let posts=0,confirmation;
class FormData{constructor(){this.values={};}set(key,value){this.values[key]=value;}append(key,value){(this.values[key]||=[]).push(value);}}
const context={window:{addEventListener(){}},document,localStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)},crypto:{randomUUID:()=> 'test-request'},FormData,fetch:async(url,options={})=>{if(options.method==='POST'){posts++;return{ok:false,json:async()=>({ok:false,error:'This row is Completed and is locked.'})};}return{ok:true,json:async()=>({ok:true,state:structuredClone(state)})};},confirm:message=>{confirmation=message;return false;},setInterval(){},encodeURIComponent};
vm.createContext(context);const languageSource=fs.readFileSync('app/static/js/digitalisation_process_i18n.js','utf8');vm.runInContext(languageSource,context);vm.runInContext(fs.readFileSync('app/static/js/digitalisation_process.js','utf8'),context);
const settle=()=>new Promise(resolve=>setImmediate(resolve)),cells=()=>root.querySelector('[data-dpp-rows]').children[0].children;
(async()=>{
 await settle();assert.equal(context.window.DigitalisationLanguage.get(),'en');assert.equal(title.textContent,'Digitalisation process');
 const select=root.querySelector('[data-dpp-language]');select.events.change({target:{value:'es'}});
 assert.equal(document.documentElement.lang,'es');assert.equal(title.textContent,'Proceso de digitalización');assert.equal(heading.textContent,'Paquetes enviados');assert.equal(storage.get('digitalisation-process-language'),'es');assert.equal(posts,0);
 assert.equal(cells()[0].children[0].textContent,'Original session');assert.equal(cells()[1].children[0].textContent,'Lectura y escritura');assert.equal(cells()[2].children[0].textContent,'Original filename.jpg');assert.equal(cells()[3].dataset.label,'Listado de exámenes entregados');
 const status=cells()[6].walk().find(node=>node.tag==='select');assert.equal(status.children[0].textContent,'Pendiente');assert.equal(status.children[0].value,'Pending');assert.equal(status.children[1].textContent,'Completado');assert(status.children[1].disabled);
 cells()[2].children[0].events.click({preventDefault(){}});const viewer=popupHost.children.at(-1);assert.equal(viewer.walk().find(node=>node.tag==='a').textContent,'Abrir en Drive / descargar ↗');assert.equal(viewer.walk().find(node=>node.tag==='button').attrs['aria-label'],'Cerrar vista previa');
 const upload=cells()[5].walk().find(node=>node.tag==='input');upload.files=[{name:'wrong.pdf'}];upload.events.change();assert(cells()[6].walk().some(node=>node.textContent?.startsWith('Seleccioná archivos Excel')));assert.equal(posts,0);
 const valid=cells()[5].walk().find(node=>node.tag==='input');valid.files=[{name:'correct.xlsx'}];valid.events.change();await settle();await settle();assert.equal(posts,1);assert.equal(root.querySelector('[data-dpp-feedback]').textContent,'Esta fila está completada y no se puede editar.');
 vm.runInContext(languageSource,context);assert.equal(context.window.DigitalisationLanguage.get(),'es');
 select.events.change({target:{value:'en'}});assert.equal(document.documentElement.lang,'en');assert.equal(title.textContent,'Digitalisation process');assert.equal(cells()[1].children[0].textContent,'Reading and writing');assert.equal(posts,1);
 console.log('External language selector: English default, Spanish UI and errors, original names, status values and locks, viewer, persistence, and switching without writes passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
