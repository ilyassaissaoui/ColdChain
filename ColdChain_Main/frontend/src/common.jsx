import React, {useSyncExternalStore} from "react";

export const date = value => new Date(value).toLocaleString("fr-FR");
export const number = value => value == null ? "—" : value.toLocaleString("fr-FR");
export const token = () => document.querySelector("[name=csrfmiddlewaretoken]").value;
export const duration = minutes => Math.floor(minutes/60)+" h "+String(minutes%60).padStart(2,"0");

const LABELS = {username:"Identifiant", email:"E-mail", phone:"Téléphone", role:"Rôle", password:"Mot de passe", current_password:"",
  temp_min:"Température minimale", temp_max:"Température maximale", hum_min:"Humidité minimale", hum_max:"Humidité maximale"};

// Appel JSON ; en cas de refus, l'erreur reprend les messages du serveur, champ par champ.
export async function send(method, url, body) {
  const response = await fetch(url, {method, headers:{"X-CSRFToken":token(),"Content-Type":"application/json"},
    body:body === undefined ? undefined : JSON.stringify(body)});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.detail || data.error || Object.entries(data)
    .map(([field,messages]) => (LABELS[field] ? LABELS[field]+" : " : "")+[].concat(messages).join(" ")).join(" ") || "Serveur indisponible.");
  return data;
}

// Navigation sans rechargement ; un clic du milieu ou Ctrl+clic ouvre toujours un nouvel onglet.
const listeners = new Set();
const announce = () => listeners.forEach(listener => listener());
window.addEventListener("popstate", announce);
export const usePath = () => useSyncExternalStore(
  listener => {listeners.add(listener); return () => listeners.delete(listener);}, () => location.pathname);

export function Link({to, children, ...rest}) {
  function follow(event) {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (to !== location.pathname) {history.pushState(null, "", to); announce(); window.scrollTo(0,0);}
  }
  return <a href={to} onClick={follow} {...rest}>{children}</a>;
}
