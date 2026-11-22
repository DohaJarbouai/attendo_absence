/* Attendo – JS commun. DEMO=true : si l'API Flask n'existe pas encore, les réponses sont simulées. */
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
function toast(m,k){let t=$('#toast');if(!t){t=document.createElement('div');t.id='toast';t.setAttribute('role','status');document.body.append(t)}t.textContent=m;t.className='show '+(k||'');clearTimeout(t.h);t.h=setTimeout(()=>t.className='',3200)}
$('#theme').onclick=()=>{const d=document.documentElement,n=(d.dataset.theme||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'))=='dark'?'light':'dark';d.dataset.theme=n;try{localStorage.th=n}catch(e){}};
const DEMO=false, sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function api(url,body){try{const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await r.json().catch(()=>({}));return DEMO&&!r.ok&&!j.erreur?{ok:true,demo:true}:{...j,ok:r.ok}}catch(e){return DEMO?{ok:true,demo:true}:{ok:false,erreur:'Serveur injoignable.'}}}

/* QR qui se renouvelle toutes les 10 s. En production : GET /api/seances/<id>/qr renvoie un jeton signé à usage unique. */
function liveQR(seed){const box=$('#qr'),ring=box.closest('.ring'),lab=$('#qrt');let t0=0;
 const mk=()=>{t0=Date.now();box.innerHTML='';new QRCode(box,{text:`ATT-${seed}-${t0.toString(36)}-${Math.random().toString(36).slice(2,8)}`,width:200,height:200})};
 mk();return setInterval(()=>{const l=10-(Date.now()-t0)/1000;if(l<=0)return mk();ring.style.setProperty('--p',l/10);lab.textContent=Math.ceil(l)+' s'},100)}

/* Caméra et parcours de reconnaissance du visage (4 consignes, 1 image par consigne) */
async function cam(v,mode){const s=await navigator.mediaDevices.getUserMedia({video:{facingMode:mode||'user'},audio:false});v.srcObject=s;await v.play();return s}
const stopCam=s=>s&&s.getTracks().forEach(t=>t.stop());
function snap(v){const c=document.createElement('canvas');c.width=320;c.height=Math.round(320*v.videoHeight/v.videoWidth)||240;c.getContext('2d').drawImage(v,0,0,c.width,c.height);return c.toDataURL('image/jpeg',.7)}
async function faceFlow(box){const v=$('video',box),hint=$('.hint',box),bar=$('.bar i',box),frames=[];let s;
 let ch=box.nextElementSibling;if(!ch||!ch.classList.contains('chips')){ch=document.createElement('ul');ch.className='chips';box.after(ch)}
 const lab=['Face caméra','Clignement','Tête à gauche','Tête à droite'],say=['Regardez la caméra','Clignez des yeux','Tournez la tête à gauche','Tournez la tête à droite'];
 ch.innerHTML=lab.map(t=>`<li>${t}</li>`).join('');box.classList.remove('ok');
 try{s=await cam(v)}catch(e){hint.textContent='Caméra inaccessible : autorisez-la dans votre navigateur.';throw e}
 box.classList.add('live');
 for(let i=0;i<4;i++){ch.children[i].className='now';hint.textContent=say[i];bar.style.width=(i/4*100)+'%';await sleep(2200);frames.push(snap(v));ch.children[i].className='done';navigator.vibrate&&navigator.vibrate(30)}
 bar.style.width='100%';stopCam(s);box.classList.remove('live');box.classList.add('ok');hint.textContent='Visage capturé';toast('Visage capturé','ok');return frames}

const pages={
home(){liveQR('demo')},

login(){},

register(){const f=$('#regf'),e1=$('#e1'),e2=$('#e2');let frames=null;
 f.password.oninput=()=>{const p=f.password.value,s=[p.length>=8,/[A-Z]/.test(p),/\d/.test(p),/[^\w]/.test(p)].filter(Boolean).length,m=$('.meter b');m.style.width=s*25+'%';m.style.background=s<3?'var(--sun)':'var(--teal)'};
 const go=n=>{$('#s1').hidden=n!=1;$('#s2').hidden=n!=2;$('#stepn').textContent=n;$('#stept').textContent=n==1?'vos informations':'enregistrement du visage'};
 $('#next').onclick=()=>{const d=new FormData(f);e1.textContent='';
  if(!f.checkValidity()){e1.textContent='Remplissez tous les champs avec des valeurs valides (mot de passe : 8 caractères minimum).';return}
  if(d.get('password')!==d.get('password2')){e1.textContent='Les deux mots de passe sont différents.';return}go(2)};
 $('#back').onclick=()=>go(1);
 $('#scanface').onclick=async()=>{e2.textContent='';if(!$('#consent').checked){e2.textContent='Cochez le consentement pour continuer.';return}
  $('#scanface').disabled=true;try{frames=await faceFlow($('#face'));$('#scanface').hidden=true;$('#send').hidden=false}catch(x){e2.textContent='Impossible de scanner le visage. Réessayez.'}$('#scanface').disabled=false};
 f.onsubmit=async ev=>{ev.preventDefault();if(!frames)return;const body=Object.fromEntries(new FormData(f));delete body.password2;body.visage=frames;
  const r=await api('/api/etudiants/inscription',body);if(r.ok)location.href='/connexion';else e2.textContent=r.erreur||"Inscription impossible."}},

student(){const fin=+$('#sess').dataset.fin*1000;
 setInterval(()=>{const l=Math.max(0,Math.floor((fin-Date.now())/1000));$('#sess').textContent=`${Math.floor(l/3600)}:${String(Math.floor(l%3600/60)).padStart(2,'0')}:${String(l%60).padStart(2,'0')}`;if(!l){sessionStorage.clear();location.href='/connexion'}},1000);
 const show=id=>['st-face','st-scan','st-done'].forEach(x=>$('#'+x).hidden=x!=id);
 const done=(ok,t,m)=>{const c=$('#st-done');c.className='card res '+(ok?'good':'bad');$('#rt').textContent=(ok?'✓ ':'! ')+t;if(ok)toast('Présence enregistrée','ok');$('#rm').textContent=m;show('st-done')};
 let busy=false;const send=async tok=>{if(busy)return;busy=true;const r=await api('/api/presence',{jeton_qr:tok});
  if(r.ok)done(true,'Présence enregistrée','Enregistrée à '+new Date().toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'})+'. Vous pouvez fermer cette page.');else done(false,'Présence non enregistrée',r.erreur||'Réessayez.')};
 $('#vstart').onclick=async()=>{$('#e2').textContent='';$('#vstart').disabled=true;
  try{const fr=await faceFlow($('#face'));const r=await api('/api/visage/verification',{images:fr});
   if(!r.ok)return done(false,'Visage non reconnu',r.erreur||'Le scan est bloqué. Réessayez.');
   show('st-scan');const v=$('#st-scan video'),c=document.createElement('canvas'),x=c.getContext('2d');await cam(v,'environment').catch(()=>cam(v));
   (function loop(){if(busy)return;if(v.videoWidth){c.width=v.videoWidth;c.height=v.videoHeight;x.drawImage(v,0,0);const q=jsQR(x.getImageData(0,0,c.width,c.height).data,c.width,c.height);if(q&&q.data){stopCam(v.srcObject);return send(q.data)}}requestAnimationFrame(loop)})()
  }catch(e){$('#e2').textContent='Vérification impossible. Vérifiez l\u2019accès à la caméra.'}$('#vstart').disabled=false};
 $('#manual').onsubmit=e=>{e.preventDefault();const v=e.target.tok.value.trim();if(v)send(v)}},

teacher(){let timer,poll,tot=0;
 $('#seanceF').onsubmit=async e=>{e.preventDefault();const f=e.target,fl=$$('[name=f]:checked',f);$('#e1').textContent='';
  if(!fl.length||fl.length>2){$('#e1').textContent='Choisissez une ou deux filières.';return}
  if(f.fin.value<=f.debut.value){$('#e1').textContent='L\u2019heure de fin doit suivre l\u2019heure de début.';return}
  const r=await api('/api/seances',{filieres:fl.map(i=>i.value),date:f.date.value,debut:f.debut.value,fin:f.fin.value});
  if(!r.ok){$('#e1').textContent='Création impossible. Réessayez.';return}
  tot=fl.reduce((a,i)=>a+ +i.dataset.n,0);$('#tot').textContent=tot;$('#pres').textContent=0;
  $('#lt').textContent=`${fl.map(i=>i.value).join(' + ')} · ${f.debut.value}–${f.fin.value}`;
  $('#empty').hidden=true;$('#liveon').hidden=false;$('#abs').hidden=true;$('#endS').hidden=false;clearInterval(timer);timer=liveQR(Date.now());$('#feed').innerHTML='';$('#pb').style.width=0;
  const N=['Amina E.','Youssef T.','Salma O.','Karim B.','Hajar M.','Omar L.','Nour A.','Ilyas R.','Meryem K.','Zineb S.'];
  poll=setInterval(()=>{const p=$('#pres'),k=Math.min(tot-p.textContent,1+Math.floor(Math.random()*3));for(let i=0;i<k;i++){const li=document.createElement('li');li.innerHTML=`<b>${N[Math.random()*N.length|0]}</b><span>${new Date().toLocaleTimeString('fr-FR')}</span>`;$('#feed').prepend(li);if($('#feed').children.length>6)$('#feed').lastChild.remove()}p.textContent=+p.textContent+k;$('#pb').style.width=p.textContent/tot*100+'%'},1500);toast('Séance lancée : le QR est affiché','ok')};
 $('#fs').onclick=()=>$('.qrbig').requestFullscreen&&$('.qrbig').requestFullscreen();
 $('#endS').onclick=()=>{clearInterval(timer);clearInterval(poll);const n=tot-$('#pres').textContent;$('#endS').hidden=true;$('#abs').hidden=false;
  $('#abl').innerHTML=n?Array.from({length:Math.min(n,12)},(_,i)=>`<li>Étudiant ${i+1}</li>`).join('')+(n>12?`<li>… et ${n-12} autres</li>`:''):'<li>Aucun absent</li>';$('#qr').innerHTML='<p class="muted">Séance terminée</p>'};
 $('#seuilF').onsubmit=async e=>{e.preventDefault();const r=await api('/api/seuil',{heures:+$('#seuil').value});$('#ok').textContent=r.ok?'Seuil enregistré':'';setTimeout(()=>$('#ok').textContent='',2500)}},

admin(){const U=[['Amina El Idrissi','amina@ecole.ma','Étudiant','GL1'],['Youssef Tazi','youssef@ecole.ma','Étudiant','GL1'],['Salma Ouazzani','salma@ecole.ma','Étudiant','RT1'],['Pr. Benali','benali@ecole.ma','Enseignant','']];
 const F=[['GL1','Génie logiciel 1'],['GL2','Génie logiciel 2'],['RT1','Réseaux et télécoms 1']];
 const H=[['10/11/2026','Génie logiciel','Youssef Tazi','GL1','Absent'],['10/11/2026','Génie logiciel','Amina El Idrissi','GL1','Présent'],['09/11/2026','Réseaux','Salma Ouazzani','RT1','Absent'],['09/11/2026','Réseaux','Karim Bouzid','RT1','Présent']];
 const S=[['GL1',8],['GL2',5],['RT1',12]];
 $$('[data-tab]').forEach(b=>b.onclick=()=>{$$('.tab').forEach(t=>t.hidden=t.id!=b.dataset.tab);$$('[data-tab]').forEach(x=>x.classList.toggle('on',x==b))});
 const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
 const rU=()=>$('#ub').innerHTML=U.map((u,i)=>`<tr>${u.map(c=>`<td>${esc(c)}</td>`).join('')}<td><button data-u="${i}">Supprimer</button></td></tr>`).join('');
 const rF=()=>{$('#fb').innerHTML=F.map((f,i)=>`<tr><td>${esc(f[0])}</td><td>${esc(f[1])}</td><td><button data-f="${i}">Supprimer</button></td></tr>`).join('');$('#hf').innerHTML='<option value="">Toutes les filières</option>'+F.map(f=>`<option>${esc(f[0])}</option>`).join('')};
 const rH=()=>{const q=$('#hq').value.toLowerCase(),f=$('#hf').value;$('#hb').innerHTML=H.filter(h=>h[2].toLowerCase().includes(q)&&(!f||h[3]==f)).map(h=>`<tr>${h.map((c,i)=>i==4?`<td><span class="tag ${c=='Absent'?'abs':''}">${c}</span></td>`:`<td>${esc(c)}</td>`).join('')}</tr>`).join('')||'<tr><td colspan="5">Aucun résultat pour ces filtres.</td></tr>'};
 $('#sb').innerHTML=S.map(s=>`<div class="sbar"><span>${s[0]}</span><div><i style="width:${s[1]*5}%"></i></div><b>${s[1]} %</b></div>`).join('');
 $('#addU').onclick=()=>$('#uf').hidden=!$('#uf').hidden;
 $('#uf').onsubmit=e=>{e.preventDefault();const d=new FormData(e.target);U.push([d.get('n'),d.get('e'),d.get('r'),d.get('f')]);e.target.reset();rU();toast('Compte créé','ok')};
 $('#ff').onsubmit=e=>{e.preventDefault();const n=e.target.n.value.trim();F.push([n.split(' ').map(w=>w[0]).join('').toUpperCase()+(F.length+1),n]);e.target.reset();rF();rH();toast('Filière ajoutée','ok')};
 $('#ub').onclick=e=>{if(e.target.dataset.u){U.splice(e.target.dataset.u,1);rU()}};$('#fb').onclick=e=>{if(e.target.dataset.f){F.splice(e.target.dataset.f,1);rF()}};
 const K=[['Étudiants inscrits',165],['Séances ce mois',38],['Taux d\'absence moyen','8,3 %'],['Alertes de seuil',4]];
 $('#kpis').innerHTML=K.map(k=>`<div><b>${k[1]}</b>${k[0]}</div>`).join('');
 $('#csv').onclick=()=>{const r=[['Date','Séance','Étudiant','Filière','Statut'],...H],b=new Blob(['\ufeff'+r.map(x=>x.map(c=>`"${c}"`).join(';')).join('\n')],{type:'text/csv'}),a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='historique-absences.csv';a.click();toast('Export téléchargé','ok')};
 const W=[9,7,11,8,6,10,8],P=W.map((v,i)=>`${i*60+20},${110-v*7}`).join(' ');
 $('#t-stat').insertAdjacentHTML('beforeend',`<h3>Évolution hebdomadaire (%)</h3><svg viewBox="0 0 400 130" class="trend" role="img" aria-label="Évolution hebdomadaire du taux d'absence"><polyline points="${P}" fill="none" stroke="var(--teal)" stroke-width="3" stroke-linejoin="round"/>${W.map((v,i)=>`<circle cx="${i*60+20}" cy="${110-v*7}" r="4" fill="var(--sun)"/><text x="${i*60+20}" y="${98-v*7}" text-anchor="middle" font-size="11" fill="var(--mut)">${v}</text>`).join('')}</svg>`);
 $('#hq').oninput=rH;$('#hf').onchange=rH;rU();rF();rH()}};
(pages[document.body.dataset.page]||(()=>{}))();
