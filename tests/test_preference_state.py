"""Round 21, preference reinforcements — the declared preference
(p.preferencia, round 19) and the chosen car must survive every state path
of the page, and a declared-preference car must be force-included among
the visible cards even when the ranking buries it.

Why: Breno tested online, declared the Dolphin Mini GS and never saw it.
The production probes showed the anchor fires whenever the preference
reaches the payload — in his session it never arrived (a pre-round-19
saved state from carrocerto.v5; the page now starts blank on
carrocerto.v6). Two holes remained in the page itself:

* EXEMPLO.p had NO preferencia key, and the "Ver um exemplo pronto" flow
  REPLACES the state (S = clone(EXEMPLO), not a merge) — S.p.preferencia
  would come back undefined on that path.
* pickTop force-included the CHOSEN car among the visible cards but not
  the p.preferencia anchor, whose car can sit deep in the ranking (the
  Dolphin Mini was #48 under the −14 no-home-charging cut) — the anchor
  card showed it, the list the buyer reads did not.

These tests run the page's own clone/merge/pickTop in node, the same
technique as tests/test_empty_defaults.py. The API side of the hostile
combo (recarga=false, comb="indif") is pinned live in
tests/test_live_anchor.py.
"""
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


def _extract(marker):
    """The balanced-brace block starting at the first '{' after marker."""
    i = PAGE.index(marker)
    j = PAGE.index("{", i)
    depth = 0
    for k in range(j, len(PAGE)):
        if PAGE[k] == "{":
            depth += 1
        elif PAGE[k] == "}":
            depth -= 1
            if depth == 0:
                return PAGE[i:k + 1]
    raise AssertionError(f"unbalanced block for {marker}")


def _run(js):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout


def test_preferencia_nasce_vazia_no_def_e_no_exemplo():
    js = (_extract("const DEF=") + "\n" + _extract("const EXEMPLO=") + """
if (DEF.p.preferencia !== '') throw new Error('DEF.p.preferencia: ' + JSON.stringify(DEF.p.preferencia));
if (!('preferencia' in EXEMPLO.p)) throw new Error('EXEMPLO.p sem a chave preferencia: o fluxo do exemplo substitui o estado e a preferência sumiria');
if (EXEMPLO.p.preferencia !== '') throw new Error('EXEMPLO.p.preferencia deveria nascer vazio');
if (DEF.car !== null || EXEMPLO.car !== null) throw new Error('o carro escolhido nasce null nos dois');
""")
    _run(js)


def test_preferencia_sobrevive_ao_merge():
    # clone is a one-line arrow const (no braces to match): take its line.
    clone_line = next(l for l in PAGE.splitlines() if "const clone=" in l)
    js = (_extract("const DEF=") + "\n" + clone_line + "\n" + _extract("function merge(") + """
// a saved state WITH the preference (and a chosen car) restores both
const a = merge(clone(DEF), {p: {preferencia: 'byd-dolphinmini-gs'}, car: 'byd-dolphinmini-gs'});
if (a.p.preferencia !== 'byd-dolphinmini-gs' || a.car !== 'byd-dolphinmini-gs')
  throw new Error('merge perdeu a preferência: ' + JSON.stringify(a.p.preferencia) + ' / ' + JSON.stringify(a.car));
// an OLDER saved state without the key keeps the blank default, never undefined
const b = merge(clone(DEF), {p: {uf: 'MG'}});
if (b.p.preferencia !== '' || b.car !== null)
  throw new Error('merge sem a chave deveria manter o padrão vazio: ' + JSON.stringify(b.p.preferencia));
""")
    _run(js)


def test_picktop_forca_a_preferencia_nas_visiveis():
    # weakKey is a one-line arrow const (no braces to match): take its line.
    weak_line = next(l for l in PAGE.splitlines() if "const weakKey=" in l)
    js = (weak_line + "\n" + _extract("function pickTop(") + """
function rec(id, body, i) {
  return {id, brand: 'B' + i, model: 'M' + i, body, score: 90 - i,
          dentro_do_perfil: false, warn: [], own_month: 1000,
          explain: {attributes: [], adjustments: []}};
}
const bodies = ['hatch', 'suv', 'hatch', 'suv', 'hatch', 'suv', 'suv', 'suv', 'suv', 'suv', 'suv', 'suv'];
const recs = bodies.map((b, i) => rec('carro-' + i, b, i));
var R = {car: null, recs};
var S = {car: null, p: {corp: ['hatch'], preferencia: ''}};
let ids = pickTop().first.map(x => x.id);
if (JSON.stringify(ids) !== JSON.stringify(['carro-0', 'carro-2', 'carro-4']))
  throw new Error('sem preferência, as visíveis são as 3 do tipo pedido: ' + JSON.stringify(ids));
// the preference is buried at index 10 (an SUV, outside the requested type):
// it must still be among the visible cards, without growing the list
S.p.preferencia = 'carro-10';
const out = pickTop();
ids = out.first.map(x => x.id);
if (!ids.includes('carro-10') || out.first.length !== 3)
  throw new Error('a preferência declarada tem de estar entre as visíveis: ' + JSON.stringify(ids));
// and the chosen-car safety net keeps working exactly as before
S.p.preferencia = ''; S.car = 'carro-11';
ids = pickTop().first.map(x => x.id);
if (!ids.includes('carro-11')) throw new Error('o carro escolhido segue forçado: ' + JSON.stringify(ids));
""")
    _run(js)
