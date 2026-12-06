"""Tests for the city picker: official IBGE municipality list per UF (data/municipios.json,
fetched once with scripts/fetch_municipios.py), the GET /api/municipios endpoint, the
server-side order gate, and the frontend combobox validation (run in node as shipped).
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app, _city_in_uf

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_municipios_file_is_complete():
    """The bundled IBGE list: 27 UFs, 5,571 entries (the API lists Fernando de Noronha, PE,
    alongside the 5,570 municipalities), SP with exactly 645."""
    data = json.loads((ROOT / "data" / "municipios.json").read_text(encoding="utf-8"))
    assert "servicodados.ibge.gov.br" in data["meta"]["fonte"]
    assert data["meta"]["total"] == 5571
    ufs = data["ufs"]
    assert len(ufs) == 27
    assert len(ufs["SP"]) == 645
    assert len(ufs["MG"]) == 853
    assert sum(len(v) for v in ufs.values()) == 5571
    assert "São Paulo" in ufs["SP"] and "Campinas" in ufs["SP"]
    assert "Fernando de Noronha" in ufs["PE"]
    for uf, names in ufs.items():
        assert names == sorted(set(names)) and all(n.strip() for n in names)


def test_municipios_endpoint(client):
    r = client.get("/api/municipios?uf=SP")
    assert r.status_code == 200
    j = r.json()
    assert j["uf"] == "SP" and len(j["municipios"]) == 645
    assert "São Paulo" in j["municipios"]
    r = client.get("/api/municipios?uf=sp")
    assert r.status_code == 200 and r.json()["uf"] == "SP"
    assert client.get("/api/municipios?uf=XX").status_code == 404
    assert client.get("/api/municipios?uf=S").status_code == 422
    assert client.get("/api/municipios").status_code == 404  # missing uf: unknown UF


def test_city_in_uf_is_accent_and_case_insensitive():
    assert _city_in_uf("São Paulo", "SP")
    assert _city_in_uf("são paulo", "SP")  # Breno's typed "São paulo" matches
    assert _city_in_uf("  CAMPINAS ", "SP")
    assert not _city_in_uf("São paul", "SP")
    assert not _city_in_uf("Belo Horizonte", "SP")
    assert not _city_in_uf("", "SP")
    assert _city_in_uf("Belo Horizonte", "MG")


def test_order_rejects_city_not_in_uf(client):
    from app import pricing
    car = next(c for c in pricing.catalog() if c["brand"] == "Chevrolet")
    body = {"state": {"car": car["id"], "p": {"uf": "SP"}}, "nome": "Ana Teste",
            "contato": "11 98888-7777", "cidade": "São paul", "consent": True}
    r = client.post("/api/orders", json=body)
    assert r.status_code == 422, r.text
    assert "São paul" in r.json()["detail"]


def test_fetch_script_builds_ufs():
    sys.path.insert(0, str(ROOT / "scripts"))
    from fetch_municipios import build_ufs
    recs = [
        {"nome": "São Paulo", "microrregiao": {"mesorregiao": {"UF": {"sigla": "SP"}}}},
        {"nome": "Campinas", "microrregiao": {"mesorregiao": {"UF": {"sigla": "SP"}}}},
        {"nome": "Fernando de Noronha", "microrregiao": None,
         "regiao-imediata": {"regiao-intermediaria": {"UF": {"sigla": "PE"}}}},
    ]
    assert build_ufs(recs) == {"PE": ["Fernando de Noronha"], "SP": ["Campinas", "São Paulo"]}


def test_city_fields_use_the_list():
    """Both city fields are comboboxes wired to the same list + validation."""
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "cityIn('p.cidade'" in html and "cityIn('ped.cidade'" in html
    assert 'data-city="1"' in html and "<datalist" in html
    assert "/api/municipios?uf=" in html
    assert "validateCity('p.cidade')" in html and "validateCity('ped.cidade')" in html
    assert "S.p.cidade=''" in html  # UF change clears a city that is no longer valid
    assert "txtIn('p.cidade'" not in html and "txtIn('ped.cidade'" not in html


def test_frontend_city_validation_runs_in_node():
    """Runs the exact normCity/cityInList functions as shipped in web/index.html."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    lines = html.splitlines()
    src = "\n".join(l for l in lines
                    if l.startswith("const normCity=") or l.startswith("const cityInList="))
    assert "normCity" in src and "cityInList" in src
    js = src + """
const list=['São Paulo','Campinas','Santos'];
const cases=[
  ['são paulo', true], ['São Paulo', true], ['  CAMPINAS ', true], ['Santos', true],
  ['São paul', false], ['Belo Horizonte', false], ['Campina', false], ['', true],
];
for (const [v, want] of cases) {
  const got = cityInList(list, v);
  if (got !== want) { console.error('FAIL', JSON.stringify(v), 'got', got, 'want', want); process.exit(1); }
}
console.log('OK');
"""
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr or r.stdout
    assert "OK" in r.stdout
