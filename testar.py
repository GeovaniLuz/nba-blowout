"""Teste honesto: treina só com temporadas antigas e mede nas mais novas, que o modelo nunca viu."""
import json
import math
import os
import coletar
import modelo as md


def auc(p, y):
    o = sorted(zip(p, y)); r = 0.; i = 0
    while i < len(o):
        k = i
        while k < len(o) and o[k][0] == o[i][0]:
            k += 1
        r += sum(v for _, v in o[i:k]) * (i + k + 1) / 2
        i = k
    n = sum(y)
    return (r - n * (n + 1) / 2) / (n * (len(y) - n))


def brier(p, y):
    return sum((a - b) ** 2 for a, b in zip(p, y)) / len(y)


def faixas(p, y, cortes=(0, .1, .15, .2, .25, .3, .4, .5, .7, .9, 1.01)):
    r = []
    for a, b in zip(cortes, cortes[1:]):
        s = [(q, v) for q, v in zip(p, y) if a <= q < b]
        if s:
            r.append({'de': a, 'ate': min(b, 1), 'n': len(s), 'previsto': sum(q for q, _ in s) / len(s),
                      'real': sum(v for _, v in s) / len(s)})
    return r


def main(corte=2026):
    _, L = md.percorrer(coletar.ler())
    tr = [l for l in L if l['j']['temp'] < corte]
    te = [l for l in L if l['j']['temp'] >= corte]
    mod = md.treinar(tr)
    base = sum(l['y'] for l in tr) / len(tr)
    r = {'treino': len(tr), 'teste': len(te), 'taxa_treino': base, 'taxa_teste': sum(l['y'] for l in te) / len(te),
         'primeiro': min(l['j']['dia'] for l in te), 'ultimo': max(l['j']['dia'] for l in te), 'momentos': []}
    y = [l['y'] for l in te]
    for l in te:
        l['mu'] = md.mu(mod, l['v'], l['j']['spread'])
    r['erro_medio'] = sum(abs(l['m'] - l['mu']) for l in te) / len(te)
    variantes = {'completo': [md.prever(mod, l['mu'], l['osc'])[0] for l in te],
                 'sem_mercado': [md.prever(mod, md.mu(mod, l['v'], None), l['osc'])[0] for l in te],
                 'so_mercado': [md.prever(mod, -(l['j']['spread'] or 0), 0)[0] for l in te]}
    r['pre'] = {k: {'brier': brier(p, y), 'auc': auc(p, y)} for k, p in variantes.items()}
    r['brier_media'] = brier([base] * len(y), y)
    r['faixas_pre'] = faixas(variantes['completo'], y)
    for t in (0, 6, 12, 18, 24, 30, 36, 42):
        s = te if t == 0 else [l for l in te if l['j'].get('min')]
        yy = [l['y'] for l in s]
        p = [md.prever(mod, l['mu'], l['osc'], t, l['j']['min'][t - 1] if t else 0)[0] for l in s]
        r['momentos'].append({'t': t, 'n': len(s), 'brier': brier(p, yy), 'auc': auc(p, yy), 'faixas': faixas(p, yy)})
    ordem = sorted(zip(variantes['completo'], y), reverse=True)
    d = len(ordem) // 10
    r['decimo_alto'] = sum(v for _, v in ordem[:d]) / d
    r['decimo_baixo'] = sum(v for _, v in ordem[-d:]) / d
    r['mod'] = {k: mod[k] for k in ('w', 'wm', 'g')}
    r['sem_spread'] = sum(l['j']['spread'] is None for l in te)
    r['sem_min'] = sum(not l['j'].get('min') for l in te)
    with open(os.path.join(coletar.PASTA, 'dados', 'teste.json'), 'w', encoding='utf8') as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    return r


if __name__ == '__main__':
    r = main()
    for k, v in r.items():
        if k not in ('momentos', 'faixas_pre'):
            print(k, v)
    for f in r['faixas_pre']:
        print('  ', {k: round(v, 3) for k, v in f.items()})
    for m in r['momentos']:
        print(m['t'], m['n'], round(m['brier'], 4), round(m['auc'], 3), [(f['n'], round(f['previsto'], 2), round(f['real'], 2)) for f in m['faixas']])
