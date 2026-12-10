import React, {useEffect, useRef, useState} from "react";
import {createRoot} from "react-dom/client";
import ApexCharts from "apexcharts";

const date = value => new Date(value).toLocaleString("fr-FR");
const number = value => value == null ? "—" : value.toLocaleString("fr-FR");
const token = () => document.querySelector("[name=csrfmiddlewaretoken]").value;

function Chart({rows, field, label, color}) {
  const host = useRef(null);
  useEffect(() => {
    const chart = new ApexCharts(host.current, {
      chart: {type: "line", height: 220, animations: {enabled:false}, toolbar: {show:false}},
      colors:[color], stroke:{width:3}, markers:{size:3}, noData:{text:"Aucune mesure"},
      series:[{name:label, data:rows.map(r => [Date.parse(r.date),r[field]])}],
      xaxis:{type:"datetime", labels:{datetimeUTC:false}}, tooltip:{x:{format:"dd/MM HH:mm"}}
    });
    chart.render();
    return () => chart.destroy();
  }, [rows,field]);
  return <section><h3>{label}</h3><div ref={host}/></section>;
}

function Tracking({a, mine, open, refresh}) {
  const [note,setNote] = useState(""), [error,setError] = useState("");
  const call = (action, body) => fetch("/api/alarms/"+a.id+"/"+action+"/", {
    method:"POST", headers:{"X-CSRFToken":token(),"Content-Type":"application/json"}, body:JSON.stringify(body || {})});
  // Ouvrir l’alerte sur le tableau de bord compte comme « vue » pour son destinataire.
  useEffect(() => { if (mine && open && !a.seen_at) call("seen").then(refresh); }, [a.id, a.seen_at, mine, open]);
  async function acknowledge(event) {
    event.preventDefault();
    const response = await call("ack", {note});
    if (!response.ok) {setError("Acquittement impossible."); return;}
    setNote(""); setError(""); refresh();
  }
  return <div className="track">
    <p>Téléphone : {a.pushes ? a.pushes+" envoi(s) au service push" : "aucun envoi (pas de téléphone enregistré)"}
      {" · "}{a.rang_at ? "réception confirmée à "+date(a.rang_at) : "réception non confirmée"}
      {" · "}{a.seen_at ? "vue à "+date(a.seen_at) : "pas encore vue"}
      {" · "}{a.acked_at ? "acquittée à "+date(a.acked_at) : "pas encore acquittée"}
      {a.ack_note && <> · note : {a.ack_note}</>}</p>
    {mine && open && !a.acked_at && <form onSubmit={acknowledge}><label>Note (facultative) <input maxLength="1000" value={note} onChange={e=>setNote(e.target.value)}/></label> <button>J’ai vu l’alerte : acquitter</button></form>}
    {error && <p role="alert">{error}</p>}
  </div>;
}

function Chat() {
  const [messages,setMessages] = useState([]), [text,setText] = useState(""), [error,setError] = useState("");
  const last = useRef(0), box = useRef(null);
  useEffect(() => {
    let stopped = false;
    async function load() {
      try {
        const response = await fetch("/api/chat/?after="+last.current);
        if (!response.ok || stopped) return;
        const data = await response.json();
        if (data.messages.length) {
          last.current = data.messages[data.messages.length-1].id;
          setMessages(old => [...old, ...data.messages].slice(-200));
        }
      } catch(e) {}
    }
    load(); const timer = setInterval(load, 4000);
    return () => {stopped = true; clearInterval(timer);};
  }, []);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [messages]);
  async function send(event) {
    event.preventDefault();
    const response = await fetch("/api/chat/", {method:"POST", headers:{"X-CSRFToken":token(),"Content-Type":"application/json"}, body:JSON.stringify({text})});
    if (!response.ok) {setError("Message non envoyé."); return;}
    setText(""); setError("");
  }
  return <section><h3>Conversation de l’équipe</h3>
    <div ref={box} style={{maxHeight:260,overflowY:"auto"}}>
      {messages.length===0 && <p>Aucun message.</p>}
      {messages.map(m => <p key={m.id}><b>{m.author}{m.level ? " (opérateur "+m.level+")" : ""}</b> · {date(m.at)}<br/>{m.text}</p>)}
    </div>
    <form onSubmit={send}><label>Message <input required maxLength="1000" value={text} onChange={e=>setText(e.target.value)}/></label> <button>Envoyer</button></form>
    {error && <p role="alert">{error}</p>}
  </section>;
}

