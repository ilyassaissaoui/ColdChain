// Pages du site : une adresse par page, avec une navigation sans rechargement.
import React, {useEffect, useState} from "react";
import {createRoot} from "react-dom/client";
import {Accounts, Events, Thresholds} from "./admin.jsx";
import {Link, date, duration, number, usePath} from "./common.jsx";
import {IncidentList, IncidentPage, IncidentTable} from "./incidents.jsx";
import Measures, {Charts} from "./measures.jsx";
import Profile from "./profile.jsx";

const STATUS = {normal:"Normal", alert:"Alerte", offline:"Hors ligne", sensor:"Capteur défaillant"};
const PAGES = [["/","Vue d’ensemble"],["/mesures/","Mesures"],["/incidents/","Incidents"]];
const ADMIN_PAGES = [["/comptes/","Comptes"],["/seuils/","Seuils"],["/journal/","Journal"]];

function Overview({result}) {
  const {latest} = result;
  return <><h1>Réfrigérateur 1<span className={"status "+result.status}>{STATUS[result.status]}</span></h1>
    <p>{result.demo ? "Horloge de démonstration" : "Heure de surveillance"} · {date(result.now)}</p>
    <div className="cards"><section><h3>Température</h3><b>{number(latest?.temperature)} °C</b><p className="hint">Plage {number(result.limits.temp_min)} – {number(result.limits.temp_max)} °C</p></section>
      <section><h3>Humidité</h3><b>{number(latest?.humidity)} %</b><p className="hint">Plage {number(result.limits.hum_min)} – {number(result.limits.hum_max)} %</p></section>
      <section><h3>Dernière mesure</h3>{latest ? <>{date(latest.date)}<p className="hint">Il y a {Math.floor((Date.parse(result.now)-Date.parse(latest.date))/60000)} min{result.sensor?.device_id && " · nœud "+result.sensor.device_id}</p></> : "Aucune mesure"}</section></div>
    <h2>Dernières 24 heures</h2><Charts result={result}/>
    <h2>Derniers incidents</h2><IncidentTable incidents={result.incidents}/></>;
}

function App() {
  const path = usePath();
  const [query,setQuery] = useState("?days=30"), [result,setResult] = useState(null), [error,setError] = useState("");
  const [revision,setRevision] = useState(0);
  const period = path === "/mesures/" ? query : "";   // la période choisie ne concerne que la page Mesures
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch("/dashboard/"+period, {signal:controller.signal});
        if (response.redirected) {location.href = "/login/"; return;}
        if (!response.ok) throw Error("Période ou serveur indisponible.");
        const data = await response.json();
        if (!controller.signal.aborted) {setResult(data); setError("");}
      } catch(e) {if (!controller.signal.aborted) setError(e.message);}
    }
    load(); const timer = setInterval(load, period ? 15000 : 5000);   // une longue période est lourde à relire
    return () => {clearInterval(timer); controller.abort();};
  }, [period,revision]);

  const pages = result?.admin ? [...PAGES, ...ADMIN_PAGES] : PAGES;
  const incident = path.match(/^\/incidents\/(\d+)\/$/);
  const current = [...pages, ["/profil/","Mon profil"]].find(([to]) => to === path) || (incident && PAGES[2]);
  useEffect(() => { document.title = (incident ? "Incident #"+incident[1] : current ? current[1] : "Cold Chain")+" | Cold Chain"; }, [path,current]);
  if (!result) return <>{error ? <p role="alert">{error}</p> : <p>Chargement…</p>}</>;

  const running = result.incidents.find(i => !i.ended);
  return <><nav className="pages" aria-label="Pages">{pages.map(([to,label]) =>
      <Link key={to} to={to} aria-current={current && current[0] === to ? "page" : undefined}>{label}{to === "/incidents/" && running && <span className="dot" title="Incident en cours"/>}</Link>)}</nav>
    {error && <p role="alert">{error}</p>}
    {running && !(incident && Number(incident[1]) === running.id) && <div className="banner" role="status"><span><b>Incident #{running.id} en cours</b> · {running.kind_label} · depuis {duration(running.minutes)}</span>
      <Link to={"/incidents/"+running.id+"/"}>Ouvrir l’incident</Link></div>}
    {result.sensor?.offline && <p role="alert">Le nœud n’envoie plus de mesures depuis le {date(result.sensor.last_seen)}.</p>}
    {path === "/" && <Overview result={result}/>}
    {path === "/mesures/" && <Measures result={result} query={query} setQuery={setQuery}/>}
    {path === "/incidents/" && <IncidentList/>}
    {incident && <IncidentPage key={incident[1]} id={Number(incident[1])} user={result.user}/>}
    {path === "/profil/" && <Profile/>}
    {result.admin && <>
      {path === "/comptes/" && <><h1>Comptes</h1><Accounts/></>}
      {path === "/seuils/" && <><h1>Seuils</h1><Thresholds refresh={() => setRevision(r => r+1)}/></>}
      {path === "/journal/" && <><h1>Journal d’événements</h1><Events/></>}</>}
  </>;
}
createRoot(document.getElementById("root")).render(<App/>);
