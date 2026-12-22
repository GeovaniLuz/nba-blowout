"""Modelo de blowout (20+ pontos), antes do jogo e ao vivo. Só usa a biblioteca padrão do Python.

1. mu  = diferença esperada (mandante - visitante): força dos times, mando, descanso, desfalques e,
         quando existe, a linha de spread do mercado.
2. ao fim de cada minuto t: diferença final ~ Normal(a_t*vantagem + b_t*mu, s_t * tendência dos times).
3. a chance que sai da Normal é recalibrada (A_t + B_t*logito) com o que aconteceu de verdade.
"""
import datetime as dt
import math
from collections import defaultdict, deque

CORTE = 20
K_LENTO, K_RAPIDO, HERANCA, MANDO = .045, .12, .65, 2.4


def phi(x):
    return .5 * (1 + math.erf(x / math.sqrt(2)))


def logito(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def logistica(x):
    return 1 / (1 + math.exp(-min(max(x, -35), 35)))


def resolver(A, b):
    n = len(b)
    M = [l[:] + [b[i]] for i, l in enumerate(A)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        for r in range(n):
            if r != i:
                f = M[r][i] / M[i][i]
                for c in range(i, n + 1):
                    M[r][c] -= f * M[i][c]
    return [M[i][n] / M[i][i] for i in range(n)]


def regressao(X, y, ridge=1e-3):
    n = len(X[0])
    A = [[sum(x[i] * x[j] for x in X) + (ridge if i == j else 0) for j in range(n)] for i in range(n)]
    return resolver(A, [sum(x[i] * v for x, v in zip(X, y)) for i in range(n)])


def platt(z, y, passos=25):
    """Ajusta logito(p') = A + B*z, puxando de leve para A=0, B=1."""
    a, b, r = 0., 1., 5.
    for _ in range(passos):
        ga, gb, haa, hab, hbb = r * a, r * (b - 1), r, 0., r
        for zi, yi in zip(z, y):
            p = logistica(a + b * zi)
            w = p * (1 - p)
            ga += p - yi; gb += (p - yi) * zi
            haa += w; hab += w * zi; hbb += w * zi * zi
        d = haa * hbb - hab * hab
        da, db = (hbb * ga - hab * gb) / d, (haa * gb - hab * ga) / d
        a -= da; b -= db
        if abs(da) + abs(db) < 1e-7:
            break
    return a, b


class Estado:
    """Tudo o que se sabia sobre os times e jogadores antes de cada jogo."""

    def __init__(self):
        self.lento, self.rapido = defaultdict(float), defaultdict(float)
        self.osc = defaultdict(lambda: 1.)           # quanto os jogos do time fogem do esperado (1 = média)
        self.ultimos = defaultdict(lambda: deque(maxlen=20))
        self.dias = defaultdict(lambda: deque(maxlen=6))
        self.temp = {}
        self.nt = defaultdict(int)
        self.jog = {}                                # id -> [nome, time, temp, min, nota, nº do último jogo do time]
        self.elenco = defaultdict(set)
        self.base_aus = {}

    def virar(self, t, temp):
        if self.temp.get(t) != temp:
            if t in self.temp:
                self.lento[t] *= HERANCA
                self.rapido[t] *= HERANCA
                self.osc[t] = 1 + (self.osc[t] - 1) * .5
            self.temp[t] = temp
            self.nt[t] = 0
            self.ultimos[t].clear()
            self.dias[t].clear()
            self.elenco[t].clear()
            self.base_aus[t] = 0.

    @staticmethod
    def valor(p):
        return max(0., p[4] - .2 * p[3])

    def ausentes(self, t, fora_ids):
        return sum(self.valor(self.jog[i]) for i in self.elenco[t] if i in fora_ids)

    def descanso(self, t, dia):
        d = dt.date.fromisoformat(dia)
        v = [(d - x).days for x in self.dias[t]]
        return (1 if 1 in v else 0), (1 if sum(1 for x in v if 1 <= x <= 3) >= 2 else 0)

    def x(self, j, aus_c, aus_f):
        """Características pré-jogo de j; aus_* = ids dos jogadores do elenco que não jogam."""
        c, f = j['casa'], j['fora']
        for t in (c, f):
            self.virar(t, j['temp'])
        bc, tc = self.descanso(c, j['dia'])
        bf, tf = self.descanso(f, j['dia'])
        dc = self.ausentes(c, aus_c) - self.base_aus[c]
        df = self.ausentes(f, aus_f) - self.base_aus[f]
        return {'v': [0. if j['neutro'] else 1., self.lento[c] - self.lento[f], self.rapido[c] - self.rapido[f],
                      bc - bf, tc - tf, dc - df],
                'osc': (self.osc[c] + self.osc[f]) / 2 - 1, 'b2b': (bc, bf), 'aus': (dc, df)}

    def jogou(self, j):
        c, f, m = j['casa'], j['fora'], j['pc'] - j['pf']
        mando = 0 if j['neutro'] else MANDO
        el = self.lento[c] - self.lento[f] + mando
        er = self.rapido[c] - self.rapido[f] + mando
        for t, s in ((c, 1), (f, -1)):
            self.lento[t] += s * K_LENTO * (m - el)
            self.rapido[t] += s * K_RAPIDO * (m - er)
            self.osc[t] += .03 * (abs(m - el) / 10.6 - self.osc[t])
            self.ultimos[t].append(abs(m) >= CORTE)
            self.dias[t].append(dt.date.fromisoformat(j['dia']))
            self.nt[t] += 1
            lista = (j.get('jog') or {}).get(str(t), [])
            if lista:
                pres = {p[0] for p in lista}
                a = self.ausentes(t, self.elenco[t] - pres)
                self.base_aus[t] += .15 * (a - self.base_aus[t])
                for i, nome, _, mi, nota, *_ in lista:
                    p = self.jog.get(i)
                    if p is None:
                        p = self.jog[i] = [nome, t, j['temp'], mi, nota, 0]
                    else:
                        if p[1] != t:
                            self.elenco[p[1]].discard(i)
                        p[1], p[2] = t, j['temp']
                        p[3] += .1 * (mi - p[3])
                        p[4] += .1 * (nota - p[4])
                    p[5] = self.nt[t]
                    self.elenco[t].add(i)


def percorrer(jogos):
    """Passa pelos jogos em ordem, anotando para cada um só o que se sabia antes dele."""
    e, linhas = Estado(), []
    for j in sorted(jogos.values(), key=lambda j: (j['data'], j['id'])):
        for t in (j['casa'], j['fora']):
            e.virar(t, j['temp'])
        if j.get('jog') and all(j['jog'].get(str(t)) for t in (j['casa'], j['fora'])):
            aus = [e.elenco[t] - {p[0] for p in j['jog'][str(t)]} for t in (j['casa'], j['fora'])]
            x = e.x(j, *aus)
            x.update(j=j, m=j['pc'] - j['pf'], y=int(abs(j['pc'] - j['pf']) >= CORTE))
            linhas.append(x)
        e.jogou(j)
    return e, linhas


def prob_normal(M, s):
    return phi((M - CORTE + .5) / s) + phi((-M - CORTE + .5) / s)


def treinar(linhas):
    w = regressao([l['v'] for l in linhas], [l['m'] for l in linhas])
    com = [l for l in linhas if l['j']['spread'] is not None]
    wm = regressao([[-l['j']['spread'], sum(a * b for a, b in zip(w, l['v']))] for l in com], [l['m'] for l in com])
    mod = {'w': w, 'wm': wm}
    for l in linhas:
        l['mu'] = mu(mod, l['v'], l['j']['spread'])
    # peso da "tendência a jogos desequilibrados" no tamanho da incerteza
    s0 = math.sqrt(sum((l['m'] - l['mu']) ** 2 for l in linhas) / len(linhas))
    def custo(g):
        r = 0
        for l in linhas:
            s = s0 * fator(g, l['osc'])
            r += math.log(s) + (l['m'] - l['mu']) ** 2 / (2 * s * s)
        return r
    mod['g'] = min((x / 10 for x in range(0, 16)), key=custo)
    mod['t'] = []
    for t in range(48):
        ls = linhas if t == 0 else [l for l in linhas if l['j'].get('min')]
        v = [0 if t == 0 else l['j']['min'][t - 1] for l in ls]
        if t == 0:
            a, b = 1., 1.
        else:
            a, b = regressao([[x, l['mu']] for x, l in zip(v, ls)], [l['m'] for l in ls])
        s = math.sqrt(sum((l['m'] - a * x - b * l['mu']) ** 2 for x, l in zip(v, ls)) / len(ls))
        z = [logito(prob_normal(a * x + b * l['mu'], s * fator(mod['g'], l['osc']))) for x, l in zip(v, ls)]
        A, B = platt(z, [l['y'] for l in ls])
        mod['t'].append([a, b, s, A, B])
    return mod


def fator(g, osc):
    return min(max(1 + g * osc, .75), 1.35)


def mu(mod, v, spread):
    m = sum(a * b for a, b in zip(mod['w'], v))
    return m if spread is None else mod['wm'][0] * -spread + mod['wm'][1] * m


def prever(mod, mu_, osc, t=0, vantagem=0):
    """(chance de blowout, diferença final esperada) com t minutos jogados (0 a 47)."""
    a, b, s, A, B = mod['t'][t]
    M = a * vantagem + b * mu_
    return logistica(A + B * logito(prob_normal(M, s * fator(mod['g'], osc)))), M
