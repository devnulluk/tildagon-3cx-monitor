"""Mission Control partner editor. Values are inserted with DOM properties only."""
SECTION = r'''<article class=wide id=partnerPanel><div class=eyebrow>YOUR FAVOURITE PERSON</div><h2 id=partnerHeading>Partner speed dial &amp; call effects</h2><p>Keep the crowned D speed dial and choose what happens when these incoming numbers match. Saving does not place a call or play a sound.</p><form id=partnerForm><div class=grid>
<label>First name<input id=partnerName required maxlength=40 autocomplete=off></label>
<label>Surname<input id=partnerSurname maxlength=60 autocomplete=off></label>
<label>Speed-dial number<input id=partnerDial type=tel required maxlength=40 autocomplete=off><small>The Spaceagon D button calls this number.</small></label>
<label>Incoming numbers<textarea id=partnerNumbers rows=3 maxlength=400></textarea><small>Up to eight full numbers, one per line. These control incoming matching independently of the speed dial.</small></label>
<label>Screen animation<select id=partnerAnimation><option value=bunny>Waving bunny</option><option value=hearts>Gentle hearts</option><option value=standard>Standard caller display</option></select></label>
<label>Matrix display<select id=partnerMatrix><option value=heart>Heart</option><option value=name>Caller name / call timer</option><option value=off>Off during this call</option></select></label>
<label>LED effect<select id=partnerLedMode><option value=normal>Normal call / priority effect</option><option value=pulse>Gentle pulse (2.4 seconds)</option><option value=steady>Steady colour</option></select></label>
<label>Custom LED colour<input id=partnerLedColour type=color value="#ff008c" style="width:90px;height:48px"></label>
<label>Custom LED brightness (%)<input id=partnerLedBrightness type=number min=0 max=100 value=100 required><small>Applies to the ring and EEH for custom incoming effects. Normal mode uses existing settings.</small></label>
<label>Waveshare ringtone<select id=partnerRingtone><option value=partner>Partner melody</option><option value=priority>Priority tone</option><option value=direct>Normal direct-call tone</option><option value=silent>Silent</option></select></label>
<label>Ringtone volume (%)<input id=partnerVolume type=number min=-1 max=75 value=-1 required><small>-1 follows the existing normal/priority volume. Presence and mute still apply.</small></label>
<label><span><input id=partnerPriority type=checkbox style="width:auto"> Treat these numbers as priority callers</span></label>
</div><button class=primary id=partnerSave>Save partner settings</button><button type=button id=partnerReload>Reload saved settings</button></form><p id=partnerDelivery role=status>Waiting for saved preferences…</p></article>'''

SCRIPT = r'''
let partnerRevision=null,partnerDirty=false;
const partnerFields={name:'partnerName',surname:'partnerSurname',dial_number:'partnerDial',animation:'partnerAnimation',matrix:'partnerMatrix',led_mode:'partnerLedMode',led_colour:'partnerLedColour',led_brightness:'partnerLedBrightness',ringtone:'partnerRingtone',volume:'partnerVolume'};
function syncPartner(s){
 const p=s.partner_settings;$('partnerPanel').classList.toggle('hidden',!p);if(!p)return;
 const v=p.settings;$('partnerHeading').textContent=v.name+'’s speed dial & call effects';
 const labels={applied:'applied',pending:'waiting to apply',offline:'waiting for device',update_required:'firmware update required'};
 $('partnerDelivery').textContent='Saved revision '+v.revision+' · Spaceagon: '+(labels[p.delivery.spaceagon]||'waiting')+' · Waveshare: '+(labels[p.delivery.waveshare]||'waiting')+(partnerDirty&&partnerRevision!==v.revision?' · Changed in another tab; reload before saving.':'');
 if(partnerDirty||(partnerRevision!==null&&$('partnerForm').contains(document.activeElement)))return;
 if(partnerRevision!==v.revision){for(const [field,id] of Object.entries(partnerFields))$(id).value=v[field];$('partnerNumbers').value=v.incoming_numbers.join('\n');$('partnerPriority').checked=v.priority;partnerRevision=v.revision}
}
$('partnerForm').oninput=()=>{partnerDirty=true};$('partnerForm').onchange=()=>{partnerDirty=true};
$('partnerReload').onclick=async()=>{partnerDirty=false;partnerRevision=null;await refresh();syncPartner(state)};
$('partnerForm').onsubmit=async e=>{
 e.preventDefault();if(partnerRevision===null)return;
 const value={revision:partnerRevision};for(const [field,id] of Object.entries(partnerFields))value[field]=$(id).value;
 value.led_brightness=Number(value.led_brightness);value.volume=Number(value.volume);value.priority=$('partnerPriority').checked;
 value.incoming_numbers=$('partnerNumbers').value.split(/[\n,]+/).map(s=>s.trim()).filter(Boolean);
 $('partnerSave').disabled=true;
 try{await api('device',{device:'broker',action:'partner_settings',value});partnerDirty=false;partnerRevision=null;await refresh();message('Saved on the broker. Device confirmation appears in the partner panel.')}catch(error){message(error.message,true)}finally{$('partnerSave').disabled=false}
};
'''
