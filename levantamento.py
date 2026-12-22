"""Levantamento da temporada: times que mais cederam blowouts e titulares que mais saem e pontuam menos."""
from collections import defaultdict

CORTE = 20
MIN_JOGOS, MIN_MINUTOS, MIN_BLOWOUTS, SAIU = 10, 24, 3, 4


def temporada(jogos):
    temp = max(j['temp'] for j in jogos.values())
    js = sorted((j for j in jogos.values() if j['temp'] == temp), key=lambda j: j['data'])
    times, hist, quem = {}, defaultdict(list), {}
    for j in js:
        for lado, s in (('casa', 1), ('fora', -1)):
            m = s * (j['pc'] - j['pf'])
            t = times.setdefault(j[lado], {'nome': j['nome_' + lado], 'jogos': 0, 'cedeu': 0, 'aplicou': 0, 'pior': 0})
            t['jogos'] += 1
            t['aplicou'] += m >= CORTE
            if m <= -CORTE:
                t['cedeu'] += 1
                t['pior'] = max(t['pior'], -m)
            for i, nome, tit, mi, _, pts, *_ in (j.get('jog') or {}).get(str(j[lado]), []):
                quem[i] = (nome, j['sigla_' + lado])
                hist[i].append((m, tit, mi, pts))
    jogadores = []
    for i, g in hist.items():
        n = len(g)
        mm, mp = sum(x[2] for x in g) / n, sum(x[3] for x in g) / n
        b = [x for x in g if abs(x[0]) >= CORTE]
        if n < MIN_JOGOS or mm < MIN_MINUTOS or sum(x[1] for x in g) * 2 <= n or len(b) < MIN_BLOWOUTS:
            continue
        k = len(b)
        jogadores.append({'nome': quem[i][0], 'time': quem[i][1], 'n': k, 'perdeu': sum(x[0] < 0 for x in b),
                          'min': mm, 'minb': sum(x[2] for x in b) / k, 'pts': mp, 'ptsb': sum(x[3] for x in b) / k,
                          'abaixo': sum(x[3] < mp for x in b),
                          'ambos': sum(x[2] <= mm - SAIU and x[3] < mp for x in b)})
    return {'de': js[0]['dia'], 'ate': js[-1]['dia'], 'jogos': len(js),
            'blowouts': sum(abs(j['pc'] - j['pf']) >= CORTE for j in js),
            'times': sorted(times.values(), key=lambda t: (-t['cedeu'], -t['cedeu'] / t['jogos'], t['nome'])),
            'saem': sorted(jogadores, key=lambda p: (-p['ambos'], -p['ambos'] / p['n'], p['ptsb'] - p['pts']))[:12],
            'caem': sorted(jogadores, key=lambda p: p['ptsb'] - p['pts'])[:12]}
