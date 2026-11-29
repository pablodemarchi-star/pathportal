(() => {
  const box=document.querySelector('[data-digitalisation-alerts]');if(!box)return;
  let reading=false,writeEpoch=0;
  const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
  const render=alerts=>{
    if(!Array.isArray(alerts))return;box.replaceChildren();box.hidden=!alerts.length;
    for(const alert of alerts){const link=make('a',undefined,'dsa-alert dsa-'+alert.color);link.href=alert.href;link.dataset.dsaBundle=String(alert.id);link.append(make('span','LOGISTICS','responsible-chip users-department-chip'),make('strong',alert.message));if(alert.overdue)link.append(make('span','Overdue','bundle-action-overdue-chip'));const arrow=make('span','↗','dsa-arrow');arrow.setAttribute('aria-hidden','true');link.append(arrow);box.append(link);}
  };
  window.updateDigitalisationAlerts=alerts=>{writeEpoch++;render(alerts);};
  box.addEventListener('click',event=>{const link=event.target.closest('[data-dsa-bundle]');if(link&&box.contains(link)&&window.openDigitalisationBundle){event.preventDefault();window.openDigitalisationBundle(link.dataset.dsaBundle);}});
  const refresh=async()=>{if(reading||document.hidden)return;reading=true;const token=writeEpoch;try{const response=await fetch(box.dataset.url,{cache:'no-store',headers:{Accept:'application/json'}});const result=await response.json();if(response.ok&&result.ok&&token===writeEpoch)render(result.alerts);}catch(_){ }finally{reading=false;}};
  const midnight=()=>{const now=new Date();let next=Date.UTC(now.getUTCFullYear(),now.getUTCMonth(),now.getUTCDate(),3);if(next<=now.getTime())next+=86400000;setTimeout(()=>{refresh();midnight();},next-now.getTime()+50);};midnight();
  setInterval(refresh,30000);window.addEventListener('focus',refresh);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
})();
