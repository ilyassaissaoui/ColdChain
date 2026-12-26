// Pages d'administration : comptes, seuils et journal d'événements (réservée au rôle administrateur).
import React, {useCallback, useEffect, useState} from "react";
import {date, send} from "./common.jsx";

const EMPTY = {username:"", first_name:"", last_name:"", email:"", phone:"", role:"", password:""};

function RoleSelect({roles, value, onChange, label}) {
  return <select required aria-label={label} value={value} onChange={e=>onChange(e.target.value)}>
    <option value="" disabled>Choisir un rôle…</option>
    {roles.map(r => <option key={r.value} value={r.value}>{r.label} (niveau {r.value})</option>)}
  </select>;
}

function AccountRow({account, roles, changed}) {
  const [edit,setEdit] = useState(null), [error,setError] = useState("");
  const set = (field, value) => setEdit(old => ({...old, [field]:value}));
  async function save(event) {
    event.preventDefault();
    const body = {...edit, role:Number(edit.role)};
    if (!body.password) delete body.password;
    try { await send("PATCH", "/api/users/"+account.id+"/", body); setEdit(null); setError(""); changed(); }
    catch(e) { setError(e.message); }
  }
  if (!edit) return <tr className={account.active ? "" : "inactive"}>
    <td><b>{account.username}</b><br/>{account.first_name} {account.last_name}</td>
    <td>{account.email || "—"}<br/>{account.phone || "—"}</td>
    <td>{account.role_label}<br/>{account.active ? "Actif" : "Désactivé"}</td>
    <td><button onClick={() => setEdit({first_name:account.first_name, last_name:account.last_name, email:account.email,
      phone:account.phone, role:account.role, active:account.active, password:""})}>Modifier</button></td></tr>;
  return <tr><td colSpan="4"><form className="fields" onSubmit={save}>
    <b>{account.username}</b>
    <label>Prénom <input value={edit.first_name} onChange={e=>set("first_name",e.target.value)}/></label>
    <label>Nom <input value={edit.last_name} onChange={e=>set("last_name",e.target.value)}/></label>
    <label>E-mail <input required type="email" value={edit.email} onChange={e=>set("email",e.target.value)}/></label>
    <label>Téléphone <input type="tel" value={edit.phone} onChange={e=>set("phone",e.target.value)}/></label>
    <label>Rôle <RoleSelect label="Rôle" roles={roles} value={edit.role} onChange={v=>set("role",v)}/></label>
    <label>Nouveau mot de passe <input type="password" autoComplete="new-password" placeholder="Inchangé" value={edit.password} onChange={e=>set("password",e.target.value)}/></label>
    <label className="check"><input type="checkbox" checked={edit.active} onChange={e=>set("active",e.target.checked)}/> Compte actif</label>
    <div><button className="primary">Enregistrer</button> <button type="button" onClick={()=>{setEdit(null);setError("");}}>Annuler</button></div>
    {error && <p role="alert">{error}</p>}
  </form></td></tr>;
}

