/* Attendo – JS commun. DEMO=true : si l'API Flask n'existe pas encore, les réponses sont simulées. */
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
function toast(m,k){let t=$('#toast');if(!t){t=document.createElement('div');t.id='toast';t.setAttribute('role','status');document.body.append(t)}t.textContent=m;t.className='show '+(k||'');clearTimeout(t.h);t.h=setTimeout(()=>t.className='',3200)}
$('#theme').onclick=()=>{const d=document.documentElement,n=(d.dataset.theme||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'))=='dark'?'light':'dark';d.dataset.theme=n;try{localStorage.th=n}catch(e){}};
const DEMO=false, sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function api(url,body,method){try{const m=method||'POST',o={method:m,headers:{'Content-Type':'application/json'}};if(body!==undefined&&m!='GET'&&m!='DELETE')o.body=JSON.stringify(body);const r=await fetch(url,o);const j=await r.json().catch(()=>({}));return DEMO&&!r.ok&&!j.erreur?{ok:true,demo:true}:{...j,ok:r.ok,status:r.status}}catch(e){return DEMO?{ok:true,demo:true}:{ok:false,erreur:'Serveur injoignable.'}}}

/* QR qui se renouvelle toutes les 10 s. En production : GET /api/seances/<id>/qr renvoie un jeton signé à usage unique. */
function liveQR(seed){const box=$('#qr'),ring=box.closest('.ring'),lab=$('#qrt');let t0=0;
 const mk=()=>{t0=Date.now();box.innerHTML='';new QRCode(box,{text:`ATT-${seed}-${t0.toString(36)}-${Math.random().toString(36).slice(2,8)}`,width:200,height:200})};
 mk();return setInterval(()=>{const l=10-(Date.now()-t0)/1000;if(l<=0)return mk();ring.style.setProperty('--p',l/10);lab.textContent=Math.ceil(l)+' s'},100)}

/* Captures en mémoire : deux images par pose, dans l'ordre du défi serveur. */
async function cam(v,mode){const s=await navigator.mediaDevices.getUserMedia({video:{facingMode:mode||'user'},audio:false});v.srcObject=s;try{await v.play();return s}catch(e){stopCam(s);v.srcObject=null;throw e}}
const stopCam=s=>s&&s.getTracks().forEach(t=>t.stop());
function snap(v){const c=document.createElement('canvas');c.width=320;c.height=Math.round(320*v.videoHeight/v.videoWidth)||240;c.getContext('2d').drawImage(v,0,0,c.width,c.height);return c.toDataURL('image/jpeg',.7)}
async function faceFlow(box,actions=['face','gauche','droite']){const v=$('video',box),hint=$('.hint',box),bar=$('.bar i',box),frames=[];let s;
 let ch=box.nextElementSibling;if(!ch||!ch.classList.contains('chips')){ch=document.createElement('ul');ch.className='chips';box.after(ch)}
 const lab={face:'Face caméra',gauche:'Tête à gauche',droite:'Tête à droite'},say={face:'Regardez la caméra et gardez la tête droite',gauche:'Tournez doucement vers votre épaule gauche, puis maintenez la position',droite:'Tournez doucement vers votre épaule droite, puis maintenez la position'};
 ch.innerHTML=actions.map(a=>`<li>${lab[a]}</li>`).join('');box.classList.remove('ok');
 try{s=await cam(v)}catch(e){hint.textContent='Caméra inaccessible : autorisez-la dans votre navigateur.';throw e}
 try{box.classList.add('live');
  for(let i=0;i<actions.length;i++){ch.children[i].className='now';hint.textContent=say[actions[i]];bar.style.width=(i/actions.length*100)+'%';await sleep(1700);frames.push(snap(v));await sleep(400);frames.push(snap(v));ch.children[i].className='done';navigator.vibrate&&navigator.vibrate(30)}
  bar.style.width='100%';hint.textContent='Captures terminées. Vérification en cours…';return frames
 }finally{stopCam(s);v.srcObject=null;box.classList.remove('live')}}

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
 f.onsubmit=async ev=>{ev.preventDefault();if(!frames)return;if(!$('#consent').checked){e2.textContent='Cochez le consentement pour continuer.';return}const body=Object.fromEntries(new FormData(f));delete body.password2;body.visage=frames;body.consentement=true;
  const r=await api('/api/etudiants/inscription',body);if(r.ok)location.href='/connexion';else e2.textContent=r.erreur||"Inscription impossible."}},

student(){const fin=+$('#sess').dataset.fin*1000;
 setInterval(()=>{const l=Math.max(0,Math.floor((fin-Date.now())/1000));$('#sess').textContent=`${Math.floor(l/3600)}:${String(Math.floor(l%3600/60)).padStart(2,'0')}:${String(l%60).padStart(2,'0')}`;if(!l){sessionStorage.clear();location.href='/connexion'}},1000);
 const show=id=>['st-enroll','st-face','st-scan','st-done'].forEach(x=>$('#'+x).hidden=x!=id);
 const done=(ok,t,m)=>{const c=$('#st-done');c.className='card res '+(ok?'good':'bad');$('#rt').textContent=(ok?'✓ ':'! ')+t;if(ok)toast('Présence enregistrée','ok');$('#rm').textContent=m;show('st-done')};
 let busy=false;const send=async tok=>{if(busy)return;busy=true;const r=await api('/api/presence',{jeton_qr:tok});
  if(r.ok)done(true,'Présence enregistrée','Enregistrée à '+new Date().toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'})+'. Vous pouvez fermer cette page.');else done(false,'Présence non enregistrée',r.erreur||'Réessayez.')};
 $('#vstart').onclick=async()=>{$('#e2').textContent='';$('#vstart').disabled=true;
  try{const defi=await api('/api/visage/defi',{});if(!defi.ok){$('#e2').textContent=defi.erreur||'Impossible de préparer la vérification.';return}
   const fr=await faceFlow($('#face'),defi.actions);const r=await api('/api/visage/verification',{images:fr,defi:defi.defi});
   if(!r.ok)return done(false,'Visage non reconnu',r.erreur||'Le scan est bloqué. Réessayez.');
   show('st-scan');const v=$('#st-scan video'),c=document.createElement('canvas'),x=c.getContext('2d');await cam(v,'environment').catch(()=>cam(v));
   (function loop(){if(busy)return;if(v.videoWidth){c.width=v.videoWidth;c.height=v.videoHeight;x.drawImage(v,0,0);const q=jsQR(x.getImageData(0,0,c.width,c.height).data,c.width,c.height);if(q&&q.data){stopCam(v.srcObject);return send(q.data)}}requestAnimationFrame(loop)})()
  }catch(e){$('#e2').textContent='Vérification impossible. Vérifiez l\u2019accès à la caméra.'}finally{$('#vstart').disabled=false}};
 $('#estart').onclick=async()=>{const e3=$('#e3');e3.textContent='';if(!$('#consent2').checked){e3.textContent='Cochez le consentement pour continuer.';return}
  $('#estart').disabled=true;
  try{const fr=await faceFlow($('#face2'));const r=await api('/api/visage/enregistrement',{images:fr,consentement:true});
   if(r.ok){toast('Visage enregistré','ok');show('st-face')}else e3.textContent=r.erreur||'Enregistrement impossible.'}
  catch(x){e3.textContent='Impossible de scanner le visage. Réessayez.'}$('#estart').disabled=false};
 $('#manual').onsubmit=e=>{e.preventDefault();const v=e.target.tok.value.trim();if(v)send(v)}},

teacher(){let timer,poll,qrt,sid=0,tot=0;
 const hm=iso=>new Date(iso).toLocaleTimeString('fr-FR');
 const stop=()=>{clearInterval(timer);clearInterval(poll);clearInterval(qrt)};
 /* Jeton signé renouvelé toutes les 10 s par le serveur (GET /api/seances/<id>/qr) */
 const live=async s=>{sid=s.id;tot=s.total;$('#tot').textContent=tot;$('#pres').textContent=0;$('#lt').textContent=`${s.filieres.join(' + ')} · ${s.debut}–${s.fin}`;
  $('#empty').hidden=true;$('#liveon').hidden=false;$('#abs').hidden=true;$('#endS').hidden=false;$('#endS').style.display='';$('#feed').innerHTML='';$('#pb').style.width=0;stop();
  const box=$('#qr'),ring=box.closest('.ring'),lab=$('#qrt');let t0=0;
  const mk=async()=>{const r=await api('/api/seances/'+sid+'/qr',undefined,'GET');if(!r.ok)return;t0=Date.now();box.innerHTML='';new QRCode(box,{text:r.jeton,width:200,height:200})};
  await mk();timer=setInterval(()=>{const l=10-(Date.now()-t0)/1000;if(l<=0)return mk();ring.style.setProperty('--p',l/10);lab.textContent=Math.ceil(l)+' s'},100);
  const refresh=async()=>{const r=await api('/api/seances/'+sid+'/presences',undefined,'GET');if(!r.ok)return;
   $('#pres').textContent=r.presents;$('#tot').textContent=r.total;$('#pb').style.width=(r.total?r.presents/r.total*100:0)+'%';
   $('#feed').innerHTML=r.derniers.map(d=>`<li><b></b><span>${hm(d.heure)}</span></li>`).join('');$$('#feed li b').forEach((el,i)=>el.textContent=r.derniers[i].nom);
   if(r.statut==='terminee'){
    stop();$('#endS').hidden=true;$('#endS').style.display='none';
    $('#qr').innerHTML='<p class="muted">Séance terminée</p>';
    lab.textContent='—';ring.style.setProperty('--p',0);
    chargerHistoriqueEnseignant();return false;
   }
   return true;
  };
  if(await refresh()!==false)poll=setInterval(refresh,2000)};
 $('#seanceF').onsubmit=async e=>{e.preventDefault();const f=e.target,fl=$$('[name=f]:checked',f);$('#e1').textContent='';
  if(!fl.length||fl.length>2){$('#e1').textContent='Choisissez une ou deux filières.';return}
  if(f.fin.value<=f.debut.value){$('#e1').textContent='L\u2019heure de fin doit suivre l\u2019heure de début.';return}
  const r=await api('/api/seances',{filieres:fl.map(i=>i.value),date:f.date.value,debut:f.debut.value,fin:f.fin.value});
  if(!r.ok){$('#e1').textContent=r.erreur||'Création impossible. Réessayez.';return}
  await live(r.seance);chargerHistoriqueEnseignant();toast('Séance lancée : le QR est affiché','ok')};
 $('#fs').onclick=()=>$('.qrbig').requestFullscreen&&$('.qrbig').requestFullscreen();
 $('#endS').onclick=async()=>{const r=await api('/api/seances/'+sid+'/terminer',{});if(!r.ok){toast(r.erreur||'Impossible de terminer','bad');return}chargerHistoriqueEnseignant();
  stop();$('#endS').hidden=true;$('#endS').style.display='none';$('#abs').hidden=false;$('#qr').innerHTML='<p class="muted">Séance terminée</p>';
  const L=$('#abl');L.innerHTML='';if(!r.absents.length){L.innerHTML='<li>Aucun absent</li>';return}
  r.absents.forEach(a=>{const li=document.createElement('li');li.textContent=`${a.nom} (${a.matricule||'—'}) · ${a.heures_absence} h d\u2019absence`+(a.seuil_atteint?' · seuil atteint'+(a.email_envoye?' (email accepté par le serveur mail)':a.email_statut==='en_attente'?' (email en attente)':''):'');L.append(li)})};
 $('#seuilF').onsubmit=async e=>{e.preventDefault();const r=await api('/api/seuil',{heures:+$('#seuil').value});$('#ok').textContent=r.ok?'Seuil enregistré':(r.erreur||'');setTimeout(()=>$('#ok').textContent='',2500)};
 $('#seanceF').date.value=new Date().toISOString().slice(0,10);
 api('/api/seances/en-cours',undefined,'GET').then(r=>{if(r.ok&&r.seance)live(r.seance)});

 const choixFiliere=$('#ens-filiere'), erreurHistorique=$('#ens-erreur');
 let pageHistorique=1, derniereRequete=0;
 const nombreFR=n=>Number(n).toLocaleString('fr-FR');

 async function chargerHistoriqueEnseignant(){
  const requete=++derniereRequete;
  erreurHistorique.hidden=true;
  const params=new URLSearchParams({page:String(pageHistorique)});
  if(choixFiliere.value)params.set('filiere',choixFiliere.value);
  $('#ens-stats').setAttribute('aria-busy','true');
  const r=await api('/api/enseignant/absences?'+params,undefined,'GET');
  if(requete!==derniereRequete)return;
  $('#ens-stats').setAttribute('aria-busy','false');
  if(!r.ok){
   if(r.status===401){location.href='/connexion';return}
   erreurHistorique.textContent=r.erreur||'Chargement impossible.';
   erreurHistorique.hidden=false;
   return;
  }
  pageHistorique=r.page;
  const s=r.statistiques, cartes=$('#ens-stats');
  cartes.replaceChildren();
  const indicateurs=[['Séances',s.seances],['Absences',s.absences],
   ["Heures d'absence",nombreFR(s.heures_absence)+' h'],
   ["Taux d'absence",s.taux_absence===null?'—':nombreFR(s.taux_absence)+' %']];
  for(const [libelle,valeur] of indicateurs){
   const carte=document.createElement('div'), chiffre=document.createElement('b');
   chiffre.textContent=valeur;
   carte.append(chiffre,document.createTextNode(libelle));cartes.append(carte);
  }
  const tableau=$('#ens-historique');tableau.replaceChildren();
  for(const absence of r.historique){
   const ligne=document.createElement('tr');
   for(const valeur of [absence.date,absence.horaire,absence.etudiant,
                       absence.matricule||'—',nombreFR(absence.heures)+' h']){
    const cellule=document.createElement('td');cellule.textContent=valeur;ligne.append(cellule);
   }
   tableau.append(ligne);
  }
  if(!r.historique.length){
   const ligne=document.createElement('tr'),cellule=document.createElement('td');
   cellule.colSpan=5;cellule.textContent='Aucune absence.';
   ligne.append(cellule);tableau.append(ligne);
  }
  $('#ens-navigation').hidden=r.pages<=1;
  $('#ens-navigation').style.display=r.pages>1?'flex':'none';
  $('#ens-pagination').textContent=`${r.page} / ${r.pages}`;
  $('#ens-precedent').disabled=r.page<=1;
  $('#ens-suivant').disabled=r.page>=r.pages;
 }
 choixFiliere.onchange=()=>{pageHistorique=1;chargerHistoriqueEnseignant()};
 $('#ens-actualiser').onclick=()=>chargerHistoriqueEnseignant();
 $('#ens-precedent').onclick=()=>{pageHistorique=Math.max(1,pageHistorique-1);chargerHistoriqueEnseignant()};
 $('#ens-suivant').onclick=()=>{pageHistorique++;chargerHistoriqueEnseignant()};
 chargerHistoriqueEnseignant();
},

admin(){
 /* Tout vient maintenant de l'API réelle : comptes, filières (/api/admin/...), historique, statistiques et indicateurs. */
 let U=[],F=[],editU=0,editF=0,page=1;const PAGE=50;const ROLE={etudiant:'Étudiant',enseignant:'Enseignant',administrateur:'Administrateur'};
 const call=async(...a)=>{const r=await api(...a);if(r.status==401)location.href='/connexion';return r};
 const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
 const uf=$('#uf'),ff=$('#ff');
 /* Onglets : l'historique et les statistiques sont rechargés à chaque ouverture */
 $$('[data-tab]').forEach(b=>b.onclick=()=>{$$('.tab').forEach(t=>t.hidden=t.id!=b.dataset.tab);$$('[data-tab]').forEach(x=>x.classList.toggle('on',x==b));
  if(b.dataset.tab=='t-hist')loadH();if(b.dataset.tab=='t-stat')loadS()});

 /* ---- Comptes (créer, modifier, supprimer, réinitialiser le visage) ---- */
 const rU=()=>$('#ub').innerHTML=U.map(u=>`<tr><td>${esc(u.prenom)} ${esc(u.nom)}</td><td>${esc(u.email)}</td><td>${ROLE[u.role]||esc(u.role)}${u.role=='etudiant'?(u.visage?' · visage ✓':' · visage ✗'):''}</td><td>${esc(u.filiere||'')}</td><td><button class="neutral" data-e="${u.id}">Modifier</button> ${u.role=='etudiant'?`<button class="neutral" data-v="${u.id}" title="L\u2019étudiant devra enregistrer de nouveau son visage">Réinit. visage</button> `:''}<button data-u="${u.id}">Supprimer</button></td></tr>`).join('')||'<tr><td colspan="5">Aucun compte.</td></tr>';
 const roleUI=()=>$$('.etu',uf).forEach(l=>l.hidden=uf.r.value!='etudiant');
 const resetU=()=>{editU=0;uf.reset();uf.r.disabled=false;roleUI();$('#usave').textContent='Créer';$('#ucancel').hidden=true;$('#pwl').textContent='Mot de passe (facultatif, généré sinon)'};
 const loadU=async()=>{const r=await call('/api/admin/utilisateurs',undefined,'GET');if(r.ok){U=r.utilisateurs;rU()}else toast(r.erreur||'Chargement impossible','bad')};
 $('#addU').onclick=()=>{if(editU)resetU();uf.hidden=!uf.hidden};uf.r.onchange=roleUI;roleUI();
 $('#ucancel').onclick=()=>{resetU();uf.hidden=true};
 uf.onsubmit=async e=>{e.preventDefault();const b=$('#usave');b.disabled=true;
  const body={prenom:uf.p.value,nom:uf.n.value,email:uf.e.value,role:uf.r.value,matricule:uf.m.value,filiere:uf.f.value,password:uf.pw.value};
  const r=editU?await call('/api/admin/utilisateurs/'+editU,body,'PUT'):await call('/api/admin/utilisateurs',body);b.disabled=false;
  if(!r.ok)return toast(r.erreur||(editU?'Modification impossible':'Création impossible'),'bad');
  const p=$('#pw');p.hidden=false;
  p.innerHTML=r.mot_de_passe_temporaire?`Mot de passe temporaire de ${esc(r.utilisateur.email)} : <code>${esc(r.mot_de_passe_temporaire)}</code> (affiché une seule fois, à transmettre à l\u2019utilisateur).`:(editU?`Compte de ${esc(r.utilisateur.email)} modifié.`:`Compte créé pour ${esc(r.utilisateur.email)}.`);
  toast(editU?'Compte modifié':'Compte créé','ok');resetU();loadU();loadF()};
 $('#ub').onclick=async e=>{const t=e.target.dataset;
  if(t.e){const u=U.find(x=>x.id==t.e);if(!u)return;editU=u.id;uf.hidden=false;uf.p.value=u.prenom;uf.n.value=u.nom;uf.e.value=u.email;uf.r.value=u.role;uf.r.disabled=true;roleUI();
   uf.m.value=u.matricule||'';if(u.filiere)uf.f.value=u.filiere;uf.pw.value='';$('#usave').textContent='Enregistrer';$('#ucancel').hidden=false;$('#pwl').textContent='Nouveau mot de passe (laisser vide pour ne pas le changer)';uf.scrollIntoView({behavior:'smooth'});return}
  if(t.v){if(!confirm('Effacer le visage enregistré ? L\u2019étudiant devra le refaire à sa prochaine connexion.'))return;
   const r=await call('/api/admin/utilisateurs/'+t.v+'/visage',undefined,'DELETE');if(r.ok){toast('Visage réinitialisé','ok');loadU()}else toast(r.erreur||'Action impossible','bad');return}
  if(t.u){if(!confirm('Supprimer ce compte ?'))return;
   const r=await call('/api/admin/utilisateurs/'+t.u,undefined,'DELETE');if(r.ok){toast('Compte supprimé','ok');loadU();loadF()}else toast(r.erreur||'Suppression impossible','bad')}};

 /* ---- Filières (créer, modifier, supprimer) ---- */
 const rF=()=>{$('#fb').innerHTML=F.map(f=>`<tr><td>${esc(f.code)}</td><td>${esc(f.nom)}</td><td>${f.etudiants}</td><td><button class="neutral" data-fe="${f.id}">Modifier</button> <button data-f="${f.id}">Supprimer</button></td></tr>`).join('')||'<tr><td colspan="4">Aucune filière.</td></tr>';
  const cur=$('#hf').value;$('#hf').innerHTML='<option value="">Toutes les filières</option>'+F.map(f=>`<option value="${esc(f.code)}">${esc(f.code)}</option>`).join('');$('#hf').value=cur;
  uf.f.innerHTML=F.map(f=>`<option value="${esc(f.code)}">${esc(f.code)} · ${esc(f.nom)}</option>`).join('')};
 const loadF=async()=>{const r=await call('/api/admin/filieres',undefined,'GET');if(r.ok){F=r.filieres;rF()}else toast(r.erreur||'Chargement impossible','bad')};
 const resetF=()=>{editF=0;ff.reset();$('#fsave').textContent='Ajouter';$('#fcancel').hidden=true};
 $('#fcancel').onclick=resetF;
 ff.onsubmit=async e=>{e.preventDefault();const body={code:ff.c.value,nom:ff.n.value};
  const r=editF?await call('/api/admin/filieres/'+editF,body,'PUT'):await call('/api/admin/filieres',body);
  if(!r.ok)return toast(r.erreur||'Enregistrement impossible','bad');toast(editF?'Filière modifiée':'Filière ajoutée','ok');resetF();loadF()};
 $('#fb').onclick=async e=>{const t=e.target.dataset;
  if(t.fe){const f=F.find(x=>x.id==t.fe);if(!f)return;editF=f.id;ff.c.value=f.code;ff.n.value=f.nom;$('#fsave').textContent='Enregistrer';$('#fcancel').hidden=false;return}
  if(t.f){if(!confirm('Supprimer cette filière ?'))return;
   const r=await call('/api/admin/filieres/'+t.f,undefined,'DELETE');if(r.ok){toast('Filière supprimée','ok');loadF()}else toast(r.erreur||'Suppression impossible','bad')}};

 /* ---- Historique des absences (EF-11, RG-06) ---- */
 const hparams=extra=>{const p=new URLSearchParams(),v={q:$('#hq').value.trim(),filiere:$('#hf').value,statut:$('#hs').value,du:$('#hd1').value,au:$('#hd2').value,...extra};
  Object.entries(v).forEach(([k,x])=>{if(x)p.set(k,x)});return p.toString()};
 const loadH=async()=>{const r=await call('/api/admin/historique?'+hparams({page,limit:PAGE}),undefined,'GET');
  if(!r.ok)return toast(r.erreur||'Chargement impossible','bad');
  $('#hb').innerHTML=r.lignes.map(h=>`<tr><td>${esc(h.date)}</td><td>${esc(h.seance)}</td><td>${esc(h.etudiant)}${h.matricule?' · '+esc(h.matricule):''}</td><td>${esc(h.filiere)}</td><td><span class="tag ${h.statut=='absent'?'abs':''}">${h.statut=='absent'?'Absent':'Présent'}</span></td></tr>`).join('')||'<tr><td colspan="5">Aucun résultat pour ces filtres.</td></tr>';
  const pages=Math.max(1,Math.ceil(r.total/PAGE));$('#hp').textContent=`Page ${page} / ${pages} · ${r.total} ligne${r.total>1?'s':''}`;$('#hprev').disabled=page<=1;$('#hnext').disabled=page>=pages};
 let ht;const reloadH=()=>{page=1;clearTimeout(ht);ht=setTimeout(loadH,250)};
 $('#hq').oninput=reloadH;['hf','hs','hd1','hd2'].forEach(i=>$('#'+i).onchange=reloadH);
 $('#hprev').onclick=()=>{page=Math.max(1,page-1);loadH()};$('#hnext').onclick=()=>{page++;loadH()};
 $('#csv').onclick=()=>{location.href='/api/admin/historique.csv?'+hparams()};

 /* ---- Statistiques et indicateurs (EF-11) ---- */
 const loadS=async()=>{const r=await call('/api/admin/statistiques',undefined,'GET');if(!r.ok)return toast(r.erreur||'Chargement impossible','bad');
  const k=r.kpis,fr=x=>String(x).replace('.',',');
  const K=[['Étudiants inscrits',k.etudiants],['Séances ce mois',k.seances_mois],['Taux d\u2019absence moyen',k.taux_absence_moyen==null?'—':fr(k.taux_absence_moyen)+' %'],['Alertes de seuil',k.alertes_seuil]];
  $('#kpis').innerHTML=K.map(x=>`<div><b>${x[1]}</b>${x[0]}</div>`).join('');
  $('#sb').innerHTML=r.par_filiere.map(s=>`<div class="sbar"><span>${esc(s.code)}</span><div><i style="width:${Math.min(100,s.taux)}%"></i></div><b>${fr(s.taux)} %</b></div>`).join('')||'<p class="muted">Pas encore de données.</p>';
  const W=r.hebdo,n=W.length;
  if(!n){$('#tr').innerHTML='<p class="muted">Aucune séance terminée pour le moment.</p>';return}
  const mx=Math.max(10,...W.map(w=>w.taux)),X=i=>n==1?200:20+i*360/(n-1),Y=v=>110-v/mx*90,P=W.map((w,i)=>`${X(i)},${Y(w.taux)}`).join(' ');
  $('#tr').innerHTML=`<h3>Évolution hebdomadaire (%)</h3><svg viewBox="0 0 400 130" class="trend" role="img" aria-label="Évolution hebdomadaire du taux d\u2019absence"><polyline points="${P}" fill="none" stroke="var(--teal)" stroke-width="3" stroke-linejoin="round"/>${W.map((w,i)=>`<circle cx="${X(i)}" cy="${Y(w.taux)}" r="4" fill="var(--sun)"/><text x="${X(i)}" y="${Y(w.taux)-10}" text-anchor="middle" font-size="11" fill="var(--mut)">${fr(w.taux)}</text>`).join('')}</svg>`};
 loadF();loadU();loadH();loadS()}};
(pages[document.body.dataset.page]||(()=>{}))();
