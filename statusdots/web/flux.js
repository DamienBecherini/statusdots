"use strict";
/* Flux d'événements du service (SSE, /api/flux, voir flux.py) : un seul EventSource par onglet, partagé par la page et
   ses modules. Flux.abonner(sujet, recevoir, repli) : recevoir(donnees) à la connexion puis à chaque changement ;
   repli : adresse lue toutes les 60 s tant que le flux ne passe pas (service ancien, coupure).
   Onglet masqué : le flux est fermé (un navigateur n'ouvre que 6 connexions par serveur : avec plus de 6 onglets
   ouverts, des flux permanents bloqueraient les pages). Retour sur l'onglet : réouverture, état complet reçu. */
const Flux = (() => {
  const abonnes = new Map();   // sujet -> { recevoirs: Set, repli }
  let source = null, ouvert = false, minuterieRepli = null, minuterieOuverture = null;

  const diffuser = (sujet, donnees) => { for (const f of abonnes.get(sujet)?.recevoirs || []) { try { f(donnees); } catch (e) { console.error(e); } } };

  function replier() {                           // flux injoignable : lecture lente, sujet par sujet
    if (minuterieRepli || document.visibilityState !== "visible") return;
    // 401 : session expirée (section [auth]) ; recharger mène à la page de connexion, qui ramène ici.
    const lire = () => { for (const [sujet, a] of abonnes) if (a.repli) fetch(a.repli).then(r => { if (r.status === 401) location.reload(); return r.ok ? r.json() : Promise.reject(r.status); }).then(d => diffuser(sujet, d)).catch(() => diffuser(sujet, null)); };
    lire();
    minuterieRepli = setInterval(lire, 60000);
  }
  function arreterRepli() { clearInterval(minuterieRepli); minuterieRepli = null; }

  function fermer() {
    source?.close(); source = null; ouvert = false;
    clearTimeout(minuterieOuverture); arreterRepli();
  }

  function ouvrir() {
    if (source || document.visibilityState !== "visible" || !abonnes.size) return;
    source = new EventSource("/api/flux?sujets=" + [...abonnes.keys()].map(encodeURIComponent).join(","));
    for (const sujet of abonnes.keys()) source.addEventListener(sujet, ev => diffuser(sujet, JSON.parse(ev.data)));
    source.onopen = () => { ouvert = true; clearTimeout(minuterieOuverture); arreterRepli(); };
    // EventSource se reconnecte seul (retry: 5 s) ; s'il abandonne (CLOSED) ou tarde, repli.
    source.onerror = () => {
      ouvert = false;
      if (source.readyState === EventSource.CLOSED) { source = null; replier(); setTimeout(ouvrir, 30000); }
      else if (!minuterieOuverture) minuterieOuverture = setTimeout(() => { minuterieOuverture = null; if (!ouvert) replier(); }, 10000);
    };
  }

  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" ? ouvrir() : fermer());
  addEventListener("pagehide", fermer);

  return {
    abonner(sujet, recevoir, repli) {
      const nouveau = !abonnes.has(sujet);
      if (nouveau) abonnes.set(sujet, { recevoirs: new Set(), repli });
      abonnes.get(sujet).recevoirs.add(recevoir);
      if (nouveau && source) fermer();           // nouveau sujet : rouvrir avec la liste complète
      queueMicrotask(ouvrir);                    // plusieurs abonnements d'affilée : une seule connexion
    },
    get ouvert() { return ouvert; },
  };
})();
