/* An AudioContext unlocked by the initial tap also supports later remote commands. */
(() => {
  'use strict';
  const Context=window.AudioContext||window.webkitAudioContext;
  if(!Context)return;
  const navigator=window.navigator;
  const appleMobile=Boolean(navigator&&(/iP(?:hone|ad|od)/.test(navigator.userAgent||'')||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1)));
  // Older iOS cannot change Web Audio's ambient/silent-switch routing. Use the
  // console's native media element fallback on those devices instead.
  if(appleMobile&&!navigator.audioSession)return;
  const useMediaPlayback=()=>{
    if(!navigator?.audioSession)return;
    navigator.audioSession.type='playback';
    if(navigator.audioSession.type!=='playback')throw Error('This browser could not enable media audio playback. Please reopen the portal in Safari.');
  };
  window.PathAnnouncementAudio=class {
    constructor(){this.context=null;this.listeners={};this.buffer=null;this.source=null;this.offset=0;this.startedAt=0;this.wanted=false;this.version=0;this._src='';this.controller=null;}
    addEventListener(name,handler){(this.listeners[name]||=[]).push(handler);}
    emit(name){for(const handler of this.listeners[name]||[])handler();}
    async unlock(){
      useMediaPlayback();
      this.context ||= new Context();
      // Call resume and start a silent buffer directly within the tap handler.
      const resumed=this.context.resume();
      const silent=this.context.createBufferSource();silent.buffer=this.context.createBuffer(1,1,this.context.sampleRate);silent.connect(this.context.destination);silent.onended=()=>silent.disconnect();silent.start(0);
      await resumed;
      if(this.context.state!=='running')throw Error('Audio is blocked by this browser. Tap again to activate playback.');
    }
    get src(){return this._src;}
    set src(value){this.pause();this.version++;this.controller?.abort();this.controller=null;this._src=value;this.buffer=null;this.offset=0;}
    get isPlaying(){return Boolean(this.source&&this.context?.state==='running');}
    get interrupted(){return Boolean(this.source&&this.context?.state!=='running');}
    load(){}
    removeAttribute(name){if(name==='src')this.src='';}
    async play(){
      useMediaPlayback();
      if(!this.context||this.context.state!=='running')throw Error('Tap Use this device for playback to enable audio in this browser.');
      this.wanted=true;const version=this.version;
      if(!this.buffer){
        this.controller=new AbortController();
        const response=await fetch(this._src,{cache:'no-store',signal:this.controller.signal});
        if(!response.ok)throw Error('The announcement audio could not be loaded.');
        const bytes=await response.arrayBuffer();
        const buffer=await new Promise((resolve,reject)=>this.context.decodeAudioData(bytes,resolve,reject));
        if(version!==this.version)return;
        this.buffer=buffer;this.controller=null;
      }
      if(!this.wanted||version!==this.version||this.source)return;
      const source=this.context.createBufferSource();source.buffer=this.buffer;source.connect(this.context.destination);
      this.source=source;this.startedAt=this.context.currentTime;
      source.onended=()=>{if(this.source!==source)return;this.source=null;this.offset=0;this.wanted=false;source.disconnect();this.emit('ended');};
      source.start(0,Math.min(this.offset,this.buffer.duration));
    }
    pause(){this.wanted=false;if(!this.source)return;const source=this.source;this.source=null;this.offset=Math.min(this.buffer.duration,this.offset+this.context.currentTime-this.startedAt);source.stop();source.disconnect();}
  };
})();
