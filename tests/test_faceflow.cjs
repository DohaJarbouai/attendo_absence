// Exécution : node --test tests/test_faceflow.cjs (aucun paquet npm nécessaire).
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function setup({failSnap=false, failPlay=false}={}) {
  let stopped=0, captures=0;
  const events=[];
  const stream={getTracks:()=>[{stop:()=>stopped++}]};
  const video={videoWidth:640,videoHeight:480,play:async()=>{if(failPlay)throw Error('play failed');events.push('camera')}};
  const hint={textContent:''}, bar={style:{}}, classes={add(){},remove(){}};
  const chips={classList:{contains:()=>true},children:[],set innerHTML(v){this.children=Array.from({length:(v.match(/<li>/g)||[]).length},()=>({}))}};
  const box={nextElementSibling:chips,classList:classes,querySelector:s=>({'video':video,'.hint':hint,'.bar i':bar}[s])};
  const theme={};
  const doc={body:{dataset:{page:'none'}},querySelector:s=>s==='#theme'?theme:null,
    createElement:tag=>tag==='canvas'?{
      getContext:()=>({drawImage(){}}),
      toDataURL:()=>{if(failSnap)throw Error('capture failed');return `frame-${++captures}`}
    }:{className:'',setAttribute(){},classList:classes},
  };
  doc.body.append=()=>{};
  const context=vm.createContext({document:doc,navigator:{mediaDevices:{getUserMedia:async()=>stream}},
    AbortController,setTimeout:(fn,delay)=>{if(delay<3000)fn();return 1},clearTimeout(){},setInterval(){},console});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/js/app.js'),'utf8'),context);
  // Toast ne joue aucun rôle dans le contrat caméra.
  context.toast=()=>{};
  return {context,box,hint,events,stats:()=>({stopped,captures})};
}

function bouton() {
  return Object.assign(new EventTarget(), {hidden:true, disabled:false, focus(){}});
}

async function attendreBouton(capture) {
  for(let i=0;i<20;i++){
    if(!capture.hidden&&!capture.disabled)return;
    await Promise.resolve();
  }
  assert.fail('le bouton de capture est indisponible');
}

test('captures two frames for each server action and stops camera',async()=>{
  const s=setup();
  const result=await s.context.faceFlow(s.box,['face','droite','gauche']);
  assert.equal(result.length,6);
  assert.equal(s.stats().captures,6);
  assert.equal(s.stats().stopped,1);
});

test('camera stops when capture fails',async()=>{
  const s=setup({failSnap:true});
  await assert.rejects(s.context.faceFlow(s.box,['face','gauche','droite']));
  assert.equal(s.stats().stopped,1);
});

test('camera stops when video cannot start',async()=>{
  const s=setup({failPlay:true});
  await assert.rejects(s.context.faceFlow(s.box,['face','gauche','droite']));
  assert.equal(s.stats().stopped,1);
});

test('guided capture waits for the user and creates the challenge after camera playback',async()=>{
  const s=setup(), capture=bouton(), annuler=bouton();
  const resultat=s.context.faceFlow(s.box,undefined,{capture,annuler,preparer:async()=>{
    s.events.push('defi');
    return {actions:['face','droite','gauche'],expire_dans:60};
  }});
  for(let pose=0;pose<3;pose++){
    await attendreBouton(capture);
    assert.equal(s.stats().captures,pose*2);
    capture.dispatchEvent(new Event('click'));
    await Promise.resolve();
  }
  assert.equal((await resultat).length,6);
  assert.deepEqual(s.events,['camera','defi']);
  assert.equal(s.stats().stopped,1);
});

test('cancelling a guided capture releases the camera without taking a photo',async()=>{
  const s=setup(), capture=bouton(), annuler=bouton();
  const resultat=s.context.faceFlow(s.box,undefined,{capture,annuler});
  await attendreBouton(capture);
  annuler.dispatchEvent(new Event('click'));
  await assert.rejects(resultat,/annulée/);
  assert.deepEqual(s.stats(),{captures:0,stopped:1});
  assert.equal(capture.hidden,true);
});
