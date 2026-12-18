SECTION = r"""<article class=wide id=speechPanel hidden><h2>Caller announcements</h2><p>Speech generated privately on your server. Spoken once, then your normal ringtone. Mute and phone presence still apply.</p><label>Voice<select id=speechVoice></select></label><button id=speechSample>Hear voice sample in browser</button><button id=speechCancel hidden>Cancel sample</button><p id=speechSavedVoice></p><small>Try voices without changing your calls. Save announcements to apply your choice.</small><label>Announcements<select id=speechEnabled><option value=yes>On</option><option value=no>Off</option></select></label><label>Announcement volume (0–75)<input id=speechVolume type=number min=0 max=75 value=45></label><label>Normal calls<input id=speechTemplate maxlength=160></label><label>Keziah<input id=speechPartner maxlength=160></label><small>Use {caller} and {route}. Route includes “through” when a group or queue is known.</small><label>Spoken names, one number = pronunciation per line<textarea id=speechNames rows=4 placeholder="223 = Tim Brown"></textarea></label><button id=speechSave>Save announcements</button><label>Preview caller<input id=speechCaller maxlength=80 value="Connectix"></label><label>Preview queue / group<input id=speechRoute maxlength=50 value="the IT queue"></label><button id=speechPrepare>Preview announcement in browser</button><button id=speechPlay disabled>Play preview on Waveshare</button><div id=speechAudio></div><p id=speechStatus></p><h3>Install more voices</h3><p>Download a voice from the Piper voice catalog. Your saved call voice stays the same until you choose a voice above and save.</p><label>Voice to install<select id=speechCatalog></select></label><button id=speechInstall>Install selected voice</button><progress id=speechInstallProgress max=100 hidden></progress><p id=speechInstallStatus role=status aria-live=polite></p></article>"""

