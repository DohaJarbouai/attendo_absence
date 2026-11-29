const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function setup() {
  const requests=[];
  const elements=Object.fromEntries(['theme','e1','e2','s1','s2','stepn','stept','next','back','scanface','consent','face','send']
    .map(k=>['#'+k,{checked:false,textContent:'',hidden:false,focus(){}}]));
  const form={password:{},checkValidity:()=>true};
  elements['#regf']=form;
  const fields={prenom:'Amina',nom:'Test',matricule:'GL-0001',email:'test@test.ma',password:'MotDePasse1',password2:'MotDePasse1',filiere:'IL1'};
  const context=vm.createContext({
    document:{body:{dataset:{page:'none'}},querySelector:s=>elements[s]},
    FormData:class { [Symbol.iterator](){return Object.entries(fields)[Symbol.iterator]()} },
    fetch:async(url,options)=>{requests.push(JSON.parse(options.body));return {ok:true,status:201,json:async()=>({ok:true})}},
    location:{href:''},setTimeout,clearTimeout,console
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/js/app.js'),'utf8'),context);
  context.faceFlow=async()=>['frame1','frame2','frame3','frame4'];
  vm.runInContext('pages.register()',context);
  return {elements,form,requests};
}

test('registration sends explicit boolean consent when checkbox is checked',async()=>{
  const s=setup();s.elements['#consent'].checked=true;
  await s.elements['#scanface'].onclick();
  await s.form.onsubmit({preventDefault(){}});
  assert.equal(s.requests.length,1);
  assert.equal(s.requests[0].consentement,true);
});

test('unchecking consent after capture prevents submission of facial data',async()=>{
  const s=setup();s.elements['#consent'].checked=true;
  await s.elements['#scanface'].onclick();
  s.elements['#consent'].checked=false;
  await s.form.onsubmit({preventDefault(){}});
  assert.equal(s.requests.length,0);
  assert.match(s.elements['#e2'].textContent,/consentement/i);
});
