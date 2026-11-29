// Exécution : node --test tests/test_faceflow.cjs (aucun paquet npm nécessaire).
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function setup({failSnap=false, failPlay=false}={}) {
  let stopped=0, captures=0;
  const stream={getTracks:()=>[{stop:()=>stopped++}]};
  const video={videoWidth:640,videoHeight:480,play:async()=>{if(failPlay)throw Error('play failed')}};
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
    setTimeout:fn=>{fn();return 1},clearTimeout(){},setInterval(){},console});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/js/app.js'),'utf8'),context);
  // Toast ne joue aucun rôle dans le contrat caméra.
  context.toast=()=>{};
  return {context,box,hint,stats:()=>({stopped,captures})};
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
