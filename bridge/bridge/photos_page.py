SECTION = '''<article class=wide id=photoFramePanel><div class=eyebrow>YOUR LITTLE PHOTO FRAME</div><h2>Photos on Waveshare</h2>
<p>Up to 24 photos, stored privately in your broker. Photos join the idle rotation; calls, alerts and away mode take precedence.</p>
<form id=photoUpload><label>Choose photographs<input id=photoFiles type=file accept="image/jpeg,image/png,image/webp" multiple required></label>
<label>Display style<select id=photoMode><option value=fill>Fill the round screen (centre crop)</option><option value=fit>Fit the whole photograph</option></select></label>
<button class=primary id=photoUploadButton>Upload photographs</button></form><p id=photoProgress></p>
<button id=photoToggle type=button>Pause photo rotation</button><small id=photoCount></small>
<p id=photoDelivery></p><div id=photoLibrary style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:14px;margin-top:18px"></div></article>'''

SCRIPT = r'''
let photoSignature='',photoUrls=[];
async function syncPhotos(s){
 const model=s.photo_frame;if(!model)return;
 $('photoToggle').textContent=model.enabled?'Pause photo rotation':'Resume photo rotation';
 $('photoCount').textContent=' '+model.photos.length+' / '+model.maximum+' photos';
 const ws=s.devices?.waveshare,actual=ws?.settings||{},shown=model.photos.find(p=>p.id.startsWith(actual.photo_shown||'!'));
 $('photoDelivery').textContent=!ws?.online?'Waiting for Waveshare':actual.presence_enabled&&!actual.phone_nearby?'Away — photos hidden':shown?'Last displayed: '+shown.name:model.photos.length?'Waiting for the first photo rotation':'Ready for your photos';
 const sig=JSON.stringify(model.photos);if(sig===photoSignature)return;photoSignature=sig;
 for(const url of photoUrls)URL.revokeObjectURL(url);photoUrls=[];$('photoLibrary').replaceChildren();
 for(const p of model.photos){
  const card=node('div',''),image=document.createElement('img');image.alt=p.name;image.width=140;image.height=140;image.style.cssText='width:140px;height:140px;object-fit:contain;border-radius:50%;background:#000';
  card.append(image,node('p',p.name),node('small',p.mode==='fit'?'Fit whole photo':'Fill screen'));
  const remove=node('button','Remove');remove.type='button';remove.onclick=()=>{if(confirm('Remove '+p.name+' from the photo frame?'))device('broker','photo_remove',p.id)};card.append(remove);$('photoLibrary').append(card);
  try{const r=await fetch('/admin/api/state?photoPreview='+encodeURIComponent(p.id),{headers:{Authorization:'Bearer '+token,'X-Spaceport-Admin':'1'}});if(r.ok&&sig===photoSignature){const url=URL.createObjectURL(await r.blob());photoUrls.push(url);image.src=url}}catch(e){image.alt='Preview unavailable'}
 }
}
$('photoToggle').onclick=()=>device('broker','photo_enabled',!state.photo_frame.enabled);
$('photoUpload').onsubmit=async e=>{
 e.preventDefault();const files=Array.from($('photoFiles').files);if(!files.length)return;
 $('photoUploadButton').disabled=true;
 try{
  if(files.length+(state.photo_frame?.photos.length||0)>24)throw Error('The photo frame holds up to 24 photographs.');
  for(let i=0;i<files.length;i++){
   const file=files[i];if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>20*1024*1024)throw Error('Choose JPEG, PNG or WebP photographs under 20 MB.');
   $('photoProgress').textContent='Preparing '+(i+1)+' of '+files.length+'…';
   const bitmap=await createImageBitmap(file,{imageOrientation:'from-image'}),canvas=document.createElement('canvas');
   const ratio=Math.min(1,1440/Math.max(bitmap.width,bitmap.height));canvas.width=Math.max(1,Math.round(bitmap.width*ratio));canvas.height=Math.max(1,Math.round(bitmap.height*ratio));
   const ctx=canvas.getContext('2d');ctx.fillStyle='#000';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();
   const encoded=canvas.toDataURL('image/jpeg',.88).split(',')[1];
   await api('device',{device:'broker',action:'photo_upload',value:{name:file.name.replace(/\.[^.]+$/,'').slice(0,80)||'Photograph',mode:$('photoMode').value,image:encoded}});
  }
  $('photoFiles').value='';$('photoProgress').textContent='Saved. Photos will join Waveshare’s next idle rotations.';await refresh();
 }catch(error){$('photoProgress').textContent=error.message}
 finally{$('photoUploadButton').disabled=false}
};
'''
