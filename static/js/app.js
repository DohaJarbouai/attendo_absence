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
class ErreurCapture extends Error {}

function snap(video){
 const {videoWidth,videoHeight}=video;
 if(!videoWidth||!videoHeight)throw new ErreurCapture('La caméra ne fournit pas encore d’image. Réessayez.');
 const facteur=Math.min(1,512/Math.max(videoWidth,videoHeight)), canvas=document.createElement('canvas');
 canvas.width=Math.round(videoWidth*facteur);
 canvas.height=Math.round(videoHeight*facteur);
 canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
 return canvas.toDataURL('image/jpeg',.82);
}

function attendreCapture(bouton,signal){
 return new Promise((resolve,reject)=>{
  signal.throwIfAborted();
  function terminer(){signal.removeEventListener('abort',annuler);bouton.removeEventListener('click',valider)}
  function valider(){terminer();resolve()}
  function annuler(){terminer();reject(signal.reason)}
  bouton.addEventListener('click',valider,{once:true});
  signal.addEventListener('abort',annuler,{once:true});
  bouton.hidden=false;
  bouton.disabled=false;
  bouton.focus({preventScroll:true});
 });
}

async function faceFlow(box,actions=['face','gauche','droite'],guide=null){
 const video=$('video',box), hint=$('.hint',box), bar=$('.bar i',box), frames=[];
 const controle=guide?new AbortController():null;
 const signal=controle?.signal;
 const annuler=()=>controle.abort(new ErreurCapture('Capture annulée. Vous pouvez recommencer.'));
 let stream, expiration;
 if(guide){guide.annuler.hidden=false;guide.annuler.addEventListener('click',annuler)}
 let chips=box.nextElementSibling;
 if(!chips||!chips.classList.contains('chips')){chips=document.createElement('ul');chips.className='chips';box.after(chips)}
 chips.innerHTML='';
 const labels={face:'Face caméra',gauche:'Tête à gauche',droite:'Tête à droite'};
 const consignes={face:'Regardez la caméra, tête droite.',gauche:'Tournez légèrement vers votre épaule gauche.',droite:'Tournez légèrement vers votre épaule droite.'};
 box.classList.remove('ok');
 bar.style.width='0%';
 hint.textContent='Ouverture de la caméra…';
 try{
  try{stream=await cam(video)}catch(e){
   const messages={
    NotAllowedError:'Autorisez la caméra dans le navigateur, puis réessayez.',
    NotFoundError:'Aucune caméra détectée. Connectez une caméra, puis réessayez.',
    NotReadableError:'La caméra est indisponible. Fermez les autres applications qui l’utilisent, puis réessayez.'
   };
   throw new ErreurCapture(messages[e.name]||'Impossible d’ouvrir la caméra. Vérifiez qu’elle est disponible, puis réessayez.');
  }
  signal?.throwIfAborted();
  box.classList.add('live');
  if(guide?.preparer){
   const defi=await guide.preparer();
   signal.throwIfAborted();
   actions=defi.actions;
   expiration=setTimeout(()=>controle.abort(new ErreurCapture('Le défi a expiré. Relancez la vérification.')),(defi.expire_dans-2)*1000);
  }
  chips.innerHTML=actions.map(action=>`<li>${labels[action]}</li>`).join('');
  for(let i=0;i<actions.length;i++){
   chips.children[i].className='now';
   hint.textContent=guide?`${i+1}/${actions.length} · ${consignes[actions[i]]} Puis appuyez sur Capturer.`:consignes[actions[i]];
   if(guide){
    await attendreCapture(guide.capture,signal);
    guide.capture.disabled=true;
    hint.textContent='Capture en cours. Gardez cette position…';
   }else await sleep(1700);
   frames.push(snap(video));
   await sleep(400);
   signal?.throwIfAborted();
   frames.push(snap(video));
   chips.children[i].className='done';
   bar.style.width=((i+1)/actions.length*100)+'%';
   navigator.vibrate?.(30);
  }
  hint.textContent='Captures terminées. Vérification en cours…';
  return frames;
 }catch(e){
  hint.textContent='La caméra est arrêtée.';
  throw e;
 }finally{
  if(guide){
   clearTimeout(expiration);
   guide.capture.hidden=true;
   guide.annuler.hidden=true;
   guide.annuler.removeEventListener('click',annuler);
  }
  stopCam(stream);video.srcObject=null;box.classList.remove('live');
 }
}

