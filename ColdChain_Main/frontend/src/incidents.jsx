// Liste des incidents, page d'un incident et conversation de l'équipe pendant l'incident.
import React, {useCallback, useEffect, useRef, useState} from "react";
import {Link, date, duration, number, send, token} from "./common.jsx";

const stateOf = item => item.ended ? "Terminé" : item.acked_at ? "Pris en charge" : "Ouvert";
const tone = item => item.destroyed ? "alert" : item.ended ? "done" : item.acked_at ? "offline" : "alert";
const State = ({item}) => <span className={"status small "+tone(item)}>{item.destroyed ? "Réactifs compromis" : stateOf(item)}</span>;

export function IncidentTable({incidents}) {
  if (!incidents.length) return <section><p>Aucun incident enregistré.</p></section>;
  return <section className="scroll"><table><thead><tr><th>Incident</th><th>Type</th><th>Début</th><th>Durée</th><th>Maximum</th><th>État</th></tr></thead><tbody>
    {incidents.map(i => <tr key={i.id}><td><Link to={"/incidents/"+i.id+"/"}>#{i.id}</Link></td><td>{i.kind_label}</td><td>{date(i.started)}</td>
      <td>{duration(i.minutes)}</td><td>{i.peak == null ? "—" : number(i.peak)+" °C"}</td><td><State item={i}/></td></tr>)}
  </tbody></table></section>;
}

export function IncidentList() {
  const [page,setPage] = useState(0), [kind,setKind] = useState(""), [data,setData] = useState(null), [error,setError] = useState("");
  useEffect(() => {
    let stopped = false;
    const load = () => send("GET", "/api/incidents/?"+new URLSearchParams({page,kind}))
      .then(d => {if(!stopped){setData(d);setError("");}}).catch(e => !stopped && setError(e.message));
    load(); const timer = setInterval(load, 5000);
    return () => {stopped = true; clearInterval(timer);};
  }, [page,kind]);
  return <><h1>Incidents</h1>{error && <p role="alert">{error}</p>}
    {data ? <><label>Type <select value={kind} onChange={e=>{setKind(e.target.value);setPage(0);}}><option value="">Tous</option>
      {data.kinds.map(k => <option key={k.value} value={k.value}>{k.label}</option>)}</select></label>
      <IncidentTable incidents={data.incidents}/>
      <p>{data.count} incident(s) · Page {page+1} <button disabled={!page} onClick={()=>setPage(page-1)}>Précédente</button> <button disabled={(page+1)*data.page_size>=data.count} onClick={()=>setPage(page+1)}>Suivante</button></p></>
    : <p>Chargement…</p>}</>;
}

