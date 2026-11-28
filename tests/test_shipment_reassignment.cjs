const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
let observe;
const clickHandlers = [];
const modal = {classList:{contains:() => modal.open}, open:false};
const section = {visible:false, getClientRects:() => section.visible ? [{}] : [], closest:() => modal};
const dialog = {
  dataset:{}, open:false, handlers:{},
  closest:() => section,
  showModal(){this.open=true;this.opens=(this.opens || 0)+1;},
  close(){this.open=false;},
  addEventListener(name,fn){this.handlers[name]=fn;},
  getBoundingClientRect:()=>({left:10,right:100,top:10,bottom:100}),
  setAttribute(name,value){this[name]=value;}
};
const document = {
  body:{}, querySelectorAll:() => [dialog],
  querySelector:() => dialog.open ? dialog : null,
  getElementById:() => dialog,
  addEventListener(name,fn){clickHandlers.push(fn);}
};
class MutationObserver {constructor(fn){observe=fn;} observe(){}}
vm.runInNewContext(fs.readFileSync('app/static/js/shipment_reassignment.js','utf8'), {document,MutationObserver});
assert.equal(dialog.open,false,'Closed Shipment does not open the review');
modal.open=true;observe();assert.equal(dialog.open,false,'Staffing does not open the hidden Shipment review');
section.visible=true;observe();assert.equal(dialog.open,true,'Opening Shipment prompts for review');
observe();assert.equal(dialog.opens,1,'Review is not opened repeatedly');
const closer={closest:()=>dialog};
clickHandlers[0]({target:{closest:selector => selector==='[data-shipment-review-close]' ? closer : null}});
assert.equal(dialog.open,false);
observe();assert.equal(dialog.open,false,'Closing the prompt allows reading the blocked section');
const opener={dataset:{shipmentReviewOpen:'review'}};
clickHandlers[0]({target:{closest:selector => selector==='[data-shipment-review-open]' ? opener : null}});
assert.equal(dialog.open,true,'The review can be reopened');
dialog.handlers.click({target:dialog,clientX:0,clientY:0});assert.equal(dialog.open,false,'Backdrop closes the prompt');
modal.open=false;observe();modal.open=true;observe();assert.equal(dialog.open,true,'Reopening Shipment prompts again');
dialog.handlers.submit();assert.equal(dialog['aria-busy'],'true');
console.log('Shipment recipient review: auto-open only in Shipment, close/reopen/backdrop, and submit state passed.');
