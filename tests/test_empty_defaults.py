"""Tests for the empty-by-default form: the wizard and the step-7 form open with blank
fields, and only the ready-made example ("Ver um exemplo pronto") fills them.
Covers the frontend DEF/EXEMPLO (run in node as shipped) and the backend's neutral
defaults for an unanswered profile (POST /api/simulate must not 500 on empty fields).
"""
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_simulate_empty_profile_uses_neutral_defaults(client):
    """An unanswered profile (empty strings / nulls) still ranks: the backend treats
    empty as 'not answered yet' and computes with the neutral defaults."""
    body = {"p": {"uf": "SP", "cidade": "", "uso": "", "cambio": "", "comb": "", "comprador": "",
                  "reg": "", "kmMes": None, "pessoas": None, "orc": None, "cash": None,
                  "idade": None, "corp": [],
                  "pr": {k: 0 for k in ("economia", "seguranca", "espaco", "tecnologia",
                                        "desempenho", "revenda", "avaliacoes")}},
            "u": {"tem": False}, "f": {}, "c": {}}
    r = client.post("/api/simulate", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["recs"]


def test_simulate_empty_uf_is_422(client):
    r = client.post("/api/simulate", json={"p": {"uf": ""}})
    assert r.status_code == 422


def test_frontend_defaults_are_empty_and_example_fills_them():
    """Runs the DEF/EXEMPLO objects as shipped in web/index.html (node)."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert 'data-exemplo' in html and 'S=clone(EXEMPLO)' in html
    assert 'Selecione o estado' in html
    assert "if(!S.p.uf){R=null" in html  # no ranking until the state is picked
    js = """
const fs=require('fs');
const html=fs.readFileSync(%r,'utf8');
function extract(name){
  const i=html.indexOf('const '+name+'=');
  let j=html.indexOf('{',i), depth=0;
  for(let k=j;k<html.length;k++){const ch=html[k];
    if(ch==='{')depth++; else if(ch==='}'){depth--; if(depth===0)return html.slice(j,k+1);} }
  throw new Error('no '+name);
}
const DEF=eval('('+extract('DEF')+')');
const EXEMPLO=eval('('+extract('EXEMPLO')+')');
const fail=(m)=>{console.error('FAIL',m);process.exit(1);};
// the form opens empty
const empty=[
  ['p.uf',''],['p.cidade',''],['p.comprador',''],['p.reg',''],['p.uso',''],['p.cambio',''],['p.comb',''],
  ['p.kmMes',null],['p.pessoas',null],['p.orc',null],['p.parcMax',null],['p.renda',null],['p.cash',null],['p.idade',null],
];
for(const [k,v] of empty){const got=k.split('.').reduce((o,x)=>o[x],DEF);if(got!==v)fail('DEF.'+k+' = '+JSON.stringify(got));}
if(JSON.stringify(DEF.p.corp)!=='[]')fail('DEF.p.corp not empty');
if(Object.values(DEF.p.pr).some(v=>v!==0))fail('DEF.p.pr not all zero');
if(DEF.u.tem!==false||DEF.u.brand!==''||DEF.u.family_id!==''||DEF.u.ano!==null)fail('DEF.u not empty');
if(DEF.ped.nome!==''||DEF.ped.cpf!==''||DEF.ped.cidade!=='')fail('DEF.ped not empty');
// the example fills them
const filled=[['p.uf','SP'],['p.kmMes',1200],['p.orc',150000],['p.parcMax',3000],['p.renda',15000],['p.cash',30000],['p.idade',38],['p.pessoas',4],['p.comprador','pf'],['p.uso','misto'],['p.cambio','auto']];
for(const [k,v] of filled){const got=k.split('.').reduce((o,x)=>o[x],EXEMPLO);if(got!==v)fail('EXEMPLO.'+k+' = '+JSON.stringify(got));}
if(EXEMPLO.u.tem!==true||EXEMPLO.u.family_id!=='hy-hb20')fail('EXEMPLO.u not filled');
console.log('OK');
""" % str(ROOT / "web" / "index.html")
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr or r.stdout
    assert "OK" in r.stdout
