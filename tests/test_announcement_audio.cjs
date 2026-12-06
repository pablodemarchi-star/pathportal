const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const contexts=[];let audioRoute='auto';
class Context{
 constructor(){assert.equal(audioRoute,'playback','Choose the media route before creating the iPhone audio context');this.state='suspended';this.sampleRate=48000;this.currentTime=0;this.destination={};this.sources=[];contexts.push(this);}
 resume(){this.state='running';this.resumes=(this.resumes||0)+1;return Promise.resolve();}
 createBuffer(){return{duration:0};}
 createBufferSource(){const source={connect(){},disconnect(){},start(when,offset){this.started=true;this.offset=offset||0;},stop(){this.stopped=true;this.onended?.();}};this.sources.push(source);return source;}
 decodeAudioData(bytes,resolve){resolve({duration:90});}
}
const audioSession={get type(){return audioRoute;},set type(value){audioRoute=value;}};
const window={webkitAudioContext:Context,navigator:{userAgent:'Mozilla/5.0 (iPhone)',audioSession}};let requests=0,hold;
const fetch=async()=>{requests++;if(hold)await hold;return{ok:true,arrayBuffer:async()=>new ArrayBuffer(4)};};
vm.runInNewContext(fs.readFileSync('app/static/js/announcement_audio.js','utf8'),{window,fetch,AbortController});
(async()=>{
 const audio=new window.PathAnnouncementAudio();assert.equal(contexts.length,0);const unlocked=audio.unlock();assert.equal(audioRoute,'playback');assert.equal(contexts[0].resumes,1);assert(contexts[0].sources[0].started);await unlocked;
 let ended=0;audio.addEventListener('ended',()=>ended++);audio.src='/audio';audioRoute='ambient';await audio.play();assert.equal(audioRoute,'playback');assert(audio.isPlaying);assert.equal(requests,1);contexts[0].currentTime=12;audio.pause();assert(!audio.isPlaying);assert.equal(ended,0);assert.equal(audio.offset,12);await audio.play();assert.equal(audio.source.offset,12);assert.equal(requests,1);audio.source.onended();assert.equal(ended,1);assert(!audio.isPlaying);
 let release;hold=new Promise(resolve=>release=resolve);audio.src='/second';const pending=audio.play();audio.pause();release();await pending;assert(!audio.isPlaying);hold=null;await audio.play();assert(audio.isPlaying);audio.removeAttribute('src');assert(!audio.isPlaying);assert.equal(audio.src,'');assert.equal(ended,1);
 audio.context.state='suspended';await assert.rejects(audio.play(),/enable audio/);
 const legacyPhone={webkitAudioContext:Context,navigator:{userAgent:'Mozilla/5.0 (iPhone)'}};vm.runInNewContext(fs.readFileSync('app/static/js/announcement_audio.js','utf8'),{window:legacyPhone});assert.equal(legacyPhone.PathAnnouncementAudio,undefined,'Use native media playback on old iPhones without Audio Session support');
 const legacyIPad={webkitAudioContext:Context,navigator:{platform:'MacIntel',maxTouchPoints:5}};vm.runInNewContext(fs.readFileSync('app/static/js/announcement_audio.js','utf8'),{window:legacyIPad});assert.equal(legacyIPad.PathAnnouncementAudio,undefined);
 const desktop={AudioContext:Context,navigator:{userAgent:'Desktop Chrome'}};vm.runInNewContext(fs.readFileSync('app/static/js/announcement_audio.js','utf8'),{window:desktop});assert(desktop.PathAnnouncementAudio,'Keep Web Audio support on desktop browsers without Audio Session');
 const denied={webkitAudioContext:Context,navigator:{userAgent:'iPhone',audioSession:{get type(){return 'ambient';},set type(value){}}}};vm.runInNewContext(fs.readFileSync('app/static/js/announcement_audio.js','utf8'),{window:denied});await assert.rejects(new denied.PathAnnouncementAudio().unlock(),/media audio playback/);
 console.log('Mobile audio: tap-based AudioContext unlock, remote buffer playback, pause/resume offsets, download cancellation and natural completion passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