SCRIPT = r"""
let speechLoaded=false,speechId='',speechUrl='',speechBusy=false,speechAbort=null,speechRun=0,speechVoiceSignature='',speechCatalogSignature='',speechInstallBusy=false,speechInstallationAvailable=false;
function speechControls(){
 for(const id of ['speechPrepare','speechSample','speechVoice'])$(id).disabled=speechBusy;
 $('speechCancel').hidden=!speechBusy;
}
function syncCallMedia(s){
 syncCallMediaOriginal(s);const a=s.announcements;if(!a)return;
 $('speechPanel').hidden=false;
 $('speechSavedVoice').textContent='Saved call voice: '+(a.voices?.find(v=>v.id===a.voice)?.name||a.voice);
 let signature=JSON.stringify(a.voices||[]);
 if(signature!==speechVoiceSignature){let selected=$('speechVoice').value;speechVoiceSignature=signature;$('speechVoice').replaceChildren();for(const voice of a.voices||[]){let o=node('option',voice.name);o.value=voice.id;$('speechVoice').append(o)}$('speechVoice').value=(a.voices||[]).some(v=>v.id===selected)?selected:a.voice}
 if(!speechLoaded){$('speechVoice').value=a.voice;$('speechEnabled').value=a.enabled?'yes':'no';$('speechVolume').value=a.volume;$('speechTemplate').value=a.template;$('speechPartner').value=a.partner_template;$('speechNames').value=Object.entries(a.pronunciations||{}).map(([k,v])=>k+' = '+v).join('\n');speechLoaded=true}
 let ready=s.devices?.waveshare?.settings?.announcement_cached||0;
 $('speechPlay').disabled=!speechId||s.devices?.waveshare?.settings?.announcement_preview!==speechId;
 $('speechStatus').textContent=(a.status==='ready'?'Piper ready':'Speech unavailable — normal ringtones still work')+' · '+a.cached+' saved announcements · '+ready+' cached on Waveshare';
 signature=JSON.stringify(a.voice_catalog||[]);
 if(signature!==speechCatalogSignature){let selected=$('speechCatalog').value;speechCatalogSignature=signature;$('speechCatalog').replaceChildren();for(const voice of a.voice_catalog||[]){let o=node('option',voice.name+(voice.installed?' — Installed':''));o.value=voice.id;o.dataset.installed=voice.installed?'yes':'no';$('speechCatalog').append(o)}if((a.voice_catalog||[]).some(v=>v.id===selected))$('speechCatalog').value=selected;else{let first=(a.voice_catalog||[]).find(v=>!v.installed);if(first)$('speechCatalog').value=first.id}}
 const job=a.voice_install||{};speechInstallBusy=['queued','downloading','validating','installing'].includes(job.stage);speechInstallationAvailable=!!a.installation_available;
 $('speechInstallProgress').hidden=!speechInstallBusy;
 if(job.total>0)$('speechInstallProgress').value=Math.min(100,100*(job.bytes||0)/job.total);else $('speechInstallProgress').removeAttribute('value');
 let name=(a.voice_catalog||[]).find(v=>v.id===job.voice)?.name||'';
 $('speechInstallStatus').textContent=!speechInstallationAvailable?'Voice installation storage is not configured.':job.stage==='installed'?name+' installed. Select it above to try a sample.':job.stage==='failed'?job.message:speechInstallBusy?name+' · '+job.stage+(job.stage==='downloading'?' · '+((job.bytes||0)/1048576).toFixed(1)+' MB'+(job.total?' / '+(job.total/1048576).toFixed(1)+' MB':''):''):'';
 syncSpeechInstallButton();speechControls();
}
function syncSpeechInstallButton(){let o=$('speechCatalog').selectedOptions[0];$('speechInstall').disabled=!speechInstallationAvailable||speechInstallBusy||!o||o.dataset.installed==='yes'}
$('speechCatalog').onchange=syncSpeechInstallButton;
$('speechInstall').onclick=async()=>{try{$('speechInstall').disabled=true;await mediaChange('voice_install',{voice:$('speechCatalog').value});await refresh()}catch(e){$('message').textContent=e.message;syncSpeechInstallButton()}};
$('speechSave').onclick=async()=>{try{let names={};for(const line of $('speechNames').value.split('\n')){if(!line.trim())continue;let at=line.indexOf('=');if(at<1)throw Error('Use number = spoken name');names[line.slice(0,at).trim()]=line.slice(at+1).trim()}await mediaChange('announcement_settings',{enabled:$('speechEnabled').value==='yes',voice:$('speechVoice').value,volume:Number($('speechVolume').value),template:$('speechTemplate').value,partner_template:$('speechPartner').value,pronunciations:names});$('message').textContent='Announcement settings saved';await refresh()}catch(e){$('message').textContent=e.message}};
function clearSpeechAudio(){let a=$('speechAudio').querySelector('audio');if(a)a.pause();$('speechAudio').replaceChildren();if(speechUrl)URL.revokeObjectURL(speechUrl);speechUrl='';speechId='';$('speechPlay').disabled=true}
$('speechVoice').onchange=()=>{speechRun++;clearSpeechAudio()};
$('speechCancel').onclick=()=>speechAbort?.abort();
async function previewSpeech(sample){
 if(speechBusy)return;
 const run=++speechRun;speechBusy=true;speechAbort=new AbortController();speechControls();
 const timeout=setTimeout(()=>speechAbort?.abort(),30000);
 try{
  clearSpeechAudio();$('message').textContent='Preparing selected voice…';
  const signal=speechAbort.signal;
  let result=await mediaChange('announcement_preview',{caller:sample?'Starfleet Command':$('speechCaller').value,route:sample?'':$('speechRoute').value,voice:$('speechVoice').value},signal);
  speechId=result.id;speechUrl=await mediaBlob('ringtonePreview='+speechId,signal);
  let a=document.createElement('audio');a.controls=true;a.preload='auto';a.src=speechUrl;a.setAttribute('aria-label','Voice sample');$('speechAudio').replaceChildren(a);
  $('message').textContent='Sample ready. You can replay it or choose another voice.';
  // Playback can remain pending in a background tab. It must never hold the controls locked.
  a.play().catch(()=>{if(run===speechRun)$('message').textContent='Sample ready — press Play below to listen.'});
  refresh().catch(()=>{});
 }catch(e){$('message').textContent=e.name==='AbortError'?'Sample cancelled or timed out. You can try again.':e.message}
 finally{clearTimeout(timeout);speechAbort=null;speechBusy=false;speechControls()}
}
$('speechPrepare').onclick=()=>previewSpeech(false);
$('speechSample').onclick=()=>previewSpeech(true);
$('speechPlay').onclick=()=>perform('device',{device:'waveshare',action:'ringtone_test',value:speechId});
"""

SECTION = SECTION.replace('</article>', '<h3>Prepare your contacts</h3><div><button id="speechWarm">Prepare team &amp; contact announcements</button><p id="speechWarmStatus"></p><small>Persistent broker cache. Waveshare keeps a smaller rolling flash cache.</small></div></article>')
SCRIPT += r"""
$('speechWarm').onclick=()=>perform('device',{device:'broker',action:'announcement_prewarm',value:{}});
const syncSpeechWarmOriginal=syncCallMedia;
syncCallMedia=function(s){syncSpeechWarmOriginal(s);const j=s.announcements?.pre_generation||{};$('speechWarmStatus').textContent='Announcement preparation: '+(j.stage||'idle')+' · '+(j.ready||0)+' / '+(j.total||0)+' ready'+(j.failed?' · '+j.failed+' failed':'')+(j.contacts_unavailable?' · 3CX contact read unavailable; retry preparation':'');$('speechWarm').disabled=['reading_contacts','generating'].includes(j.stage)};
"""
