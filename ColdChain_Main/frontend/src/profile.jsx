// Profil : chacun modifie ses coordonnées et son mot de passe ; le rôle reste à l'administrateur.
import React, {useEffect, useState} from "react";
import {send} from "./common.jsx";

function Details({profile, saved}) {
  const [form,setForm] = useState({phone:profile.phone, email:profile.email, current_password:""});
  const [error,setError] = useState(""), [done,setDone] = useState("");
  const field = (name, props) => <input value={form[name]} onChange={e=>setForm({...form,[name]:e.target.value})} {...props}/>;
  const newEmail = form.email !== profile.email;
  async function save(event) {
    event.preventDefault(); setDone("");
    try { saved(await send("PATCH", "/api/profile/", form)); setForm({...form, current_password:""}); setError(""); setDone("Profil enregistré."); }
    catch(e) { setError(e.message); }
  }
  return <section><h2>Mes coordonnées</h2><form className="fields" onSubmit={save}>
    <label>Téléphone {field("phone", {type:"tel", autoComplete:"tel"})}</label>
    <label>E-mail de connexion {field("email", {type:"email", required:true, autoComplete:"email"})}</label>
    {newEmail && <label>Mot de passe actuel {field("current_password", {type:"password", required:true, autoComplete:"current-password"})}</label>}
    <div><button className="primary">Enregistrer</button></div>
  </form>
    {newEmail && <p className="hint">Changer l’adresse de connexion demande votre mot de passe actuel.</p>}
    {error && <p role="alert">{error}</p>}{done && <p role="status">{done}</p>}</section>;
}

const EMPTY = {current_password:"", password:"", again:""};

function Password({username}) {
  const [form,setForm] = useState(EMPTY), [error,setError] = useState(""), [done,setDone] = useState("");
  const field = (name, autoComplete) => <input required type="password" autoComplete={autoComplete} value={form[name]} onChange={e=>setForm({...form,[name]:e.target.value})}/>;
  async function save(event) {
    event.preventDefault(); setDone("");
    if (form.password !== form.again) {setError("Les deux nouveaux mots de passe sont différents."); return;}
    try { await send("POST", "/api/profile/password/", form); setForm(EMPTY); setError(""); setDone("Mot de passe modifié. Vos autres appareils doivent se reconnecter."); }
    catch(e) { setError(e.message); }
  }
  return <section><h2>Mot de passe</h2><form className="fields" onSubmit={save}>
    <input type="hidden" autoComplete="username" value={username} readOnly/>
    <label>Mot de passe actuel {field("current_password","current-password")}</label>
    <label>Nouveau mot de passe {field("password","new-password")}</label>
    <label>Confirmer {field("again","new-password")}</label>
    <div><button className="primary">Changer le mot de passe</button></div>
  </form>{error && <p role="alert">{error}</p>}{done && <p role="status">{done}</p>}</section>;
}

export default function Profile() {
  const [profile,setProfile] = useState(null), [error,setError] = useState("");
  useEffect(() => { send("GET", "/api/profile/").then(setProfile).catch(e => setError(e.message)); }, []);
  return <><h1>Mon profil</h1>{error && <p role="alert">{error}</p>}
    {profile && <><p>{profile.role_label} · identifiant <b>{profile.username}</b></p>
      <Details profile={profile} saved={setProfile}/><Password username={profile.username}/></>}</>;
}
