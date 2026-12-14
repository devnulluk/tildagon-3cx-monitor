// Run with node tests/voice_sample_ui_test.cjs. Exercises production UI code.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../bridge/bridge/speech_page.py'),'utf8').split('SCRIPT = r"""')[1].split('"""')[0];
const elements=new Map(),revoked=[];let calls=0,mode='ok';
function $(id){if(!elements.has(id))elements.set(id,{value:id==='speechVoice'?'majel':'Example',disabled:false,hidden:false,textContent:'',children:[],querySelector(){return this.children[0]||null},replaceChildren(...v){this.children=v}});return elements.get(id)}
const context=vm.createContext({$,setTimeout,clearTimeout,AbortController,URL:{revokeObjectURL:u=>revoked.push(u)},
 document:{createElement(){return {pause(){this.paused=true},setAttribute(){},play(){return new Promise(()=>{})}}}},
 async mediaChange(action,value,signal){calls++;assert.ok(signal);if(mode==='fail')throw Error('Network failed');if(mode==='cancel')return new Promise((ok,no)=>signal.addEventListener('abort',()=>{const e=Error();e.name='AbortError';no(e)}));return {id:String(calls)}},
 async mediaBlob(query,signal){assert.ok(signal);return 'blob:'+calls},
 // A slow status refresh must not lock sample controls either.
 refresh:()=>new Promise(()=>{}),perform(){},syncCallMediaOriginal(){},node(){}});
vm.runInContext(source,context);
async function bounded(p){return Promise.race([p,new Promise((_,no)=>setTimeout(()=>no(Error('Sample controls stuck waiting for playback')),100))])}
(async()=>{
 await bounded(context.previewSpeech(true));assert.equal($('speechSample').disabled,false);assert.equal($('speechVoice').disabled,false);
 $('speechVoice').value='jarvis';$('speechVoice').onchange();await bounded(context.previewSpeech(true));assert.equal(calls,2);assert.ok(revoked.includes('blob:1'));
 mode='fail';await bounded(context.previewSpeech(true));assert.equal($('speechSample').disabled,false);assert.match($('message').textContent,/Network failed/);
 mode='cancel';const pending=context.previewSpeech(true);$('speechCancel').onclick();await bounded(pending);assert.equal($('speechSample').disabled,false);assert.match($('message').textContent,/cancelled/);
 mode='ok';await bounded(context.previewSpeech(true));assert.equal($('speechSample').disabled,false);
 console.log('Sample UI: repeated playback, pending play/refresh, failure recovery and cancellation passed');
})().catch(e=>{console.error(e);process.exitCode=1});