const pages={
home(){liveQR('demo')},

login(){},

register(){const f=$('#regf'),e1=$('#e1'),e2=$('#e2');let frames=null;
 f.password.oninput=()=>{const p=f.password.value,s=[p.length>=8,/[A-Z]/.test(p),/\d/.test(p),/[^\w]/.test(p)].filter(Boolean).length,m=$('.meter b');m.style.width=s*25+'%';m.style.background=s<3?'var(--sun)':'var(--teal)'};
 const go=n=>{$('#s1').hidden=n!==1;$('#s2').hidden=n!==2;$('#stepn').textContent=n;$('#stept').textContent=n===1?'vos informations':'enregistrement du visage';(n===1?f.elements.prenom:$('#s2')).focus()};
 $('#next').onclick=()=>{const d=new FormData(f);e1.textContent='';
  if(!f.checkValidity()){e1.textContent='Remplissez tous les champs avec des valeurs valides (mot de passe : 8 caractères minimum).';f.reportValidity();return}
  if(d.get('password')!==d.get('password2')){e1.textContent='Les deux mots de passe sont différents.';f.elements.password2.focus();return}go(2)};
 $('#back').onclick=()=>go(1);
 $('#scanface').onclick=async()=>{e2.textContent='';if(!$('#consent').checked){e2.textContent='Cochez le consentement pour continuer.';return}
  $('#scanface').disabled=true;try{frames=await faceFlow($('#face'));$('#scanface').hidden=true;$('#send').hidden=false;$('#send').focus()}catch(x){e2.textContent='Impossible de scanner le visage. Réessayez.'}$('#scanface').disabled=false};
 f.onsubmit=async ev=>{ev.preventDefault();if(!frames)return;if(!$('#consent').checked){e2.textContent='Cochez le consentement pour continuer.';return}const body=Object.fromEntries(new FormData(f));delete body.password2;body.visage=frames;body.consentement=true;
  const r=await api('/api/etudiants/inscription',body);if(r.ok)location.href='/connexion';else e2.textContent=r.erreur||"Inscription impossible."}},

student(){
 const compteur=$('#sess'), fin=Number(compteur.dataset.fin)*1000;
 const actualiserSession=()=>{
  const reste=Math.max(0,Math.floor((fin-Date.now())/1000));
  compteur.textContent=`${Math.floor(reste/3600)}:${String(Math.floor(reste%3600/60)).padStart(2,'0')}:${String(reste%60).padStart(2,'0')}`;
  if(!reste){sessionStorage.clear();location.href='/connexion'}
 };
 actualiserSession();
 setInterval(actualiserSession,1000);

 const etapes=$$('.student-progress li'), videoQR=$('#st-scan video');
 const show=id=>{
  $$('.student-stage').forEach(panneau=>panneau.hidden=panneau.id!==id);
  if(id!=='st-done'){
   etapes.forEach(etape=>etape.removeAttribute('aria-current'));
   etapes[id==='st-scan'?1:0].setAttribute('aria-current','step');
  }
  $('#'+id).focus();
 };
 const done=(ok,titre,message)=>{
  const resultat=$('#st-done');
  resultat.classList.toggle('good',ok);
  resultat.classList.toggle('bad',!ok);
  $('#rt').textContent=titre;
  $('#rm').textContent=message;
  if(ok)toast('Présence enregistrée','ok');
  show('st-done');
 };
 const arreterQR=()=>{stopCam(videoQR.srcObject);videoQR.srcObject=null};
 window.addEventListener('pagehide',arreterQR);
 let busy=false;
 const send=async jeton=>{
  if(busy)return;
  busy=true;
  arreterQR();
  const r=await api('/api/presence',{jeton_qr:jeton});
  if(r.ok){
   const heure=new Date().toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'});
   done(true,'Présence enregistrée',`Enregistrée à ${heure}. Vous pouvez fermer cette page.`);
  }else done(false,'Présence non enregistrée',r.erreur||'Réessayez.');
 };
 const ouvrirScanner=async()=>{
  show('st-scan');
  if(typeof jsQR!=='function'){
   $('#e-scan').textContent='Scanner indisponible. Vous pouvez saisir le code du QR.';
   return;
  }
  try{await cam(videoQR,'environment').catch(()=>cam(videoQR))}
  catch(e){$('#e-scan').textContent='Caméra inaccessible. Vous pouvez saisir le code du QR.';return}
  if(busy){arreterQR();return}
  const canvas=document.createElement('canvas'), contexte=canvas.getContext('2d');
  function lireImage(){
   if(busy)return;
   if(videoQR.videoWidth){
    canvas.width=videoQR.videoWidth;
    canvas.height=videoQR.videoHeight;
    contexte.drawImage(videoQR,0,0);
    const code=jsQR(contexte.getImageData(0,0,canvas.width,canvas.height).data,canvas.width,canvas.height);
    if(code?.data){send(code.data);return}
   }
   requestAnimationFrame(lireImage);
  }
  lireImage();
 };

 const commencer=$('#vstart'), erreurVerification=$('#e2');
 const controles=id=>({capture:$(id+' [data-capture]'),annuler:$(id+' [data-cancel]')});
 commencer.onclick=async()=>{
  erreurVerification.textContent='';
  commencer.disabled=true;
  commencer.hidden=true;
  try{
   let defi;
   const images=await faceFlow($('#face'),undefined,{...controles('#st-face'),preparer:async()=>{
    defi=await api('/api/visage/defi',{});
    if(!defi.ok)throw new ErreurCapture(defi.erreur||'Impossible de préparer la vérification.');
    return defi;
   }});
   const r=await api('/api/visage/verification',{images,defi:defi.defi});
   if(!r.ok){erreurVerification.textContent=r.erreur||'Réessayez la vérification du visage.';return}
   await ouvrirScanner();
  }catch(e){erreurVerification.textContent=e instanceof ErreurCapture?e.message:'Vérification impossible. Réessayez.'}
  finally{
   commencer.disabled=false;
   commencer.hidden=false;
   if(!$('#st-face').hidden){$('#face .hint').textContent='La caméra s’ouvre à votre demande.';commencer.focus({preventScroll:true})}
  }
 };
 const enregistrer=$('#estart'), consentement=$('#consent2'), erreurEnregistrement=$('#e3');
 enregistrer.onclick=async()=>{
  erreurEnregistrement.textContent='';
  if(!consentement.checked){erreurEnregistrement.textContent='Cochez le consentement pour continuer.';return}
  enregistrer.disabled=true;
  enregistrer.hidden=true;
  try{
   const images=await faceFlow($('#face2'),undefined,controles('#st-enroll'));
   if(!consentement.checked){erreurEnregistrement.textContent='Cochez le consentement pour continuer.';return}
   const r=await api('/api/visage/enregistrement',{images,consentement:true});
   if(r.ok){toast('Visage enregistré','ok');show('st-face')}
   else erreurEnregistrement.textContent=r.erreur||'Enregistrement impossible.';
  }catch(e){erreurEnregistrement.textContent=e instanceof ErreurCapture?e.message:'Impossible de scanner le visage. Réessayez.'}
  finally{
   enregistrer.disabled=false;
   enregistrer.hidden=false;
   if(!$('#st-enroll').hidden){$('#face2 .hint').textContent='La caméra s’ouvre à votre demande.';enregistrer.focus({preventScroll:true})}
  }
 };
 $('#manual').onsubmit=e=>{e.preventDefault();const jeton=e.target.elements.tok.value.trim();if(jeton)send(jeton)};
},

teacher(){
 const formulaire=$('#seanceF'), lancer=$('#teacher-start'), erreurSeance=$('#e1');
 const etat=$('#teacher-state'), vide=$('#empty'), direct=$('#liveon'), titre=$('#lt');
 const projet=$('#qr-panel'), qr=$('#qr'), messageQR=$('#teacher-qr-status'), horloge=$('#teacher-qr-clock');
 const boutonProjection=$('#fs'), terminer=$('#endS'), effectif=$('#tot'), presents=$('#pres');
 const projection=$('#teacher-projection'), pleinEcran=$('#teacher-fullscreen'), zoneQR=projet.parentElement;
 const flux=$('#feed'), progression=$('#pb'), note=$('#teacher-setup-note');
 let sid=null, minuterie, suivi, rafraichitQR=false, rafraichitPresences=false, expiration=0, empreinteFlux='';
 const horodatage=new Intl.DateTimeFormat('fr-FR',{hour:'2-digit',minute:'2-digit'});
 const changerEtat=(nom,texte)=>{etat.dataset.state=nom;etat.textContent=texte};
 const arreter=()=>{
  clearInterval(minuterie);
  clearInterval(suivi);
  sid=null;
 };
 const actualiserBouton=()=>{lancer.disabled=Boolean(sid)||!formulaire.elements.filiere.options[1];note.hidden=!sid};
 const afficherMessageQR=texte=>{
  qr.hidden=true;
  horloge.hidden=true;
  messageQR.textContent=texte;
  messageQR.hidden=false;
  boutonProjection.hidden=true;
 };
 const afficherPresences=(nombre,total)=>{
  if(presents.textContent!==String(nombre))presents.textContent=nombre;
  if(effectif.textContent!==String(total))effectif.textContent=total;
  progression.max=Math.max(1,total);
  progression.value=nombre;
 };
 function cloturer(absents){
  const rendreFocus=document.activeElement===terminer;
  arreter();
  if(projection.open)projection.close();
  changerEtat('done','Séance terminée');
  afficherMessageQR('Le pointage est fermé.');
  terminer.hidden=true;
  actualiserBouton();
  if(rendreFocus)lancer.focus({preventScroll:true});
  if(absents){
   const liste=$('#abl');
   liste.replaceChildren();
   for(const a of absents){
    const ligne=document.createElement('li');
    const email=a.email_envoye?' (email envoyé)':a.email_statut==='en_attente'?' (email en attente)':'';
    ligne.textContent=a.nom+' ('+(a.matricule||'—')+') · '+a.heures_absence+' h d’absence'+(a.seuil_atteint?' · seuil atteint'+email:'');
    liste.append(ligne);
   }
   if(!absents.length){
    const ligne=document.createElement('li');
    ligne.textContent='Aucun absent.';
    liste.append(ligne);
   }
   $('#abs').hidden=false;
  }
  chargerHistoriqueEnseignant();
 }
 async function renouvelerQR(){
  if(rafraichitQR)return;
  if(typeof QRCode!=='function'){
   afficherMessageQR('Le module QR est indisponible. Rechargez la page.');
   return;
  }
  rafraichitQR=true;
  const id=sid;
  const debut=Date.now();
  const r=await api('/api/seances/'+id+'/qr',undefined,'GET');
  rafraichitQR=false;
  if(id!==sid)return;
  if(!r.ok){
   afficherMessageQR(r.erreur||'QR indisponible. Nouvelle tentative…');
   return;
  }
  qr.replaceChildren();
  new QRCode(qr,{text:r.jeton,width:360,height:360});
  qr.hidden=false;
  messageQR.hidden=true;
  boutonProjection.hidden=projection.open;
  expiration=debut+10000;
  horloge.hidden=false;
  $('#qrt').textContent=Math.max(1,Math.ceil((expiration-Date.now())/1000))+' s';
 }
 async function actualiserPresences(){
  if(rafraichitPresences)return;
  rafraichitPresences=true;
  const id=sid;
  const r=await api('/api/seances/'+id+'/presences',undefined,'GET');
  rafraichitPresences=false;
  if(id!==sid||!r.ok)return;
  afficherPresences(r.presents,r.total);
  const nouvelles=JSON.stringify(r.derniers);
  if(nouvelles!==empreinteFlux){
   empreinteFlux=nouvelles;
   flux.replaceChildren(...r.derniers.map(pointage=>{
    const li=document.createElement('li'), heure=document.createElement('time');
    heure.dateTime=pointage.heure;
    heure.textContent=horodatage.format(new Date(pointage.heure));
    li.append(document.createTextNode(pointage.nom),heure);
    return li;
   }));
   $('#teacher-feed-empty').hidden=r.derniers.length>0;
  }
  if(r.statut==='terminee')cloturer();
 }
 function ouvrirSeance(seance){
  arreter();
  sid=seance.id;
  expiration=0;
  empreinteFlux='';
  titre.textContent=seance.filieres.join(' + ')+' · '+seance.debut+'–'+seance.fin;
  afficherPresences(0,seance.total);
  flux.replaceChildren();
  $('#teacher-feed-empty').hidden=false;
  $('#abs').hidden=true;
  terminer.hidden=false;
  vide.hidden=true;
  direct.hidden=false;
  afficherMessageQR('Chargement du QR…');
  changerEtat('live','Séance ouverte');
  actualiserBouton();
  renouvelerQR();
  actualiserPresences();
  minuterie=setInterval(()=>{
   if(Date.now()>=expiration){
    if(!qr.hidden)afficherMessageQR('Renouvellement du QR…');
    renouvelerQR();
   }else{
    $('#qrt').textContent=Math.ceil((expiration-Date.now())/1000)+' s';
   }
  },1000);
  suivi=setInterval(actualiserPresences,2000);
 }
 formulaire.onsubmit=async e=>{
  e.preventDefault();
  if(lancer.disabled)return;
  const champs=formulaire.elements, principale=champs.filiere.value, seconde=champs.filiere2.value;
  erreurSeance.textContent='';
  if(principale===seconde){
   erreurSeance.textContent='Choisissez deux filières différentes.';
   champs.filiere2.focus();
   return;
  }
  if(champs.fin.value<=champs.debut.value){
   erreurSeance.textContent='L’heure de fin doit suivre l’heure de début.';
   champs.fin.focus();
   return;
  }
  lancer.disabled=true;
  lancer.textContent='Lancement…';
  const r=await api('/api/seances',{filieres:[principale,seconde].filter(Boolean),date:champs.date.value,debut:champs.debut.value,fin:champs.fin.value});
  lancer.textContent='Lancer la séance';
  if(!r.ok){
   actualiserBouton();
   erreurSeance.textContent=r.erreur||'Création impossible. Réessayez.';
   return;
  }
  ouvrirSeance(r.seance);
  $('#teacher-stage-title').focus();
 };
 boutonProjection.onclick=()=>{
  projection.append(projet);
  boutonProjection.hidden=true;
  projection.showModal();
 };
 projection.onclose=()=>{
  if(document.fullscreenElement===projection)document.exitFullscreen().catch(()=>{});
  zoneQR.prepend(projet);
  boutonProjection.hidden=qr.hidden;
  if(!boutonProjection.hidden)boutonProjection.focus({preventScroll:true});
 };
 pleinEcran.hidden=!document.fullscreenEnabled;
 pleinEcran.onclick=async()=>{
  try{
   if(document.fullscreenElement===projection)await document.exitFullscreen();
   else await projection.requestFullscreen();
  }catch(e){toast('Le plein écran est indisponible.','bad')}
 };
 projection.addEventListener('fullscreenchange',()=>{
  pleinEcran.textContent=document.fullscreenElement===projection?'Quitter le plein écran':'Plein écran';
 });
 terminer.onclick=async()=>{
  if(!sid||terminer.disabled)return;
  terminer.disabled=true;
  const id=sid;
  const r=await api('/api/seances/'+id+'/terminer',{});
  terminer.disabled=false;
  if(r.ok&&(!sid||sid===id))cloturer(r.absents);
  else if(id===sid)toast(r.erreur||'Impossible de terminer','bad');
 };
 $('#seuilF').onsubmit=async e=>{
  e.preventDefault();
  const bouton=e.submitter, retour=$('#ok');
  if(bouton)bouton.disabled=true;
  retour.classList.remove('bad');
  retour.textContent='Enregistrement…';
  const r=await api('/api/seuil',{heures:+$('#seuil').value});
  retour.classList.toggle('bad',!r.ok);
  retour.textContent=r.ok?'Seuil enregistré.':r.erreur||'Impossible d’enregistrer le seuil.';
  if(bouton)bouton.disabled=false;
 };
 const maintenant=new Date();
 const annee=maintenant.getFullYear(), mois=maintenant.getMonth()+1, jour=maintenant.getDate();
 formulaire.elements.date.value=[annee,mois,jour].map(n=>String(n).padStart(2,'0')).join('-');
 lancer.disabled=true;
 api('/api/seances/en-cours',undefined,'GET').then(r=>{
  if(r.ok&&r.seance)ouvrirSeance(r.seance);
  else{changerEtat('idle',r.ok?'En attente':'État indisponible');actualiserBouton()}
 });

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
   const matricule=absence.matricule||'—';
   const valeurs=[absence.date,absence.horaire,absence.etudiant,matricule,nombreFR(absence.heures)+' h'];
   const details=[absence.horaire,'',matricule,'',''];
   for(const [index,valeur] of valeurs.entries()){
    const cellule=document.createElement('td');
    cellule.textContent=valeur;
    if(details[index]){
     const detail=document.createElement('small');
     detail.textContent=details[index];
     cellule.append(detail);
    }
    ligne.append(cellule);
   }
   tableau.append(ligne);
  }
  if(!r.historique.length){
   const ligne=document.createElement('tr'),cellule=document.createElement('td');
   cellule.colSpan=5;cellule.textContent='Aucune absence.';
   ligne.append(cellule);tableau.append(ligne);
  }
  $('#ens-navigation').hidden=r.pages<=1;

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
 const roles={etudiant:'Étudiant',enseignant:'Enseignant',administrateur:'Administrateur'};
 const fmt=new Intl.NumberFormat('fr-FR');
 const pourcentage=n=>fmt.format(n)+' %';
 const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
 const normaliser=s=>String(s??'').normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase();
 const call=async(...args)=>{const r=await api(...args);if(r.status===401)location.href='/connexion';return r};
 const vide=(colonnes,texte)=>`<tr><td colspan="${colonnes}">${esc(texte)}</td></tr>`;
 const uf=$('#uf'), ff=$('#ff'), champs=uf.elements, champsF=ff.elements;
 const dialogueU=$('#admin-user-dialog'), dialogueF=$('#admin-filiere-dialog');
 const erreurU=$('#admin-user-error'), erreurF=$('#admin-filiere-error');
 const boutonU=$('#usave'), boutonF=$('#fsave');
 const recherche=$('#admin-user-search'), choixRole=$('#admin-user-role');
 let comptes=[], filieres=[], editU,editF,pageU=1,pageH=1,requeteH=0,minuteurH;
 const tailleU=12, tailleH=50;

 const tabs=$$('[data-tab]');
 function afficherOnglet(tab){
  for(const bouton of tabs){
   const actif=bouton===tab;
   bouton.setAttribute('aria-selected',actif);
   bouton.tabIndex=actif?0:-1;
   document.getElementById(bouton.dataset.tab).hidden=!actif;
  }
  if(tab.dataset.tab==='t-hist')chargerHistorique();
  if(tab.dataset.tab==='t-stat')chargerStats();
 }
 for(const [i,tab] of tabs.entries()){
  tab.onclick=()=>afficherOnglet(tab);
  tab.onkeydown=e=>{
   const pas={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1};
   const cible=e.key==='Home'?tabs[0]:e.key==='End'?tabs.at(-1):pas[e.key]?tabs[(i+pas[e.key]+tabs.length)%tabs.length]:null;
   if(!cible)return;
   e.preventDefault();
   afficherOnglet(cible);
   cible.focus();
  };
 }

 function afficherComptes(){
  const q=normaliser(recherche.value.trim());
  const trouves=comptes.filter(u=>(!choixRole.value||u.role===choixRole.value)
   && normaliser(`${u.prenom} ${u.nom} ${u.nom} ${u.prenom} ${u.email} ${u.matricule??''}`).includes(q));
  const pages=Math.max(1,Math.ceil(trouves.length/tailleU));
  pageU=Math.min(pageU,pages);
  $('#admin-user-count').textContent=fmt.format(trouves.length)+' compte'+(trouves.length===1?'':'s');
  const liste=trouves.slice((pageU-1)*tailleU,pageU*tailleU);
  $('#ub').innerHTML=liste.map(u=>{
   const nom=`${u.prenom} ${u.nom}`, initiales=(u.prenom[0]||'')+(u.nom[0]||'');
   return `<tr><th scope="row"><div class="admin-identity"><span class="admin-avatar" aria-hidden="true">${esc(initiales.toUpperCase())}</span><div>${esc(nom)}<small>${esc(u.email)}</small>${u.matricule?`<small>${esc(u.matricule)}</small>`:''}${u.filiere?`<small class="admin-mobile">${esc(u.filiere)}</small>`:''}</div></div></th>
    <td><span class="admin-tag">${esc(roles[u.role])}</span>${u.role==='etudiant'?`<small>${u.visage?'Visage enregistré':'Visage à enregistrer'}</small>`:''}</td><td>${esc(u.filiere||'—')}</td>
    <td><div class="admin-actions"><button type="button" data-e="${u.id}" aria-label="Modifier ${esc(nom)}">Modifier</button>${u.role==='etudiant'&&u.visage?`<button type="button" data-v="${u.id}" aria-label="Réinitialiser le visage de ${esc(nom)}">Réinit. visage</button>`:''}
    <button type="button" class="admin-danger" data-u="${u.id}" aria-label="Supprimer le compte de ${esc(nom)}">Supprimer</button></div></td></tr>`;
  }).join('')||vide(4,'Aucun compte pour cette recherche.');
  $('#admin-user-pages').hidden=pages<=1;
  $('#admin-user-page').textContent=`Page ${pageU} / ${pages}`;
  $('#admin-user-prev').disabled=pageU<=1;
  $('#admin-user-next').disabled=pageU>=pages;
 }
 async function chargerComptes(){
  const r=await call('/api/admin/utilisateurs',undefined,'GET');
  if(!r.ok){$('#ub').innerHTML=vide(4,r.erreur||'Impossible de charger les comptes.');return}
  comptes=r.utilisateurs;
  afficherComptes();
 }
 recherche.oninput=choixRole.onchange=()=>{pageU=1;afficherComptes()};
 $('#admin-user-prev').onclick=()=>{pageU--;afficherComptes()};
 $('#admin-user-next').onclick=()=>{pageU++;afficherComptes()};

 function roleUI(){
  const etudiant=champs.r.value==='etudiant';
  for(const libelle of $$('.etu',uf))libelle.hidden=!etudiant;
  champs.m.required=champs.f.required=etudiant;
 }
 function ouvrirCompte(compte, declencheur=$('#addU')){
  editU=compte;
  uf.reset();
  erreurU.textContent='';
  champs.r.disabled=Boolean(compte);
  if(compte){
   champs.p.value=compte.prenom;
   champs.n.value=compte.nom;
   champs.e.value=compte.email;
   champs.r.value=compte.role;
   champs.m.value=compte.matricule||'';
   champs.f.value=compte.filiere||'';
  }
  roleUI();
  $('#admin-user-title').textContent=compte?'Modifier le compte':'Ajouter un compte';
  boutonU.textContent=compte?'Enregistrer':'Créer le compte';
  $('#pwl').textContent=compte?'Laissez ce champ vide pour conserver le mot de passe actuel.':'Facultatif. Un mot de passe temporaire sera généré si le champ reste vide.';
  dialogueU.onclose=()=>declencheur.focus({preventScroll:true});
  dialogueU.showModal();
 }
 $('#addU').onclick=()=>ouvrirCompte();
 champs.r.onchange=roleUI;
 $('#ucancel').onclick=()=>dialogueU.close();
 dialogueU.oncancel=e=>{if(boutonU.disabled)e.preventDefault()};
 function masquerMotDePasse(){
  $('#pw').hidden=true;
  $('#admin-credential').replaceChildren();
 }
 $('#admin-dismiss').onclick=()=>{masquerMotDePasse();$('#addU').focus()};
 uf.onsubmit=async e=>{
  e.preventDefault();
  const annuler=$('#ucancel');
  erreurU.textContent='';
  boutonU.disabled=annuler.disabled=true;
  const body={prenom:champs.p.value,nom:champs.n.value,email:champs.e.value,role:champs.r.value,
   matricule:champs.m.value,filiere:champs.f.value,password:champs.pw.value};
  const r=editU?await call('/api/admin/utilisateurs/'+editU.id,body,'PUT'):await call('/api/admin/utilisateurs',body);
  boutonU.disabled=annuler.disabled=false;
  if(!r.ok){erreurU.textContent=r.erreur||'Enregistrement impossible.';return}
  dialogueU.close();
  if(r.mot_de_passe_temporaire){
   const bloc=$('#admin-credential'), code=document.createElement('code');
   code.textContent=r.mot_de_passe_temporaire;
   bloc.replaceChildren(`Mot de passe temporaire pour ${r.utilisateur.email} : `,code,' À transmettre à l’utilisateur.');
   $('#pw').hidden=false;
  }
  toast(editU?'Compte modifié':'Compte créé','ok');
  await Promise.all([chargerComptes(),chargerFilieres(),chargerStats()]);
  const bouton=$(`#ub [data-e="${r.utilisateur.id}"]`)||$('#addU');
  if(!$('#t-users').hidden)bouton.focus({preventScroll:true});
 };
 $('#ub').onclick=async e=>{
  const bouton=e.target.closest('button');
  if(!bouton)return;
  const t=bouton.dataset, compte=comptes.find(u=>String(u.id)===(t.e||t.v||t.u));
  if(!compte)return;
  if(t.e){ouvrirCompte(compte,bouton);return}
  const nom=`${compte.prenom} ${compte.nom}`;
  if(!confirm(t.v?`Réinitialiser le visage de ${nom} ? L’étudiant devra enregistrer à nouveau son visage.`:`Supprimer le compte de ${nom} ?`))return;
  bouton.disabled=true;
  const r=await call(`/api/admin/utilisateurs/${compte.id}`+(t.v?'/visage':''),undefined,'DELETE');
  bouton.disabled=false;
  if(!r.ok){toast(r.erreur||'Action impossible.','bad');return}
  toast(t.v?'Visage réinitialisé':'Compte supprimé','ok');
  await Promise.all([chargerComptes(),chargerFilieres(),chargerStats()]);
  if(!$('#t-users').hidden)($(`#ub [data-e="${compte.id}"]`)||$('#addU')).focus({preventScroll:true});
 };

 async function chargerFilieres(){
  const r=await call('/api/admin/filieres',undefined,'GET');
  if(!r.ok){$('#fb').innerHTML=vide(3,r.erreur||'Impossible de charger les filières.');return}
  filieres=r.filieres;
  $('#admin-filiere-count').textContent=fmt.format(filieres.length)+' filière'+(filieres.length===1?'':'s');
  $('#fb').innerHTML=filieres.map(f=>`<tr><th scope="row"><span class="admin-tag">${esc(f.code)}</span> ${esc(f.nom)}</th><td>${fmt.format(f.etudiants)}</td><td><div class="admin-actions">
   <button type="button" data-fe="${f.id}" aria-label="Modifier la filière ${esc(f.code)}">Modifier</button><button type="button" class="admin-danger" data-f="${f.id}" aria-label="Supprimer la filière ${esc(f.code)}">Supprimer</button></div></td></tr>`).join('')||vide(3,'Aucune filière.');
  for(const [select,libelle] of [[$('#hf'),'Toutes les filières'],[champs.f,'Choisir une filière']]){
   const selection=select.value;
   select.replaceChildren(new Option(libelle,''),...filieres.map(f=>new Option(`${f.code} · ${f.nom}`,f.code)));
   if(filieres.some(f=>f.code===selection))select.value=selection;
  }
 }
 function ouvrirFiliere(filiere, declencheur=$('#admin-add-filiere')){
  editF=filiere;
  ff.reset();
  erreurF.textContent='';
  if(filiere){champsF.c.value=filiere.code;champsF.n.value=filiere.nom}
  $('#admin-filiere-title').textContent=filiere?'Modifier la filière':'Ajouter une filière';
  boutonF.textContent=filiere?'Enregistrer':'Ajouter la filière';
  dialogueF.onclose=()=>declencheur.focus({preventScroll:true});
  dialogueF.showModal();
 }
 const ajouterF=$('#admin-add-filiere');
 ajouterF.onclick=()=>ouvrirFiliere();
 $('#fcancel').onclick=()=>dialogueF.close();
 dialogueF.oncancel=e=>{if(boutonF.disabled)e.preventDefault()};
 ff.onsubmit=async e=>{
  e.preventDefault();
  const annuler=$('#fcancel');
  erreurF.textContent='';
  boutonF.disabled=annuler.disabled=true;
  const body={code:champsF.c.value,nom:champsF.n.value};
  const r=editF?await call('/api/admin/filieres/'+editF.id,body,'PUT'):await call('/api/admin/filieres',body);
  boutonF.disabled=annuler.disabled=false;
  if(!r.ok){erreurF.textContent=r.erreur||'Enregistrement impossible.';return}
  dialogueF.close();
  toast(editF?'Filière modifiée':'Filière ajoutée','ok');
  await Promise.all([chargerFilieres(),chargerComptes()]);
  if(!$('#t-fil').hidden)($(`#fb [data-fe="${r.filiere.id}"]`)||ajouterF).focus({preventScroll:true});
 };
 $('#fb').onclick=async e=>{
  const bouton=e.target.closest('button');
  if(!bouton)return;
  const t=bouton.dataset, filiere=filieres.find(f=>String(f.id)===(t.fe||t.f));
  if(!filiere)return;
  if(t.fe){ouvrirFiliere(filiere,bouton);return}
  if(!confirm(`Supprimer la filière ${filiere.code} ?`))return;
  bouton.disabled=true;
  const r=await call('/api/admin/filieres/'+filiere.id,undefined,'DELETE');
  bouton.disabled=false;
  if(!r.ok){toast(r.erreur||'Suppression impossible.','bad');return}
  toast('Filière supprimée','ok');
  await Promise.all([chargerFilieres(),chargerComptes()]);
  if(!$('#t-fil').hidden)ajouterF.focus({preventScroll:true});
 };

 function filtresHistorique(){
  const p=new URLSearchParams();
  for(const [id,cle] of [['hq','q'],['hf','filiere'],['hs','statut'],['hd1','du'],['hd2','au']]){
   const valeur=document.getElementById(id).value.trim();
   if(valeur)p.set(cle,valeur);
  }
  return p;
 }
 const historique=$('#hb'), erreurH=$('#admin-history-error'), csv=$('#csv');
 async function chargerHistorique(){
  const requete=++requeteH, params=filtresHistorique();
  erreurH.hidden=true;
  if(params.get('du')&&params.get('au')&&params.get('du')>params.get('au')){
   historique.innerHTML=vide(4,'Sélectionnez une période valide.');
   erreurH.textContent='La date de début doit précéder ou correspondre à la date de fin.';
   historique.setAttribute('aria-busy','false');
   erreurH.hidden=false;
   csv.disabled=$('#hprev').disabled=$('#hnext').disabled=true;
   $('#hp').textContent='';
   return;
  }
  csv.disabled=false;
  params.set('page',pageH);
  params.set('limit',tailleH);
  historique.setAttribute('aria-busy','true');
  const r=await call('/api/admin/historique?'+params,undefined,'GET');
  if(requete!==requeteH)return;
  historique.setAttribute('aria-busy','false');
  if(!r.ok){erreurH.textContent=r.erreur||'Impossible de charger l’historique.';erreurH.hidden=false;return}
  const pages=Math.max(1,Math.ceil(r.total/tailleH));
  if(pageH>pages){pageH=pages;chargerHistorique();return}
  historique.innerHTML=r.lignes.map(h=>`<tr><th scope="row">${esc(h.date)}<small>${esc(h.seance)}</small></th><td>${esc(h.etudiant)}${h.matricule?`<small>${esc(h.matricule)}</small>`:''}<small class="admin-mobile">${esc(h.filiere)}</small></td>
   <td>${esc(h.filiere)}</td><td><span class="admin-tag ${h.statut==='absent'?'bad':'good'}">${h.statut==='absent'?'Absent':'Présent'}</span></td></tr>`).join('')||vide(4,'Aucun résultat pour ces filtres.');
  $('#hp').textContent=`Page ${pageH} / ${pages} · ${fmt.format(r.total)} résultat${r.total===1?'':'s'}`;
  $('#hprev').disabled=pageH<=1;
  $('#hnext').disabled=pageH>=pages;
 }
 const rechargerH=()=>{
  pageH=1;
  requeteH++;
  $('#hprev').disabled=$('#hnext').disabled=true;
  clearTimeout(minuteurH);
  minuteurH=setTimeout(chargerHistorique,200);
 };
 $('#hq').oninput=rechargerH;
 for(const id of ['hf','hs','hd1','hd2'])document.getElementById(id).onchange=rechargerH;
 $('#hprev').onclick=()=>{pageH--;chargerHistorique()};
 $('#hnext').onclick=()=>{pageH++;chargerHistorique()};
 csv.onclick=()=>{location.href='/api/admin/historique.csv?'+filtresHistorique()};

 async function chargerStats(){
  const resume=$('#kpis'), erreur=$('#admin-metric-error');
  const r=await call('/api/admin/statistiques',undefined,'GET');
  resume.setAttribute('aria-busy','false');
  erreur.hidden=r.ok;
  if(!r.ok){
   erreur.textContent=r.erreur||'Impossible de charger les indicateurs.';
   const message='<p>Statistiques indisponibles.</p>';
   $('#tr').innerHTML=$('#sb').innerHTML=message;
   return;
  }
  const k=r.kpis;
  const valeurs=[fmt.format(k.etudiants),fmt.format(k.seances_mois),k.taux_absence_moyen==null?'—':pourcentage(k.taux_absence_moyen),fmt.format(k.alertes_seuil)];
  $$('dd',resume).forEach((champ,i)=>champ.textContent=valeurs[i]);
  $('#sb').innerHTML=r.par_filiere.filter(f=>f.total).map(f=>`<div class="admin-rate"><span title="${esc(f.nom)}">${esc(f.code)}</span><meter min="0" max="100" value="${Number(f.taux)}" aria-label="Taux d’absence ${esc(f.code)}"></meter><b>${pourcentage(f.taux)}</b></div>`).join('')||'<p>Aucune donnée par filière.</p>';
  const semaines=r.hebdo;
  if(!semaines.length){$('#tr').innerHTML='<p>Aucune séance terminée sur la période.</p>';return}
  const dateFR=s=>s.slice(8,10)+'/'+s.slice(5,7);
  const dates=semaines.map(s=>Date.parse(s.semaine));
  const duree=dates.at(-1)-dates[0];
  const x=i=>duree?38+(dates[i]-dates[0])*344/duree:210, y=t=>116-t*.98;
  const points=semaines.map((s,i)=>`${x(i)},${y(s.taux)}`).join(' ');
  const description=semaines.map(s=>`${dateFR(s.semaine)} : ${pourcentage(s.taux)}`).join(' · ');
  $('#tr').innerHTML=`<svg viewBox="0 0 420 146" class="admin-chart" role="img" aria-label="${esc(description)}">
   ${[0,50,100].map(t=>`<path d="M34 ${y(t)}H398" class="gridline"/><text x="0" y="${y(t)+4}">${t} %</text>`).join('')}
   <polyline points="${points}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round"/>
   ${semaines.map((s,i)=>`<circle cx="${x(i)}" cy="${y(s.taux)}" r="4" fill="currentColor"><title>${dateFR(s.semaine)} · ${pourcentage(s.taux)}</title></circle>`).join('')}
   <text x="${x(0)}" y="139" text-anchor="${semaines.length===1?'middle':'start'}">${dateFR(semaines[0].semaine)}</text>
   ${semaines.length>1?`<text x="${x(semaines.length-1)}" y="139" text-anchor="end">${dateFR(semaines.at(-1).semaine)}</text>`:''}
   </svg>`;
 }
 chargerComptes();
 chargerFilieres();
 chargerStats();
}};
(pages[document.body.dataset.page]||(()=>{}))();
