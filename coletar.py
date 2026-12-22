"""Baixa resultados, minutos por jogador e linhas de spread da NBA (API pública da ESPN).
Guarda tudo em dados/jogos.json e só busca o que ainda falta."""
import datetime as dt
import gzip
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PASTA = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(PASTA, 'dados', 'jogos.json')
SITE = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
CORE = 'https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/'
PRIMEIRA = 2022  # temporada 2021-22 (só aquece a força dos times)


def baixar(url, tentativas=4):
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=40) as r:
                d = r.read()
            if d[:2] == b'\x1f\x8b':
                d = gzip.decompress(d)
            return json.loads(d)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            erro = e
        except Exception as e:
            erro = e
        time.sleep(2 * (n + 1))
    raise RuntimeError(f'falhou: {url} ({erro})')


def dia_eua(iso):
    """Dia do jogo no horário dos EUA (o jogo das 22h de lá já é o dia seguinte em UTC)."""
    t = dt.datetime.strptime(iso[:16], '%Y-%m-%dT%H:%M')
    return (t - dt.timedelta(hours=6)).date().isoformat()


def ler():
    if os.path.exists(ARQ):
        with open(ARQ, encoding='utf8') as f:
            return json.load(f)
    return {}


def salvar(jogos):
    tmp = ARQ + '.tmp'
    with open(tmp, 'w', encoding='utf8') as f:
        json.dump(jogos, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, ARQ)


def spread_mandante(itens):
    v = [i['spread'] for i in itens
         if i.get('spread') is not None and 'live' not in i.get('provider', {}).get('name', '').lower()
         and abs(i['spread']) < 35]
    return statistics.median(v) if v else None


def evento(e):
    """Converte um evento do placar; None se não for jogo oficial entre times da NBA."""
    c = e['competitions'][0]
    t = {x['homeAway']: x for x in c['competitors']}
    if 'home' not in t or 'away' not in t or e['season']['type'] not in (2, 3, 5):
        return None
    if not all(1 <= int(t[k]['team']['id']) <= 30 for k in t):
        return None
    return {'id': e['id'], 'data': e['date'], 'dia': dia_eua(e['date']), 'temp': e['season']['year'],
            'tipo': e['season']['type'], 'neutro': bool(c.get('neutralSite')),
            'casa': int(t['home']['team']['id']), 'fora': int(t['away']['team']['id']),
            'nome_casa': t['home']['team']['displayName'], 'nome_fora': t['away']['team']['displayName'],
            'sigla_casa': t['home']['team']['abbreviation'], 'sigla_fora': t['away']['team']['abbreviation'],
            'status': e['status']['type']['name'], 'fim': bool(e['status']['type']['completed']),
            'pc': int(t['home'].get('score') or 0), 'pf': int(t['away'].get('score') or 0),
            'spread': spread_mandante(c.get('odds') or [])}


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def jogadores(box):
    """{time: [[id, nome, titular, minutos, nota, pts, reb, ast, roubos, tocos, erros, 3pts], ...]}; nota = Game Score de Hollinger."""
    r = {}
    for t in box.get('players', []):
        lista = []
        for bloco in t.get('statistics', []):
            nomes = bloco['names']
            for a in bloco['athletes']:
                s = dict(zip(nomes, a.get('stats') or []))
                m = num(s.get('MIN'))
                if m <= 0:
                    continue
                fg, fga = (num(x) for x in s['FG'].split('-'))
                ft, fta = (num(x) for x in s['FT'].split('-'))
                nota = (num(s['PTS']) + .4 * fg - .7 * fga - .4 * (fta - ft) + .7 * num(s['OREB'])
                        + .3 * num(s['DREB']) + num(s['STL']) + .7 * num(s['AST']) + .7 * num(s['BLK'])
                        - .4 * num(s['PF']) - num(s['TO']))
                lista.append([a['athlete']['id'], a['athlete']['displayName'], int(bool(a.get('starter'))), m, round(nota, 1),
                              *(int(num(s[k])) for k in ('PTS', 'REB', 'AST', 'STL', 'BLK', 'TO')), int(num(s['3PT'].split('-')[0]))])
        r[str(t['team']['id'])] = lista
    return r


def margens(plays):
    """Vantagem do mandante ao fim de cada minuto do tempo normal: [min 1, ..., min 47]."""
    r, atual, prox = [], 0, 1
    for p in plays:
        q = p.get('period', {}).get('number', 0)
        if not 1 <= q <= 4 or p.get('homeScore') is None or p.get('awayScore') is None:
            continue
        rel = p.get('clock', {}).get('displayValue', '')
        try:
            mm, ss = rel.split(':') if ':' in rel else (0, rel)
            passado = q * 12 - int(mm) - float(ss) / 60
        except ValueError:
            continue
        while prox < 48 and passado > prox:
            r.append(atual)
            prox += 1
        atual = p['homeScore'] - p['awayScore']
    return r if len(r) == 47 else None


def detalhar(j):
    s = baixar(SITE + 'summary?event=' + j['id'])
    j['min'] = margens(s.get('plays', []))
    jog = jogadores(s.get('boxscore', {}))
    if j['spread'] is None:
        j['spread'] = spread_mandante(s.get('pickcenter') or [])
    if j['spread'] is None:
        o = baixar(CORE + f"events/{j['id']}/competitions/{j['id']}/odds")
        j['spread'] = spread_mandante(o.get('items', []))
    j['jog'] = jog
    return j


def atualizar(hoje=None):
    hoje = hoje or dt.date.today()
    jogos = ler()
    ult = max((j['dia'] for j in jogos.values()), default=None)
    a, m = (int(ult[:4]), int(ult[5:7])) if ult else (PRIMEIRA - 1, 10)
    meses = []
    while (a, m) <= (hoje.year, hoje.month):
        if m not in (8, 9):
            meses.append(f'{a}{m:02d}')
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    with ThreadPoolExecutor(4) as ex:
        for d in ex.map(lambda x: baixar(SITE + f'scoreboard?dates={x}&limit=500'), meses):
            for e in d.get('events', []):
                j = evento(e)
                if j and j['fim'] and j['pc'] != j['pf'] and j['id'] not in jogos:
                    jogos[j['id']] = j
    falta = [j for j in jogos.values() if 'jog' not in j and j['temp'] > PRIMEIRA]
    if falta:
        print(f'{len(falta)} jogos para detalhar', flush=True)
    erros = 0
    for k in range(0, len(falta), 240):
        with ThreadPoolExecutor(10) as ex:
            fut = [ex.submit(detalhar, j) for j in falta[k:k + 240]]
            for f in fut:
                try:
                    f.result()
                except Exception as e:
                    erros += 1
                    print('aviso:', e, flush=True)
        salvar(jogos)
        print(min(k + 240, len(falta)), 'de', len(falta), flush=True)
    salvar(jogos)
    if erros:
        print(f'{erros} jogos ficaram sem detalhes; rode de novo para tentar outra vez.')
    return jogos


if __name__ == '__main__':
    js = atualizar()
    print(len(js), 'jogos guardados')
