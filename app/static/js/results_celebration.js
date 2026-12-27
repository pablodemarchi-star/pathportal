/* The screen and downloadable video share one original, silent 9:16 animation. */
(() => {
  const root=document.querySelector('[data-celebration]');if(!root)return;
  const data=JSON.parse(document.getElementById('celebration-data').textContent),copy=data.copy;
  const canvas=root.querySelector('[data-celebration-canvas]'),ctx=canvas.getContext('2d');if(!ctx)return;
  const download=root.querySelector('[data-celebration-download]'),share=root.querySelector('[data-celebration-share]');
  const motion=root.querySelector('[data-celebration-motion]'),status=root.querySelector('[data-celebration-status]');
  const progress=root.querySelector('[data-celebration-progress]'),cancel=root.querySelector('[data-celebration-cancel]');
  const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const duration=8000,colors=['#8fe3cf','#ead29b','#4b9dad','#d4f1e5'];
  let paused=reduced,started=performance.now(),held=4000,recorder=null,stream=null,timer=null,cancelled=false,exporting=false,frame=null;
  const logo=new Image();logo.src=data.logo_url;
  const ease=value=>1-Math.pow(1-Math.max(0,Math.min(1,value)),3);
  const fade=(at,delay)=>ease((at-delay)/700);
  function rounded(x,y,w,h,r){ctx.beginPath();ctx.roundRect(x,y,w,h,r);}
  function text(value,x,y,size,color='#f5f8f7',weight=600){ctx.font=`${weight} ${size}px Arial, Helvetica, sans-serif`;ctx.fillStyle=color;ctx.fillText(value,x,y);}
  function wrap(value,size,width){
    ctx.font=`600 ${size}px Arial, Helvetica, sans-serif`;
    const words=value.split(/\s+/),lines=[];let line='';
    for(const word of words){
      if(ctx.measureText(word).width>width){
        if(line){lines.push(line);line='';}
        for(const char of Array.from(word)){if(ctx.measureText(line+char).width>width){lines.push(line);line='';}line+=char;}
      }else{
        const next=line?line+' '+word:word;
        if(line&&ctx.measureText(next).width>width){lines.push(line);line=word;}else line=next;
      }
    }
    if(line)lines.push(line);return lines;
  }
  function fitted(value,x,y,width,height,size,color,weight=600){
    let lines=wrap(value,size,width);
    while(lines.length*size*1.25>height&&size>16){size--;lines=wrap(value,size,width);}
    lines.forEach((line,index)=>text(line,x,y+index*size*1.25,size,color,weight));
  }
  function star(x,y,r,rotation,alpha){
    ctx.save();ctx.translate(x,y);ctx.rotate(rotation);ctx.globalAlpha=alpha;
    const gradient=ctx.createLinearGradient(-r,-r,r,r);gradient.addColorStop(0,'#fff2c6');gradient.addColorStop(1,'#ad8f54');
    ctx.fillStyle=gradient;ctx.beginPath();for(let i=0;i<8;i++){const a=-Math.PI/2+i*Math.PI/4,rad=i%2?26:r;const px=Math.cos(a)*rad,py=Math.sin(a)*rad;if(!i)ctx.moveTo(px,py);else ctx.lineTo(px,py);}ctx.closePath();ctx.fill();ctx.restore();
  }
  function draw(at){
    ctx.globalAlpha=1;ctx.clearRect(0,0,720,1280);
    const background=ctx.createLinearGradient(0,0,720,1280);background.addColorStop(0,'#071325');background.addColorStop(1,'#103b46');ctx.fillStyle=background;ctx.fillRect(0,0,720,1280);
    const glow=ctx.createRadialGradient(590,200,0,590,200,550);glow.addColorStop(0,'#28727d66');glow.addColorStop(1,'#28727d00');ctx.fillStyle=glow;ctx.fillRect(0,0,720,1280);
    ctx.strokeStyle='#2b5867';ctx.lineWidth=1.4;rounded(26,26,668,1228,28);ctx.stroke();
    ctx.save();ctx.translate(650,170);ctx.rotate(at/18000);ctx.strokeStyle='#38788588';for(const r of [150,205,267]){ctx.beginPath();ctx.arc(0,0,r,0,Math.PI*1.7);ctx.stroke();}ctx.restore();
    ctx.save();ctx.globalAlpha=.45;ctx.strokeStyle='#3b8391';ctx.beginPath();ctx.arc(-55,1120,220,0,Math.PI*2);ctx.stroke();ctx.restore();
    // Sparse, slow-moving confetti stays outside the reading area.
    for(let i=0;i<22;i++){
      const t=at/1000,seed=i*97.31,x=i%2===0?36+(i*13)%45:640+(i*11)%44,y=(seed+t*(10+i%5)*8)%1180+50;
      ctx.save();ctx.translate(x,y);ctx.rotate(seed+t*.4);ctx.fillStyle=colors[i%4];ctx.globalAlpha=.32*fade(at,200);ctx.fillRect(-3,-7,6,14);ctx.restore();
    }
    if(logo.complete&&logo.naturalWidth){const scale=Math.min(230/logo.naturalWidth,83/logo.naturalHeight);ctx.drawImage(logo,54,58,logo.naturalWidth*scale,logo.naturalHeight*scale);}else text('PATH',54,112,42,'#f5f8f7',700);
    text(copy.eyebrow,54,210,19,'#88e4d2',700);
    star(594,309,73,.12+Math.sin(at/1800)*.12,fade(at,120));
    copy.heading.forEach((line,index)=>{
      const show=fade(at,300+index*190);ctx.save();ctx.globalAlpha=show;
      fitted(line,50,346+index*86+(1-show)*22,620,90,77,'#f5f8f7',700);ctx.restore();
    });
    ctx.save();ctx.globalAlpha=fade(at,1100);text(copy.title,54,635,35,'#8fe3cf',600);ctx.restore();
    ctx.save();const names=fade(at,1450);ctx.globalAlpha=names;
    fitted(data.session_name,54,744+(1-names)*14,612,100,40,'#f5f8f7',600);
    if(data.institution_name)fitted(data.institution_name,54,850,612,62,28,'#bbd2db',400);
    text(data.date,54,920,21,'#8facbb',400);ctx.restore();
    ctx.save();ctx.globalAlpha=fade(at,2100);rounded(52,966,616,142,20);ctx.fillStyle='#16444b';ctx.fill();ctx.strokeStyle='#347a78';ctx.stroke();
    ctx.fillStyle='#8fe3cf';ctx.beginPath();ctx.arc(83,1000,4+Math.sin(at/650)*.7,0,Math.PI*2);ctx.fill();text(copy.available,98,1007,20,'#9aead9',700);
    fitted(copy.sinapsis,78,1052,561,65,24,'#e1eeea',400);ctx.restore();
    ctx.save();ctx.globalAlpha=fade(at,2500);fitted(copy.footer,54,1170,612,35,24,'#ead29b',400);text('PATH INTERNATIONAL EXAMINATIONS',54,1220,16,'#85a3b1',500);ctx.restore();
  }
  function animate(now){
    if(!document.hidden){
      const at=paused&&!exporting?held:(now-started)%duration;draw(at);
      if(exporting){const seconds=Math.min(8,(now-started)/1000);progress.value=seconds;status.textContent=`${copy.progress} · ${Math.ceil(seconds)}/8 s`;}
    }
    frame=window.requestAnimationFrame(animate);
  }
  function syncMotion(){motion.textContent=paused?copy.play:copy.pause;motion.setAttribute('aria-pressed',String(paused));}
  motion.addEventListener('click',()=>{if(exporting)return;if(paused)started=performance.now()-held;else held=(performance.now()-started)%duration;paused=!paused;syncMotion();});
  async function available(){
    const response=await fetch(data.status_url,{cache:'no-store',credentials:'omit',headers:{Accept:'application/json'}});
    if(!response.ok)throw Error(copy.locked);
    const value=await response.json();if(!value.ok)throw Error(copy.locked);
  }
  function chooseType(){
    if(typeof MediaRecorder==='undefined'||typeof canvas.captureStream!=='function')return '';
    return ['video/mp4;codecs=avc1.42E01E','video/mp4','video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'].find(type=>MediaRecorder.isTypeSupported(type))||'';
  }
  const type=chooseType();
  function cleanup(){
    window.clearTimeout(timer);stream?.getTracks().forEach(track=>track.stop());stream=null;recorder=null;exporting=false;
    download.disabled=!type;download.textContent=copy.download;motion.disabled=false;progress.hidden=true;cancel.hidden=true;
    started=performance.now()-held;syncMotion();
  }
  function save(blob,extension){
    const href=URL.createObjectURL(blob),link=document.createElement('a');link.href=href;
    const name=data.session_name.replace(/[^\p{L}\p{N} -]/gu,'').slice(0,80)||'Path';
    link.download=`Path-${name}-${data.language}.${extension}`;document.body.append(link);link.click();link.remove();window.setTimeout(()=>URL.revokeObjectURL(href),60000);
  }
  download.addEventListener('click',async()=>{
    if(exporting||download.disabled)return;
    download.disabled=true;status.textContent=copy.checking;
    try{
      await available();if(!type)throw Error(copy.unsupported);
      if(document.hidden)throw Error(copy.failed);
      cancelled=false;const chunks=[];
      stream=canvas.captureStream(30);recorder=new MediaRecorder(stream,{mimeType:type,videoBitsPerSecond:5000000});
      recorder.addEventListener('dataavailable',event=>{if(event.data.size)chunks.push(event.data);});
      recorder.addEventListener('error',()=>{cancelled=true;status.textContent=copy.failed;cleanup();});
      recorder.addEventListener('stop',()=>{
        const mime=recorder?.mimeType||type;
        if(!cancelled&&chunks.length){save(new Blob(chunks,{type:mime}),mime.includes('mp4')?'mp4':'webm');status.textContent=copy.saved;}
        else if(!cancelled)status.textContent=copy.failed;
        cleanup();
      });
      held=4000;started=performance.now();draw(0);exporting=true;motion.disabled=true;progress.hidden=false;progress.value=0;cancel.hidden=false;
      download.textContent=copy.saving;recorder.start(250);
      timer=window.setTimeout(()=>{if(recorder?.state==='recording')recorder.stop();},duration);
    }catch(error){status.textContent=error.message||copy.failed;cleanup();}
  });
  function cancelExport(message){if(!exporting)return;cancelled=true;status.textContent=message;if(recorder?.state==='recording')recorder.stop();else cleanup();}
  cancel.addEventListener('click',()=>cancelExport(copy.cancelled));
  document.addEventListener('visibilitychange',()=>{if(document.hidden)cancelExport(copy.failed);});
  share.addEventListener('click',async()=>{
    try{
      if(navigator.share){await navigator.share({title:copy.title+' · '+data.session_name,text:copy.share_text,url:data.share_url});return;}
      if(navigator.clipboard?.writeText){await navigator.clipboard.writeText(data.share_url);status.textContent=copy.copied;return;}
      throw Error('clipboard unavailable');
    }catch(error){if(error.name==='AbortError')return;root.querySelector('[data-celebration-copy]').hidden=false;}
  });
  async function init(){
    try{await logo.decode();}catch(_){/* Branded text remains available if the logo fails. */}
    root.querySelector('[data-celebration-poster]').hidden=true;canvas.hidden=false;motion.hidden=false;
    download.disabled=!type;if(!type)status.textContent=copy.unsupported;
    syncMotion();draw(paused?held:0);frame=window.requestAnimationFrame(animate);
  }
  window.addEventListener('pagehide',()=>{cancelExport(copy.cancelled);if(frame)window.cancelAnimationFrame(frame);});
  window.addEventListener('pageshow',event=>{if(event.persisted){started=performance.now()-held;frame=window.requestAnimationFrame(animate);}});
  init();
})();
