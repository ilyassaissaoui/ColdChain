// Graphiques et historique des mesures.
import React, {useEffect, useRef, useState} from "react";
import ApexCharts from "apexcharts";
import french from "apexcharts/dist/locales/fr.json";
import {Link, date, number} from "./common.jsx";

// La bande colorée est la plage autorisée ; l'axe l'inclut toujours pour situer les mesures.
function Chart({rows, field, label, color, low, high}) {
  const host = useRef(null);
  // Le graphique n'est redessiné que si les mesures changent, pas à chaque rafraîchissement.
  const version = rows.length ? rows.length+":"+rows[0].id+":"+rows[rows.length-1].id : "";
  useEffect(() => {
    const chart = new ApexCharts(host.current, {
      chart: {type: "line", locales:[french], defaultLocale:"fr", height: 220, animations: {enabled:false}, toolbar: {show:false}},
      colors:[color], stroke:{width:rows.length > 300 ? 1.5 : 3}, markers:{size:rows.length > 100 ? 0 : 3}, noData:{text:"Aucune mesure"},
      series:[{name:label, data:rows.map(r => [Date.parse(r.date),r[field]])}],
      annotations:{yaxis:[{y:low, y2:high, fillColor:color, opacity:.14, borderColor:color,
        label:{text:"Plage autorisée "+number(low)+" – "+number(high), position:"left", textAnchor:"start",
          borderWidth:0, style:{color, background:"transparent"}}}]},
      yaxis:{min:v => Math.floor(Math.min(v,low))-1, max:v => Math.ceil(Math.max(v,high))+1, decimalsInFloat:0},
      xaxis:{type:"datetime", labels:{datetimeUTC:false}}, tooltip:{x:{format:"dd/MM HH:mm"}}
    });
    chart.render();
    return () => chart.destroy();
  }, [version,field,low,high]);
  return <section><h3>{label}</h3><div ref={host}/></section>;
}

export function Charts({result}) {
  const {data, limits} = result;
  return <div className="charts">
    <Chart rows={data} field="temperature" label="Température (°C)" color="#17695b" low={limits.temp_min} high={limits.temp_max}/>
    <Chart rows={data} field="humidity" label="Humidité (%)" color="#3175a0" low={limits.hum_min} high={limits.hum_max}/></div>;
}

function History({rows}) {
  const [ascending,setAscending]=useState(false), [page,setPage]=useState(0);
  const current=Math.min(page, Math.max(0,Math.ceil(rows.length/15)-1));
  const sorted=ascending ? rows : [...rows].reverse();
  return <section><h3>Historique des mesures</h3><div className="scroll"><table><thead><tr><th><button onClick={()=>setAscending(!ascending)}>Date {ascending ? "↑":"↓"}</button></th><th>°C</th><th>%</th><th>Incident</th></tr></thead><tbody>
    {sorted.slice(current*15,current*15+15).map(r=><tr key={r.id}><td>{date(r.date)}</td><td>{r.sensor_ok ? number(r.temperature) : "lecture invalide"}</td><td>{number(r.humidity)}</td><td>{r.incident ? <Link to={"/incidents/"+r.incident+"/"}>#{r.incident}</Link> : "—"}</td></tr>)}
    </tbody></table></div><p>{rows.length} mesure(s) · Page {current+1} <button disabled={!current} onClick={()=>setPage(current-1)}>Précédente</button> <button disabled={(current+1)*15>=rows.length} onClick={()=>setPage(current+1)}>Suivante</button></p></section>;
}

export default function Measures({result, query, setQuery}) {
  const [error,setError] = useState("");
  function selectPeriod(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    const start = new Date(form.get("start")), end = new Date(form.get("end"));
    if (start >= end) {setError("La fin doit suivre le début."); return;}
    setError(""); setQuery("?"+new URLSearchParams({start:start.toISOString(),end:end.toISOString()}));
  }
  function lastDays(days) { setError(""); setQuery(days === 1 ? "" : "?days="+days); }
  const days = query ? Number(new URLSearchParams(query).get("days")) : 1;   // 0 : dates choisies
  return <><h1>Mesures</h1>
    <form className="period" onSubmit={selectPeriod}><label>Du <input required type="datetime-local" name="start"/></label> <label>au <input required type="datetime-local" name="end"/></label> <button className="primary">Appliquer</button> {[[1,"24 h"],[7,"7 jours"],[30,"30 jours"]].map(([n,label]) => <button key={n} type="reset" aria-pressed={days === n} onClick={()=>lastDays(n)}>{label}</button>)}</form>
    {error && <p role="alert">{error}</p>}
    <p>{days === 0 ? "Période choisie" : days === 1 ? "Dernières 24 heures" : days+" derniers jours"} · <a href={"/export/csv/"+query}>Exporter CSV</a> · <a href={"/export/xlsx/"+query}>Exporter Excel</a></p>
    {!result.data.length && <p role="status"><b>Aucune mesure sur cette période.</b> {result.latest
      ? <>La dernière date du {date(result.latest.date)}. {days !== 30 && <button type="button" onClick={()=>lastDays(30)}>Voir les 30 derniers jours</button>}</>
      : "Le site n’a encore reçu aucune mesure : vérifier le capteur."}</p>}
    <Charts result={result}/>
    <p>Analyse de tendance · {result.trend}</p>
    <History rows={result.data}/></>;
}