// On écrit seulement pendant l'incident ; ensuite la conversation reste lisible.
function Chat({incident, open, user}) {
  const [messages,setMessages] = useState([]), [text,setText] = useState(""), [error,setError] = useState("");
  const last = useRef(0), box = useRef(null), loading = useRef(false);
  const load = useCallback(async () => {
    if (loading.current) return;
    loading.current = true;
    try {
      const data = await send("GET", "/api/chat/?"+new URLSearchParams({incident, after:last.current}));
      if (data.messages.length) {
        last.current = data.messages[data.messages.length-1].id;
        setMessages(old => [...old, ...data.messages].slice(-200));
      }
    } catch(e) { /* le prochain passage réessaie */ } finally { loading.current = false; }
  }, [incident]);
  useEffect(() => {
    load();
    if (!open) return undefined;
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [load, open]);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [messages]);
  async function submit(event) {
    event.preventDefault();
    try { await send("POST", "/api/chat/", {text, incident}); setText(""); setError(""); load(); }
    catch(e) { setError(e.message); }
  }
  return <section><h2>Conversation de l’équipe</h2>
    <div ref={box} className="chat">
      {messages.length===0 && <p className="hint">{open ? "Aucun message. Écrivez à l’équipe pour coordonner l’intervention." : "Aucun message pendant cet incident."}</p>}
      {messages.map(m => <div key={m.id} className={m.author===user ? "bubble mine" : "bubble"}><small><b>{m.author}</b>{m.level ? " · niveau "+m.level : ""} · {date(m.at)}</small><br/>{m.text}</div>)}
    </div>
    {open ? <form onSubmit={submit}><input className="grow" aria-label="Message à l’équipe" placeholder="Message à l’équipe" required maxLength="1000" value={text} onChange={e=>setText(e.target.value)}/> <button className="primary">Envoyer</button></form>
      : <p className="hint">Conversation fermée : l’incident est terminé.</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}

function Tracking({a, mine, open, refresh}) {
  const call = (action, body) => fetch("/api/alarms/"+a.id+"/"+action+"/", {
    method:"POST", headers:{"X-CSRFToken":token(),"Content-Type":"application/json"}, body:JSON.stringify(body || {})});
  // Ouvrir l’alerte sur le tableau de bord compte comme « vue » pour son destinataire.
  useEffect(() => { if (mine && open && !a.seen_at) call("seen").then(refresh); }, [a.id, a.seen_at, mine, open]);
  return <div className="track">
    <p>{a.pushes ? a.pushes+" envoi(s)" : "Aucun envoi"}{a.rang_at && " · reçue "+date(a.rang_at)}{a.seen_at && " · vue "+date(a.seen_at)}
      {a.acked_at && " · prise en charge "+date(a.acked_at)}{a.ack_note && " · note : "+a.ack_note}</p>
  </div>;
}

// Même lecture que dans une messagerie : ✓ envoyée, ✓✓ reçue par le téléphone, ✓✓ bleu vue par la personne.
const RECEPTION = {
  acked:["✓✓","Prise en charge","seen"], seen:["✓✓","Vue","seen"], received:["✓✓","Reçue par le téléphone","received"],
  sent:["✓","Envoyée, pas encore reçue","waiting"], sending:["…","Envoi en cours","waiting"],
  failed:["✗","Échec de l’envoi","waiting"], none:["✗","Aucun téléphone enregistré","waiting"]};

function Reception({rows, open}) {
  if (!rows.length) return null;
  return <section><h2>Qui a reçu l’alerte ?</h2><ul className="reception">{rows.map(r => {
    const [tick,text,tone] = RECEPTION[r.state], missing = tone==="waiting";
    return <li key={r.alert} className={tone}><b className="tick" aria-hidden="true">{tick}</b>
      <span><b>{r.name || r.recipient}</b> · niveau {r.level}<br/>{text}{!missing && " · "+date(r.at)}
        {missing && open && <><br/><small>{r.state==="sent" ? "Téléphone éteint ou sans réseau ? " : ""}{r.phone ? <>Appeler <a href={"tel:"+r.phone.replace(/[^+\d]/g,"")}>{r.phone}</a></> : "Aucun numéro enregistré."}</small></>}</span></li>;
  })}</ul></section>;
}

function Excursion({item}) {
  if (item.excursion_minutes == null) return null;
  const left = item.limit_minutes-item.excursion_minutes;
  return <div className="excursion"><p>Hors plage pendant <b>{duration(item.excursion_minutes)}</b>
    {!item.ended && left > 0 && <> · il reste <b>{duration(left)}</b> avant la perte des réactifs</>}</p>
    <progress aria-label="Durée hors plage" max={item.limit_minutes} value={Math.min(item.excursion_minutes,item.limit_minutes)}/></div>;
}

function IncidentCard({item, refresh, user}) {
  const [message,setMessage] = useState(""), [note,setNote] = useState("");
  const [error,setError] = useState("");
  async function post(event, action, body, clear) {
    event.preventDefault();
    try {
      const response = await fetch("/incidents/"+item.id+"/"+action+"/", {
        method:"POST", headers:{"X-CSRFToken":token()}, body:new URLSearchParams(body)
      });
      if (!response.ok) throw Error((await response.json()).error);
      clear(""); setError(""); refresh();
    } catch(e) { setError(e.message); }
  }
  return <section className={item.destroyed ? "destroyed" : ""}>
        {item.destroyed && <strong>Réactifs compromis : plus de 10 h hors plage</strong>}
    <p>{item.cause}</p><p>Début {date(item.started)} · Fin {item.ended ? date(item.ended) : "en cours"} · {item.minutes} min</p>
    <Excursion item={item}/>
    <p>{item.peak != null && <>Maximum {number(item.peak)} °C · </>}{item.samples} mesure(s) · {item.notifications} rappel(s) · niveau {item.level} atteint</p>
    {!item.ended && (item.acked_at ? <p>Pris en charge par <b>{item.acked_by}</b> à {date(item.acked_at)}. Les rappels reprennent après 2 h si le problème dure.</p>
      : <form onSubmit={e=>post(e,"ack",{note},setNote)}><button className="primary">Je prends en charge</button> <label>Note (facultative) <input maxLength="1000" value={note} onChange={e=>setNote(e.target.value)}/></label></form>)}
    {item.alerts.map(a => <div key={a.id}><p><b>{a.recipient}{a.recipient===user ? " (vous)" : ""}</b> · {date(a.sent)} · {a.message}</p>
      <Tracking a={a} mine={a.recipient===user} open={!item.ended} refresh={refresh}/></div>)}
    {item.deliveries.length > 0 && <details><summary>Envois Gmail, Telegram et téléphone ({item.deliveries.length})</summary>
      {item.deliveries.map(d => <p key={d.id}><b>{d.channel} · {d.recipient}</b> · {d.status} · {date(d.finished || d.created)}
        <br/>{d.message}{d.error && <span> · {d.error}</span>}</p>)}
    </details>}
    {item.actions.map((a,i) => <p key={i}><b>{a.author}</b> · {date(a.at)} · {a.closed ? "Fin" : "Intervention"} · {a.message}</p>)}
    <form onSubmit={e=>post(e,"actions",{message},setMessage)}><label>Intervention <input required maxLength="2000" value={message} onChange={e=>setMessage(e.target.value)}/></label> <button>Enregistrer</button></form>
    {!item.ended && <p className="hint">L’incident se termine automatiquement au retour à la normale.</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}

export function IncidentPage({id, user}) {
  const [item,setItem] = useState(null), [error,setError] = useState("");
  const load = useCallback(() => send("GET", "/api/incidents/"+id+"/").then(d => {setItem(d);setError("");})
    .catch(() => setError("Incident introuvable ou serveur indisponible.")), [id]);
  useEffect(() => { load(); const timer = setInterval(load, 5000); return () => clearInterval(timer); }, [load]);
  return <><p><Link to="/incidents/">← Tous les incidents</Link></p>
    <h1>Incident #{id}{item && <State item={item}/>}</h1>{error && <p role="alert">{error}</p>}
    {item && <><p>{item.kind_label}</p><Reception rows={item.reception} open={!item.ended}/><IncidentCard item={item} user={user} refresh={load}/>
      <Chat incident={id} open={!item.ended} user={user}/></>}</>;
}
