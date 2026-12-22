"""Minutos dos jogadores: média da temporada, média dos últimos 10 jogos e o que muda em blowout.

base   = média entre (média da temporada) e (média dos últimos 10), só com jogos anteriores.
fator  = quanto dessa base o jogador fica em quadra em blowouts, vencendo ou perdendo. O histórico
         próprio é misturado com o de jogadores de minutagem parecida: quanto menos blowouts, mais pesa o grupo.
"""
from collections import defaultdict, deque

CORTE = 20
PESO_GRUPO = 30  # equivale a 30 blowouts "emprestados" do grupo (o melhor entre 3, 8, 15 e 30 no teste)


def faixa(base):
    return min(int(base // 5), 7)


class Minutos:
    def __init__(self):
        self.temp = {}
        self.soma = defaultdict(float)
        self.n = defaultdict(int)
        self.ult = defaultdict(lambda: deque(maxlen=10))
        self.tit = defaultdict(lambda: deque(maxlen=10))
        self.hist = defaultdict(lambda: deque(maxlen=40))  # (venceu, minutos, base) em blowouts
        self.grupo = defaultdict(lambda: [0., 0.])         # (tipo, venceu, faixa) -> [minutos, base]
        self.nome = {}
        self.stat = defaultdict(lambda: [0., 0., 0.])          # soma de pts, reb, ast na temporada
        self.stat10 = defaultdict(lambda: deque(maxlen=10))
        self.gstat = defaultdict(lambda: [[0., 0.] for _ in range(3)])  # venceu -> [real, esperado pelo ritmo]

    def virar(self, i, temp):
        if self.temp.get(i) != temp:
            self.temp[i] = temp
            self.soma[i] = 0.; self.n[i] = 0
            self.ult[i].clear(); self.tit[i].clear()
            self.stat[i] = [0., 0., 0.]; self.stat10[i].clear()

    def base(self, i):
        t = self.soma[i] / self.n[i]
        d = sum(self.ult[i]) / len(self.ult[i])
        return t, d, (t + d) / 2

    def medias(self, i):
        """(temporada, últimos 10) de [pts, reb, ast]."""
        d = self.stat10[i]
        return [x / self.n[i] for x in self.stat[i]], [sum(x[k] for x in d) / len(d) for k in range(3)]

    def ritmo(self, venceu):
        """Quanto a produção POR MINUTO de quem joga 24+ min muda em blowout: [pts, reb, ast]."""
        return [r / e if e > 500 else 1. for r, e in self.gstat[venceu]]

    def fator_grupo(self, tipo, venceu, b):
        m, s = self.grupo[(tipo, venceu, faixa(b))]
        return m / s if s > 300 else (.85 if tipo == 'blow' and b >= 25 else 1.)

    def fator(self, i, venceu, b, peso=PESO_GRUPO):
        """Fator em blowout: o histórico do lado oposto (vencendo x perdendo) vale metade."""
        num = den = 0.
        for v, m, bb in self.hist[i]:
            w = 1. if v == venceu else .5
            num += w * m; den += w * bb
        g = self.fator_grupo('blow', venceu, b)
        return (num + peso * b * g) / (den + peso * b)

    def jogou(self, j):
        dif = j['pc'] - j['pf']
        blow = abs(dif) >= CORTE
        for t, s in ((j['casa'], 1), (j['fora'], -1)):
            for i, nome, tit, mi, _, pts, reb, ast, *_ in (j.get('jog') or {}).get(str(t), []):
                self.virar(i, j['temp'])
                self.nome[i] = nome
                if self.n[i] >= 5:
                    b = self.base(i)[2]
                    if b >= 8:
                        g = self.grupo[('blow' if blow else 'normal', s * dif > 0, faixa(b))]
                        g[0] += mi; g[1] += b
                        if blow:
                            self.hist[i].append((s * dif > 0, mi, b))
                            if b >= 24:
                                mt, md = self.medias(i)
                                for k, real in enumerate((pts, reb, ast)):
                                    g = self.gstat[s * dif > 0][k]
                                    g[0] += real; g[1] += (mt[k] + md[k]) / 2 * mi / b
                self.soma[i] += mi; self.n[i] += 1
                self.ult[i].append(mi); self.tit[i].append(tit)
                for k, x in enumerate((pts, reb, ast)):
                    self.stat[i][k] += x
                self.stat10[i].append((pts, reb, ast))

    def ficha(self, i):
        """Resumo do jogador, com a queda esperada se houver blowout."""
        t, d, b = self.base(i)
        h = list(self.hist[i])
        mt, md = self.medias(i)
        return {'id': i, 'nome': self.nome[i], 'tit': sum(self.tit[i]) * 2 > len(self.tit[i]), 'jogos': self.n[i],
                'temp': round(t, 1), 'dez': round(d, 1), 'base': round(b, 1),
                'st': [round(x, 1) for x in mt], 's10': [round(x, 1) for x in md], 'nblow': len(h), 'mblow': round(sum(x[1] for x in h) / len(h), 1) if h else None,
                'fv': round(self.fator(i, True, b), 4), 'fd': round(self.fator(i, False, b), 4)}


def testar(jogos, corte=2026):
    """Erro médio, em blowouts recentes, da previsão com e sem o ajuste (jogadores de 24+ min)."""
    r = {}
    for peso in (3, 8, 15, 30):
        M = Minutos(); e0 = e1 = eg = q = qr = 0.; n = 0
        for j in sorted(jogos.values(), key=lambda j: (j['data'], j['id'])):
            dif = j['pc'] - j['pf']
            if j['temp'] >= corte and abs(dif) >= CORTE:
                for t, s in ((j['casa'], 1), (j['fora'], -1)):
                    for i, _, _, mi, *_ in (j.get('jog') or {}).get(str(t), []):
                        if M.temp.get(i) == j['temp'] and M.n[i] >= 5:
                            b = M.base(i)[2]
                            if b >= 24:
                                v = s * dif > 0
                                p = b * M.fator(i, v, b, peso)
                                e0 += abs(mi - b); e1 += abs(mi - p); eg += abs(mi - b * M.fator_grupo('blow', v, b))
                                q += b - p; qr += b - mi; n += 1
            M.jogou(j)
        r[peso] = {'n': n, 'erro_sem_ajuste': e0 / n, 'erro_so_grupo': eg / n, 'erro_modelo': e1 / n,
                   'queda_prevista': q / n, 'queda_real': qr / n}
    return r


if __name__ == '__main__':
    import coletar
    js = coletar.ler()
    for k, v in testar(js).items():
        print(k, {a: round(b, 2) for a, b in v.items()})
    M = Minutos()
    for j in sorted(js.values(), key=lambda j: (j['data'], j['id'])):
        M.jogou(j)
    for k in sorted(M.grupo):
        print(k, round(M.grupo[k][0] / M.grupo[k][1], 3))
    print('ritmo vencendo', M.ritmo(True), 'perdendo', M.ritmo(False))