function Incident({item, refresh, user}) {
  const [message,setMessage] = useState("");
  const [error,setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    const close = event.nativeEvent.submitter.value;
    try {
      const response = await fetch("/incidents/"+item.id+"/actions/", {
        method:"POST", headers:{"X-CSRFToken":token()}, body:new URLSearchParams({message,close})
      });
      if (!response.ok) throw Error((await response.json()).error);
      setMessage(""); setError(""); refresh();
    } catch(e) { setError(e.message); }
  }
  return <section className={item.destroyed ? "destroyed" : ""}>
    <h3>Incident #{item.id} · {item.ended ? "Clôturé" : "Ouvert"}</h3>
    {item.destroyed && <strong>Produits considérés comme détruits selon la règle de l’exercice</strong>}
    <p>{item.cause}</p><p>Début {date(item.started)} · Fin {item.ended ? date(item.ended) : "en cours"} · {item.minutes} min</p>
    <p>Maximum {number(item.peak)} °C · {item.samples} mesure(s) · {item.alerts.length} alerte(s)</p>
    {item.alerts.map(a => <div key={a.level}><p><b>{a.recipient}{a.recipient===user ? " (vous)" : ""}</b> · {date(a.sent)} · {a.message}</p>
      <Tracking a={a} mine={a.recipient===user} open={!item.ended} refresh={refresh}/></div>)}
    {item.deliveries.length > 0 && <details><summary>Envois Gmail, Telegram et téléphone ({item.deliveries.length})</summary>
      {item.deliveries.map(d => <p key={d.id}><b>{d.channel} · {d.recipient}</b> · {d.status} · {date(d.finished || d.created)}
        <br/>{d.message}{d.error && <span> · {d.error}</span>}</p>)}
    </details>}
    {item.actions.map((a,i) => <p key={i}><b>{a.author}</b> · {date(a.at)} · {a.closed ? "Clôture" : "Intervention"} · {a.message}</p>)}
    {!item.ended && <form onSubmit={submit}><label>Intervention <input required maxLength="2000" value={message} onChange={e=>setMessage(e.target.value)}/></label> <button value="0">Enregistrer</button> <button value="1">Clôturer</button></form>}
    {error && <p role="alert">{error}</p>}
  </section>;
}

function History({rows}) {
  const [ascending,setAscending]=useState(false), [page,setPage]=useState(0);
  const current=Math.min(page, Math.max(0,Math.ceil(rows.length/15)-1));
  const sorted=ascending ? rows : [...rows].reverse();
  return <section><h3>Historique des mesures</h3><table><thead><tr><th><button onClick={()=>setAscending(!ascending)}>Date {ascending ? "↑":"↓"}</button></th><th>°C</th><th>%</th><th>Incident</th></tr></thead><tbody>
    {sorted.slice(current*15,current*15+15).map(r=><tr key={r.id}><td>{date(r.date)}</td><td>{number(r.temperature)}</td><td>{number(r.humidity)}</td><td>{r.incident ?? "—"}</td></tr>)}
    </tbody></table><p>{rows.length} mesure(s) · Page {current+1} <button disabled={!current} onClick={()=>setPage(current-1)}>Précédente</button> <button disabled={(current+1)*15>=rows.length} onClick={()=>setPage(current+1)}>Suivante</button></p></section>;
}

function App() {
  const [query,setQuery]=useState(""), [result,setResult]=useState(null), [error,setError]=useState("");
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    async function load() {
      try {
        const response=await fetch("/dashboard/"+query,{signal:controller.signal});
        if(response.redirected) {location.href="/login/"; return;}
        if(!response.ok) throw Error("Période ou serveur indisponible.");
        const data=await response.json();
        if(!controller.signal.aborted) {setResult(data);setError("");}
      } catch(e) {if(!controller.signal.aborted)setError(e.message);}
    }
    load(); const timer=setInterval(load,5000);
    return ()=>{clearInterval(timer);controller.abort();};
  },[query,revision]);
  function selectPeriod(event) {
    event.preventDefault();
    const form=new FormData(event.target);
    const start=new Date(form.get("start")), end=new Date(form.get("end"));
    if(start>=end) {setError("La fin doit suivre le début.");return;}
    setQuery("?"+new URLSearchParams({start:start.toISOString(),end:end.toISOString()}));
  }
  const latest=result?.latest;
  return <><h1>Réfrigérateur 1</h1>{error && <p role="alert">{error}</p>}{result ? <>
    <p>{result.demo ? "Horloge de démonstration" : "Heure de surveillance"} · {date(result.now)}</p>
    <div className="cards"><section><h3>Température</h3><b>{number(latest?.temperature)} °C</b></section><section><h3>Humidité</h3><b>{number(latest?.humidity)} %</b></section><section><h3>Dernière mesure</h3>{latest ? <>{date(latest.date)}<br/>{Math.floor((Date.parse(result.now)-Date.parse(latest.date))/60000)} min écoulées</>:"Aucune mesure"}</section></div>
    <h2>Mesures</h2><form onSubmit={selectPeriod}><label>Du <input required type="datetime-local" name="start"/></label> <label>au <input required type="datetime-local" name="end"/></label> <button>Appliquer</button> <button type="reset" onClick={()=>setQuery("")}>Dernières 24 h</button></form>
    <p>{query ? "Période personnalisée" : "Dernières 24 heures"} · <a href={"/export/csv/"+query}>Exporter CSV</a> · <a href={"/export/xlsx/"+query}>Exporter Excel</a></p>
    <div className="charts"><Chart rows={result.data} field="temperature" label="Température (°C)" color="#17695b"/><Chart rows={result.data} field="humidity" label="Humidité (%)" color="#3175a0"/></div>
    <p>Analyse de tendance · {result.trend}</p><History rows={result.data}/>
    <h2>Journal des incidents</h2>{result.incidents.length===0 && <p>Aucun incident enregistré.</p>}
    {result.incidents.map(item=><Incident key={item.id} item={item} user={result.user} refresh={()=>setRevision(r=>r+1)}/>)}
    <h2>Équipe</h2><Chat/>
    </> : <p>Chargement des mesures…</p>}</>;
}
createRoot(document.getElementById("root")).render(<App/>);
