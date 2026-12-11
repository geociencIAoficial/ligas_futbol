#!/usr/bin/env python3
"""Cara a cara (head to head) de clubes.

    python selecciones.py clubes      # crea docs/clubes/ (un JSON por club + indice.json)

Fuentes de partidos: openfootball (dominio público; ligas de Inglaterra (1.ª y 2.ª), España, Alemania e Italia y
la Champions League, desde 2015-16) y, para las demás ligas, los resultados de la temporada actual que
`tablas` guardó en la base (cuadro de Wikipedia, sin fecha).
"""
from __future__ import annotations

import json
import re
import time
from datetime import date
from difflib import SequenceMatcher

import requests

import clasificacion as C
import selecciones as S

B = "https://raw.githubusercontent.com/openfootball/"
# (repositorio, archivo, competición, país de los clubes)
FUENTES = [("england", "1-premierleague", "Premier League", "ENG"), ("england", "2-championship", "Championship", "ENG"),
           ("espana", "1-liga", "La Liga", "ESP"), ("deutschland", "1-bundesliga", "Bundesliga", "GER"),
           ("italy", "1-seriea", "Serie A", "ITA"), ("europe-champions-league", "cl", "Champions League", None)]
TEMPORADAS = 11


def _slug(n: str, usados: set) -> str:
    import unicodedata
    s = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()).strip("-") or "club"
    base, k = s, 2
    while s in usados:
        s, k = f"{base}-{k}", k + 1
    usados.add(s)
    return s


def _bajar(repo: str, temp: str, arch: str, hoy: date) -> list:
    try:
        r = requests.get(f"{B}{repo}/master/{temp}/{arch}.txt", headers={"User-Agent": "SeleccionesDB/0.3"}, timeout=60)
        if r.status_code != 200:
            return []
    except Exception:
        return []
    return C.parsear_of(r.text, hoy)


class Registro:
    """Unifica los nombres de un mismo club entre temporadas y fuentes (por país y semejanza)."""

    def __init__(self):
        self.pais: dict[str, dict] = {}      # país -> {clave normalizada: nombre}

    def club(self, pais: str, nombre: str, laxo: bool = False, crear: bool = True):
        d = self.pais.setdefault(pais, {})
        k = C._n(nombre)
        if k in d:
            return pais, k
        mejor = max(d, key=lambda x: SequenceMatcher(None, k, x).ratio(), default=None)
        if mejor and SequenceMatcher(None, k, mejor).ratio() >= (0.6 if laxo else 0.86):
            return pais, mejor
        if not crear:
            return None
        d[k] = nombre
        return pais, k


def cmd_clubes(args):
    hoy = date.today()
    ini = hoy.year if hoy.month >= 7 else hoy.year - 1
    reg, comps, part = Registro(), [], []        # part: (fecha, (pais,k) local, (pais,k) visit, gl, gv, comp)
    ultima: dict = {}                            # club -> (temporada, competición de liga)
    for repo, arch, comp, pais in FUENTES:
        if comp not in comps:
            comps.append(comp)
        for t in range(ini - TEMPORADAS + 1, ini + 1):
            temp = f"{t}-{str(t + 1)[2:]}"
            for l, v, gl, gv, f in _bajar(repo, temp, arch, hoy):
                cl = []
                for n in (l, v):
                    m = re.match(r"^(.*?)\s*\(([A-Z]{3})\)$", n)
                    nom, cod = (C._limpia(m[1]), m[2]) if m else (C._limpia(n), pais)
                    cl.append(reg.club(cod, nom, laxo=(pais is None and cod in ("ENG", "ESP", "GER", "ITA")), crear=True))
                part.append((f, cl[0], cl[1], gl, gv, comp))
                if pais:
                    for c in cl:
                        if c not in ultima or ultima[c][0] <= t:
                            ultima[c] = (t, comp)
            time.sleep(0.2)
    # temporada actual de las demás ligas (cuadro de Wikipedia, sin fecha)
    with S.conectar() as con:
        C.res_tabla(con)
        filas = con.execute("SELECT liga, local, visitante, gl, gv FROM resultado_liga WHERE fecha=0").fetchall()
    for liga, l, v, gl, gv in filas:
        if liga in C.OF:
            continue
        if liga not in comps:
            comps.append(liga)
        cl = [reg.club("liga:" + liga, n) for n in (l, v)]
        part.append((0, cl[0], cl[1], gl, gv, liga))
        for c in cl:
            ultima[c] = (ini, liga)
    usados: set = set()
    slugs = {}
    for pais, d in reg.pais.items():
        for k, nom in d.items():
            slugs[(pais, k)] = _slug(nom, usados)
    por_club: dict = {}
    for f, a, b, gl, gv, comp in part:
        ci = comps.index(comp)
        por_club.setdefault(a, []).append([f, slugs[b], gl, gv, 0, ci])
        por_club.setdefault(b, []).append([f, slugs[a], gv, gl, 1, ci])
    out = S.BASE_DIR / "docs" / "clubes"
    out.mkdir(parents=True, exist_ok=True)
    indice = []
    for c, ms in por_club.items():
        pais, k = c
        nom = reg.pais[pais][k]
        etiqueta = ultima[c][1] if c in ultima else f"Champions League ({pais})"
        ms.sort(key=lambda x: x[0])
        (out / f"{slugs[c]}.json").write_text(json.dumps({"n": nom, "m": ms}, ensure_ascii=False, separators=(",", ":")), "utf-8")
        indice.append([slugs[c], nom, etiqueta])
    indice.sort(key=lambda x: x[1].lower())
    (out / "indice.json").write_text(json.dumps({"f": hoy.isoformat(), "g": comps, "c": indice}, ensure_ascii=False,
                                                separators=(",", ":")), "utf-8")
    print(f"Listo: {out}/  ({len(indice)} clubes, {len(part)} partidos, temporadas {ini - TEMPORADAS + 1}-{ini})")


