"""Tests for the live CPF validation in the step-7 reservation form (web/index.html):
check digits validated in the browser as the user types (same rule as the backend
app/integrations/privacy.py cpf_valid), inline error + mask (000.000.000-00), and
submit blocked until the CPF is valid or empty.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

from app.integrations.privacy import cpf_valid

ROOT = Path(__file__).resolve().parent.parent


def test_backend_cpf_rule():
    assert cpf_valid("111.444.777-35")  # the valid number the backend tests use
    assert not cpf_valid("111.444.777-36")  # same digits, wrong check digit
    assert not cpf_valid("05019337608")  # the number Breno typed live: bad check digit
    assert not cpf_valid("050.193.376-08")
    assert not cpf_valid("11111111111")  # all digits equal
    assert not cpf_valid("123")


def test_cpf_field_is_wired_inline():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "cpfIn('ped.cpf'" in html and "txtIn('ped.cpf'" not in html
    assert 'data-cpf="1"' in html
    assert "CPF inválido, confira os números." in html
    assert "cpfCheck(false)" in html  # blur + submit gate
    assert "cpfCheck(true)" in html  # live check while typing


def test_frontend_cpf_validation_matches_backend():
    """Runs the exact cpfValid/cpfMask functions as shipped in web/index.html (node).
    The functions span several lines, so they are extracted by brace matching."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    js = """
const fs=require('fs');
const html=fs.readFileSync(%r,'utf8');
function extract(name){
  const i=html.indexOf('const '+name+'=');
  let j=html.indexOf('{',i), depth=0;
  for(let k=j;k<html.length;k++){const ch=html[k];
    if(ch==='{')depth++; else if(ch==='}'){depth--; if(depth===0)return html.slice(i,k+1);} }
  throw new Error('no '+name);
}
const cpfValid=eval('('+extract('cpfValid').replace(/^const cpfValid=\\s*/,'')+')');
const cpfMask=eval('('+extract('cpfMask').replace(/^const cpfMask=\\s*/,'')+')');
const valid=[['11144477735',true],['111.444.777-35',true],['11144477736',false],['111.444.777-36',false],
  ['05019337608',false],['050.193.376-08',false],['11111111111',false],['',false],['123',false]];
for (const [v, want] of valid) {
  const got = cpfValid(v);
  if (got !== want) { console.error('FAIL cpfValid', JSON.stringify(v), 'got', got, 'want', want); process.exit(1); }
}
const masked=[['05019337608','050.193.376-08'],['05019','050.19'],['050193376','050.193.376'],['',''],['050193376089','050.193.376-08']];
for (const [v, want] of masked) {
  const got = cpfMask(v);
  if (got !== want) { console.error('FAIL cpfMask', JSON.stringify(v), 'got', JSON.stringify(got), 'want', JSON.stringify(want)); process.exit(1); }
}
console.log('OK');
""" % str(ROOT / "web" / "index.html")
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr or r.stdout
    assert "OK" in r.stdout
