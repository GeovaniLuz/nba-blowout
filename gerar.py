"""Atualiza os dados, treina o modelo e grava a página blowout.html com os jogos de hoje e amanhã."""
import datetime as dt
import json
import os
import re
import webbrowser
import sys
import coletar
import levantamento
import minutos
import modelo as md
import testar


def desfalques():
    """{id do jogador: (situação, comentário)}"""
    r = {}
    for t in coletar.baixar(coletar.SITE + 'injuries').get('injuries', []):
        for i in t.get('injuries', []):
            for l in i.get('athlete', {}).get('links', []):
                m = re.search(r'/id/(\d+)', l.get('href', ''))
                if m:
                    r[m.group(1)] = i.get('status', '')
                    break
    return r


def spread_de(e, j):
    if j['status'] == 'STATUS_SCHEDULED' and j['spread'] is not None:
        return j['spread']
    o = coletar.baixar(coletar.CORE + f"events/{e['id']}/competitions/{e['id']}/odds")
    return coletar.spread_mandante(o.get('items', []))


def motivos(e, x, j, sp):
    """Frases curtas com o que pesa na previsão deste jogo."""
    r = []
    c, f, sc, sf = j['casa'], j['fora'], j['sigla_casa'], j['sigla_fora']
    d = e.lento[c] - e.lento[f]
    if abs(d) >= 5:
        r.append(f"{sc if d > 0 else sf} é bem mais forte no saldo de pontos ({abs(d):.0f} pts)".replace('.', ','))
    d = e.rapido[c] - e.rapido[f] - d
    if abs(d) >= 4:
        r.append(f"{sc if d > 0 else sf} vem em fase melhor que a do adversário")
    for b, s in zip(x['b2b'], (sc, sf)):
        if b:
            r.append(f'{s} jogou ontem')
    for a, s in zip(x['aus'], (sc, sf)):
        if a >= 8:
            r.append(f'{s} mais desfalcado que o normal')
    for t, s in ((c, sc), (f, sf)):
        u = e.ultimos[t]
        if len(u) >= 10 and sum(u) / len(u) >= .3:
            r.append(f'{sum(u)} dos últimos {len(u)} jogos de {s} foram blowout')
    if sp is not None and abs(sp) >= 9:
        r.append(f"mercado dá {sc if sp < 0 else sf} como favorito por {abs(sp):g} pts".replace('.', ','))
    return r


def main():
    print('Buscando resultados novos...', flush=True)
    jogos = coletar.atualizar()
    _, linhas = md.percorrer(jogos)
    print('Treinando com', len(linhas), 'jogos...', flush=True)
    mod = md.treinar(linhas)
    arq = os.path.join(coletar.PASTA, 'dados', 'teste.json')
    if os.path.exists(arq) and '--testar' not in sys.argv:
        with open(arq, encoding='utf8') as f:
            teste = json.load(f)
    else:
        print('Testando em jogos que o modelo não viu...', flush=True)
        teste = testar.main()
        teste['minutos'] = minutos.testar(jogos)[minutos.PESO_GRUPO]
        with open(arq, 'w', encoding='utf8') as f:
            json.dump(teste, f, ensure_ascii=False, indent=1)
    fora = desfalques()
    # "hoje" é o dia da rodada nos EUA: até de manhã no Brasil ainda vale a rodada da noite anterior
    hoje = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=11)).date()
    dias = []
    for d in (hoje, hoje + dt.timedelta(days=1)):
        lista = []
        # só o que se sabia antes desta rodada: jogos do próprio dia não entram na previsão dele
        antes = {k: j for k, j in jogos.items() if j['dia'] < d.isoformat()}
        est, _ = md.percorrer(antes)
        M = minutos.Minutos()
        for j in sorted(antes.values(), key=lambda j: (j['data'], j['id'])):
            M.jogou(j)
        for ev in coletar.baixar(coletar.SITE + f'scoreboard?dates={d:%Y%m%d}').get('events', []):
            j = coletar.evento(ev)
            if not j or 'POSTPONED' in j['status'] or 'CANCEL' in j['status']:
                continue
            sp = spread_de(ev, j)
            aus = []
            for t in (j['casa'], j['fora']):
                est.virar(t, j['temp'])
                aus.append({i for i in est.elenco[t] if fora.get(i) in ('Out', 'Doubtful')
                            or est.nt[t] - est.jog[i][5] >= 10})
            x = est.x(j, *aus)
            m = md.mu(mod, x['v'], sp)
            times = {}
            for lado, t, a in (('casa', j['casa'], aus[0]), ('fora', j['fora'], aus[1])):
                fichas, sem = [], []
                for i in est.elenco[t]:
                    if M.temp.get(i) != j['temp'] or M.n[i] < 3 or est.nt[t] - est.jog[i][5] >= 10 and i not in fora:
                        continue
                    k = M.ficha(i)
                    if i in a:
                        if k['base'] >= 15:
                            sem.append(k['nome'])
                        continue
                    k['duvida'] = i in fora
                    if k['tit'] or k['base'] >= 24:
                        fichas.append(k)
                fichas.sort(key=lambda k: (not k['tit'], -k['base']))
                # o resto do elenco: a página usa para completar 5 e para quem começar jogando no lugar de um titular
                ja, resto = {k['id'] for k in fichas}, []
                for i in est.elenco[t]:
                    if i not in ja and M.temp.get(i) == j['temp'] and M.n[i]:
                        k = M.ficha(i)
                        k['duvida'], k['fora'] = i in fora and i not in a, i in a
                        resto.append(k)
                resto.sort(key=lambda k: -k['base'])
                u = est.ultimos[t]
                times[lado] = {'id': t, 'nome': j['nome_' + lado], 'sigla': j['sigla_' + lado], 'jog': fichas, 'resto': resto, 'sem': sem,
                               'blow': sum(u), 'de': len(u)}
            lista.append({'id': j['id'], 'data': j['data'], 'mu': round(m, 3), 'osc': round(x['osc'], 4), 'spread': sp,
                          'casa': times['casa'], 'fora': times['fora'], 'motivos': motivos(est, x, j, sp),
                          'pre': md.prever(mod, m, x['osc'])[0]})
        dias.append({'dia': d.isoformat(), 'jogos': lista})
        print(d, len(lista), 'jogos', flush=True)
    pacote = {'gerado': dt.datetime.now(dt.timezone.utc).isoformat(), 'dias': dias, 'g': mod['g'], 't': mod['t'],
              'media': sum(l['y'] for l in linhas) / len(linhas),
              'ritmo': {'v': M.ritmo(True), 'd': M.ritmo(False)}, 'teste': teste, 'temporada': levantamento.temporada(jogos), 'treinados': len(linhas)}
    with open(os.path.join(coletar.PASTA, 'pagina.html'), encoding='utf8') as f:
        html = f.read()
    dados = json.dumps(pacote, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    saida = os.path.join(coletar.PASTA, 'blowout.html')
    with open(saida, 'w', encoding='utf8') as f:
        f.write(html.replace('/*DADOS*/null', dados))
    print('Pronto:', saida)
    if '--abrir' in sys.argv:
        webbrowser.open('file:///' + saida.replace('\\', '/'))


if __name__ == '__main__':
    main()
