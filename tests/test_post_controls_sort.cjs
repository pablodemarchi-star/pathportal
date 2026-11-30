const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const make=(id,order,complete,arrival)=>({id,dataset:{postOriginalOrder:String(order),attendanceComplete:String(complete),arrivalSort:arrival}});
const rows=[make('pending older',2,0,'2026-12-09'),make('complete later',0,1,'2026-12-05'),make('pending recent',1,0,'2026-12-01'),make('complete missing',3,1,'9999-12-31')];
const body={querySelectorAll:()=>rows,append(row){rows.splice(rows.indexOf(row),1);rows.push(row);}};
const table={querySelector:()=>body},window={};
const source=fs.readFileSync('app/static/js/post_action_alignment.js','utf8');
vm.runInNewContext(source.slice(0,source.indexOf('  const slots='))+'})();',{window,document:{querySelector:()=>table}});
window.sortPostRows();assert.deepEqual(rows.map(row=>row.id),['pending recent','pending older','complete later','complete missing']);
rows[0].dataset.attendanceComplete='1';window.sortPostRows();assert.deepEqual(rows.map(row=>row.id),['pending older','pending recent','complete later','complete missing']);
rows.find(row=>row.id==='complete later').dataset.attendanceComplete='0';window.sortPostRows();assert.deepEqual(rows.map(row=>row.id),['complete later','pending older','pending recent','complete missing']);
console.log('Post controls sort: pending order is preserved; completed sessions follow arrival date; missing dates are last; live changes reorder correctly.');
const row=(id,order,complete,arrival,rank,shipment,bundle)=>{const item=make(id,order,complete,arrival);Object.assign(item.dataset,{bundleSortRank:String(rank),bundleSortDate:shipment,bundleSortId:String(bundle)});return item;};
rows.splice(0,rows.length,
 row('shipped',0,0,'2026-11-20',2,'2026-11-25',1),
 row('later pending attendance',1,0,'2026-11-24',0,'2026-12-10',3),
 row('next completed attendance',2,1,'2026-11-26',0,'2026-12-01',2),
 row('unassigned',3,0,'2026-11-21',1,'',0),
 row('next pending attendance',4,0,'2026-11-28',0,'2026-12-01',2),
 row('overdue bundle',5,1,'2026-11-20',0,'2026-11-24',4));
window.sortPostRows();assert.deepEqual(rows.map(item=>item.id),['overdue bundle','next pending attendance','next completed attendance','later pending attendance','unassigned','shipped']);
for(const item of rows.filter(item=>item.dataset.bundleSortId==='2'))item.dataset.bundleSortRank='2';
window.sortPostRows();assert.deepEqual(rows.map(item=>item.id),['overdue bundle','later pending attendance','unassigned','shipped','next pending attendance','next completed attendance']);
console.log('Bundle priority: overdue and upcoming shipments first, Attendance priority within each bundle, unassigned next, Shipped last; live shipment updates reorder all members.');
