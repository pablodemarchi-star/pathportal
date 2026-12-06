(() => {
  'use strict';
  const node=(tag,text,cls)=>{const item=document.createElement(tag);if(text!==undefined)item.textContent=text;if(cls)item.className=cls;return item;};
  document.querySelectorAll('[data-announcements-open]').forEach(link=>{
    const dialog=document.getElementById(link.dataset.announcementsOpen);if(!dialog)return;
    const root=dialog.querySelector('[data-staff-announcement-console]');if(!root)return;
    const status=root.querySelector('[data-playback-status]'),message=root.querySelector('[data-playback-message]'),controls=root.querySelector('[data-device-controls]'),list=root.querySelector('[data-playback-list]');
    const device=crypto.randomUUID()+crypto.randomUUID(),audio=new Audio();audio.preload='auto';
    const openAudiences=new Set();
    let safeUntil=0;
    let state,active=false,busy=false,loading=false,playingCommand='',watchdog,signature='',generation=0,transition=false;
    const url=root.dataset.api+'?device='+encodeURIComponent(device);
    const say=text=>{message.textContent=text;};
    const button=(text,handler,cls='announcement-control')=>{const item=node('button',text,cls);item.type='button';item.disabled=busy;item.addEventListener('click',handler);return item;};
    const halt=()=>{generation++;audio.pause();audio.removeAttribute('src');audio.load();playingCommand='';transition=false;clearTimeout(watchdog);};
    const lost=text=>{halt();active=false;signature='';say(text||'The playback device disconnected. Activate it again before continuing.');if(state){state.own_device=false;state.online=false;state.status='offline';paint();}};
    const request=async(options={})=>{const response=await fetch(url,{cache:'no-store',...options});const result=await response.json();if(!response.ok||!result.ok)throw Error(result.error||'Session audio is unavailable. Check your connection.');return result;};
    const post=async(action,fields={})=>{const sentAt=Date.now();const body=new FormData();body.set('csrf_token',root.dataset.csrf);body.set('device',device);body.set('action',action);for(const [key,value]of Object.entries(fields)){if(Array.isArray(value))value.forEach(item=>body.append(key,item));else body.set(key,value);}const result=await request({method:'POST',body});if(action==='heartbeat'||action==='claim')safeUntil=sentAt+6500;accept(result);return result;};
    const task=async fn=>{if(busy)return;busy=true;say('');paint();try{await fn();}catch(error){say(error.message);}finally{busy=false;signature='';paint();}};
    const playRequest=item=>task(async()=>{if(!state.online)throw Error('The playback device is disconnected.');if(state.status!=='idle')throw Error('An announcement is currently playing or paused. Please wait until it finishes or is stopped.');await post('play',{id:item.id,command:crypto.randomUUID()});});
    const accept=result=>{if(state&&result.revision<state.revision)return;state=result;
      if(active&&!state.own_device){lost('This device is no longer active. Playback has stopped.');return;}
      if(active){if(safeUntil<=Date.now()){lost('The connection was lost. Activate the device again.');return;}clearTimeout(watchdog);watchdog=setTimeout(()=>lost('The connection was lost. Playback has stopped for safety. Activate the device again.'),safeUntil-Date.now());}
      paint();sync();
    };
    const sync=async()=>{
      if(!active||!state?.own_device)return;
      if(state.status==='idle'||state.status==='offline'){if(playingCommand)halt();return;}
      if(state.status==='paused'){audio.pause();return;}
      if(transition)return;
      if(state.status==='loading'){
        const item=state.announcements.find(item=>item.id===state.current_id);if(!item)return;
        transition=true;const attempt=generation,command=state.command;
        try{
          if(playingCommand!==command){audio.pause();audio.src=item.audio_url+'?device='+encodeURIComponent(device);playingCommand=command;audio.load();}
          await audio.play();
          if(attempt!==generation||state.command!==command||!active){audio.pause();return;}
          if(state.status==='paused'){audio.pause();return;}
          await post('started',{command});
        }catch(error){audio.pause();if(active&&state.command===command){say('This audio could not be played. Check the device volume and connection, then retry.');try{await post('failed',{command});}catch(_){lost();}}}
        finally{transition=false;}
      }
    };
    const activate=()=>task(async()=>{
      // Unlock this media element during a real user gesture before remote requests arrive.
      audio.src='data:audio/wav;base64,UklGRiYAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQIAAAAAAA==';
      await audio.play();audio.pause();await post('claim');active=true;accept(state);
    });
    const release=()=>task(async()=>{halt();active=false;await post('release');say('Playback device disconnected.');});
    const paint=()=>{if(!state)return;
      const occupied=['loading','playing','paused'].includes(state.status);
      status.className='announcement-device-status '+(state.online?'is-connected':'is-offline');status.replaceChildren(node('span',state.online?'● Connected':'○ Disconnected','announcement-connection-chip'),node('strong',state.owner_name?'Playback: '+state.owner_name:'Playback responsible person not assigned'));
      status.append(node('p',occupied?(state.status==='paused'?'Paused: ':'Now playing: ')+state.current_title:'All session audio plays on the designated device.'));
      if(occupied)status.append(node('small','Other announcements cannot start until this audio finishes or is stopped.'));
      if(state.error&&!message.textContent)say(state.error);
      controls.replaceChildren();
      if(state.responsible){if(active&&state.own_device){controls.append(button('Disconnect this device',release),node('small','Keep this browser tab visible and connected. Closing the modal does not stop playback.'));if(occupied){controls.append(button(state.status==='paused'?'Resume':'Pause',()=>task(()=>post(state.status==='paused'?'resume':'pause',{command:state.command}))),button('Stop',()=>task(()=>post('stop',{command:state.command}))));}}
        else{const activateButton=button('Use this device for playback',activate,'announcement-control is-primary');activateButton.disabled=busy||(state.online&&!state.own_device)||state.handover_wait>0;controls.append(activateButton,node('small',state.handover_wait>0?'The previous playback device is disconnecting. Please wait a few seconds.':state.online&&!state.own_device?'Another device is active. Disconnect it first.':'Activate once, then keep this tab visible. Only this device will play session audio.'));}}
      const next=JSON.stringify([state.announcements,state.permissions,state.people,state.responsible,state.online,occupied,busy]);if(signature===next)return;signature=next;list.replaceChildren();
      for(const item of state.announcements){const card=node('article'),heading=node('div',undefined,'announcement-track-heading');heading.append(node('h3',item.title));const play=button(state.responsible?'Play on designated device':'Request playback',()=>playRequest(item),'announcement-control is-primary');play.disabled=busy||!state.online;heading.append(play);card.append(heading);
        if(state.responsible){const detail=node('details',undefined,'announcement-audience');detail.open=openAudiences.has(item.id);detail.addEventListener('toggle',()=>{if(detail.open)openAudiences.add(item.id);else openAudiences.delete(item.id);});const selected=state.permissions[item.id]||[];detail.append(node('summary','Staff access · '+selected.filter(ref=>ref!==state.owner_ref).length+' selected'));
          detail.append(node('p','Select who can see and request this announcement. You always have access.'));
          const checks=[];for(const person of state.people){if(person.ref===state.owner_ref)continue;const label=node('label'),check=node('input');check.type='checkbox';check.value=person.ref;check.checked=selected.includes(person.ref);check.disabled=busy;checks.push(check);check.addEventListener('change',()=>task(()=>post('permissions',{id:item.id,revision:state.revision,staff:checks.filter(input=>input.checked).map(input=>input.value)})));label.append(check,node('span',person.name+' · '+person.roles.join(', ')));detail.append(label);}card.append(detail);}
        list.append(card);
      }
      if(!state.announcements.length)list.append(node('p','No announcements have been assigned to you.'));
    };
    const load=async()=>{if(loading||busy)return;loading=true;try{if(active)await post('heartbeat');else accept(await request());}catch(error){if(active)lost(error.message);else{say(error.message);if(state){state.online=false;state.status='offline';signature='';paint();}}}finally{loading=false;}};
    audio.addEventListener('ended',()=>{if(active&&playingCommand)post('ended',{command:playingCommand}).catch(error=>lost(error.message));});
    audio.addEventListener('error',()=>{if(active&&playingCommand&&!transition)post('failed',{command:playingCommand}).catch(error=>lost(error.message));});
    link.addEventListener('click',event=>{event.preventDefault();if(!dialog.open)dialog.showModal();load();});
    dialog.querySelector('[data-announcements-close]').addEventListener('click',()=>dialog.close());
    dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close();});
    dialog.addEventListener('close',()=>link.focus());
    const disconnect=()=>{if(!active)return;halt();active=false;post('release').catch(()=>{});};
    document.addEventListener('visibilitychange',()=>{if(document.hidden)disconnect();});window.addEventListener('pagehide',disconnect);
    setInterval(()=>{if(dialog.open||active)load();},1500);
  });
})();