export function Accounts() {
  const [data,setData] = useState({users:[], roles:[]}), [form,setForm] = useState(EMPTY);
  const [error,setError] = useState(""), [done,setDone] = useState("");
  const load = useCallback(() => send("GET", "/api/users/").then(setData).catch(e => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const set = (field, value) => setForm(old => ({...old, [field]:value}));
  async function create(event) {
    event.preventDefault(); setDone("");
    try {
      const account = await send("POST", "/api/users/", {...form, role:Number(form.role)});
      setForm(EMPTY); setError(""); setDone("Compte « "+account.username+" » créé : "+account.role_label+"."); load();
    } catch(e) { setError(e.message); }
  }
  return <section>
    <div className="scroll"><table><thead><tr><th>Compte</th><th>Coordonnées</th><th>Rôle</th><th></th></tr></thead><tbody>
      {data.users.map(u => <AccountRow key={u.id} account={u} roles={data.roles} changed={load}/>)}
    </tbody></table></div>
    <h3 className="spaced">Créer un compte</h3>
    <form className="fields" onSubmit={create}>
      <label>Identifiant <input required maxLength="150" autoComplete="off" value={form.username} onChange={e=>set("username",e.target.value)}/></label>
      <label>Rôle <RoleSelect label="Rôle du nouveau compte" roles={data.roles} value={form.role} onChange={v=>set("role",v)}/></label>
      <label>Prénom <input value={form.first_name} onChange={e=>set("first_name",e.target.value)}/></label>
      <label>Nom <input value={form.last_name} onChange={e=>set("last_name",e.target.value)}/></label>
      <label>E-mail <input required type="email" value={form.email} onChange={e=>set("email",e.target.value)}/></label>
      <label>Téléphone <input type="tel" value={form.phone} onChange={e=>set("phone",e.target.value)}/></label>
      <label>Mot de passe <input required type="password" autoComplete="new-password" value={form.password} onChange={e=>set("password",e.target.value)}/></label>
      <div><button className="primary">Créer le compte</button></div>
    </form>
    {error && <p role="alert">{error}</p>}{done && <p role="status">{done}</p>}
  </section>;
}

const LIMITS = [["temp_min","Température minimale (°C)"],["temp_max","Température maximale (°C)"],
  ["hum_min","Humidité minimale (%)"],["hum_max","Humidité maximale (%)"]];

export function Thresholds({refresh}) {
  const [values,setValues] = useState(null), [error,setError] = useState(""), [done,setDone] = useState("");
  useEffect(() => { send("GET", "/api/thresholds/").then(setValues).catch(e => setError(e.message)); }, []);
  async function save(event) {
    event.preventDefault(); setDone("");
    try { setValues(await send("PATCH", "/api/thresholds/", values)); setError(""); setDone("Seuils enregistrés."); refresh(); }
    catch(e) { setError(e.message); }
  }
  return <section><h3>Seuils du réfrigérateur</h3>
    {values && <form className="fields" onSubmit={save}>
      {LIMITS.map(([field,label]) => <label key={field}>{label} <input required type="number" step="0.1" value={values[field]}
        onChange={e=>setValues({...values,[field]:e.target.value})}/></label>)}
      <div><button className="primary">Enregistrer les seuils</button></div>
    </form>}
    {error && <p role="alert">{error}</p>}{done && <p role="status">{done}</p>}
  </section>;
}

const show = value => Array.isArray(value) ? value.join(", ") : value === null ? "—" : String(value);
const describe = details => Object.entries(details).filter(([,v]) => v !== "").map(([key,value]) => key === "changements"
  ? Object.entries(value).map(([k,v]) => k+" : "+(Array.isArray(v) ? show(v[0])+" → "+show(v[1]) : v)).join(" · ")
  : key.replaceAll("_"," ")+" : "+show(value)).join(" · ");

export function Events() {
  const [page,setPage] = useState(0), [kind,setKind] = useState(""), [data,setData] = useState(null), [error,setError] = useState("");
  useEffect(() => {
    let stopped = false;
    const load = () => send("GET", "/api/events/?"+new URLSearchParams({page,kind}))
      .then(d => {if(!stopped){setData(d);setError("");}}).catch(e => !stopped && setError(e.message));
    load(); const timer = setInterval(load, 10000);
    return () => {stopped = true; clearInterval(timer);};
  }, [page,kind]);
  return <section>
    {error && <p role="alert">{error}</p>}
    {data && <>
      <label>Type <select value={kind} onChange={e=>{setKind(e.target.value);setPage(0);}}><option value="">Tous</option>
        {data.kinds.map(k => <option key={k}>{k}</option>)}</select></label>
      <div className="scroll"><table><thead><tr><th>Date</th><th>Acteur</th><th>Événement</th><th>Détails</th></tr></thead><tbody>
        {data.events.map(e => <tr key={e.id}><td>{date(e.at)}</td><td>{e.actor}</td><td>{e.kind}{e.target && <><br/>{e.target}</>}</td><td>{describe(e.details)}</td></tr>)}
      </tbody></table></div>
      <p>{data.count} événement(s) · Page {page+1} <button disabled={!page} onClick={()=>setPage(page-1)}>Précédente</button> <button disabled={(page+1)*data.page_size>=data.count} onClick={()=>setPage(page+1)}>Suivante</button></p>
    </>}
  </section>;
}