UI_BTN = '<button data-t="4" aria-pressed="false">Clubes H2H</button>'
UI_HTML = r"""<div id="v4" class="hide"><div class="card"><div class="row" style="margin:0"><label>Club A <input id="ca" list="clb" placeholder="Escribe un club"></label>
<label>Club B <input id="cb" list="clb" placeholder="Escribe un club"></label><label>Competición <select id="cg"><option value="">Todas</option></select></label></div><datalist id="clb"></datalist></div>
<div id="cres"></div>
<small>Partidos de la Premier League, Championship, La Liga, Bundesliga, Serie A y Champions League desde 2015-16 (openfootball, dominio público) y de la temporada actual de las demás ligas (sin fecha). Clubes de ligas distintas solo coinciden en la Champions League.</small></div>"""
UI_JS = r"""<script>
const CB={d:null,map:{},cache:{},o:-1,a:null,b:null};
function clbInit(){if(CB.d)return;$('cres').innerHTML='<p class="vac">Cargando…</p>';
 fetch('clubes/indice.json').then(r=>{if(!r.ok)throw 0;return r.json()}).then(d=>{CB.d=d;
  $('clb').innerHTML=d.c.map(c=>{const l=c[1]+' · '+c[2];CB.map[l]=c[0];return `<option value="${l}">`}).join('');
  const f=n=>d.c.find(c=>c[1]===n);const a=f('Real Madrid'),b=f('Barcelona');if(a&&b){CB.a=a[0];CB.b=b[0];$('ca').value=a[1]+' · '+a[2];$('cb').value=b[1]+' · '+b[2]}
  $('cg').innerHTML='<option value="">Todas</option>'+d.g.map((g,i)=>`<option value="${i}">${g}</option>`).join('');
  const v=$('v4');v.addEventListener('input',clbChange);v.addEventListener('change',clbChange);v.addEventListener('click',clbClick);clbDraw()})
 .catch(()=>{$('cres').innerHTML='<p class="vac">Aún no hay datos de clubes. Corre «python selecciones.py clubes» y publica la carpeta docs.</p>'})}
function clbLoad(s){return CB.cache[s]?Promise.resolve(CB.cache[s]):fetch('clubes/'+s+'.json').then(r=>r.json()).then(j=>CB.cache[s]=j)}
function clbChange(e){const t=e.target;if(t.id==='ca')CB.a=CB.map[t.value]||null;else if(t.id==='cb')CB.b=CB.map[t.value]||null;else if(t.id!=='cg')return;clbDraw()}
function clbClick(e){if(e.target.dataset.co){CB.o=-CB.o;clbDraw()}}
function clbDraw(){if(!CB.a||!CB.b){$('cres').innerHTML='<p class="vac">Elige dos clubes de la lista.</p>';return}
 if(CB.a===CB.b){$('cres').innerHTML='<p class="vac">Elige dos clubes distintos.</p>';return}
 clbLoad(CB.a).then(j=>{const g=$('cg').value,na=j.n,nb=(CB.d.c.find(c=>c[0]===CB.b)||[])[1]||CB.b;
  const ms=j.m.filter(m=>m[1]===CB.b&&(g===''||m[5]===+g)),a=[0,0,0,0,0,0];
  ms.forEach(m=>{a[0]++;if(m[2]>m[3])a[1]++;else if(m[2]<m[3])a[3]++;else a[2]++;a[4]+=m[2];a[5]+=m[3]});
  if(!ms.length){$('cres').innerHTML=`<div class="card"><b>${na} vs ${nb}</b><p class="vac">No hay partidos registrados entre estos clubes en las fuentes${g===''?'':' para esa competición'}.</p></div>`;return}
  const dat=n=>n?String(n).replace(/(\d{4})(\d\d)(\d\d)/,'$1-$2-$3'):'—',sede=['L','V'],o=CB.o;
  const rec=[...ms].sort((x,y)=>(y[0]-x[0])).slice(0,5).map(m=>`<span class="fc ${m[2]>m[3]?'fg':m[2]<m[3]?'fp':'fe'}">${m[2]>m[3]?'G':m[2]<m[3]?'P':'E'}</span>`).join('');
  const mo=[...ms].sort((x,y)=>(x[0]-y[0])*o);
  $('cres').innerHTML=`<div class="card"><b>${na} vs ${nb}</b><div class="kp"><span><b>${a[0]}</b>Partidos</span><span><b>${a[1]}</b>Ganó ${na}</span><span><b>${a[2]}</b>Empates</span><span><b>${a[3]}</b>Ganó ${nb}</span><span><b>${a[4]}-${a[5]}</b>Goles</span></div><div>Últimos 5 de ${na}: ${rec}</div></div>
  <div class="card tw"><table><thead><tr><th class="t" data-co="1" style="cursor:pointer">Fecha ${o<0?'▼':'▲'}</th><th class="t">Competición</th><th class="t">Local</th><th style="text-align:center">Marcador</th><th class="t">Visitante</th></tr></thead><tbody>${mo.map(m=>{const l=m[4]?nb:na,v=m[4]?na:nb;return `<tr><td class="t l">${dat(m[0])}</td><td class="t l">${CB.d.g[m[5]]}</td><td class="t">${l}</td><td class="m">${m[4]?m[3]+' - '+m[2]:m[2]+' - '+m[3]}</td><td class="t">${v}</td></tr>`}).join('')}</tbody></table></div>`})}
</script>"""
