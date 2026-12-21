"""How NBA players' props do vs the model when an 18+ ppg teammate sits (new vs long absence).

    python3 tools/backtest_teammate.py
"""
import sys, collections
sys.path.insert(0, __import__('os').path.dirname(__file__))
from model import load, played, prob, STATS
P=load('nba')['players']
G=collections.defaultdict(set)
for p in P:
    for g in p['games']:
        if not g.get('p') and (g.get('min') or 0)>0: G[g['id']].add(p['id'])
pg={p['id']:played(p,'nba') for p in P}
res=collections.defaultdict(lambda:[0,0,0])
for p in P:
    gs=pg[p['id']]
    for i in range(10,len(gs)):
        g=gs[i]
        if sum(x['min'] for x in gs[i-10:i])/10<20: continue
        # stars on his team as of this game: 18+ ppg over their games before this one
        outnew=outlong=False
        for s in P:
            if s['team']!=p['team'] or s['id']==p['id']: continue
            sg=[x for x in pg[s['id']] if x['t']<g['t']]
            if len(sg)<8 or sum(x['pts'] for x in sg[-20:])/len(sg[-20:])<18: continue
            if s['id'] in G[g['id']]: continue
            together=sum(s['id'] in G[x['id']] for x in gs[i-10:i])
            if together>=6: outnew=True
            else: outlong=True
        k='star out (new)' if outnew else 'star out (long)' if outlong else 'full'
        for st in ('pts','reb','ast','tpm','pra','pr','pa'):
            vals=[STATS[st](x) for x in gs[max(0,i-20):i]]
            mu=sum(vals)/len(vals); step=5 if st in('pts','pra','pr','pa') else 2 if st in ('reb','ast') else 1
            L=max(step,round(mu/step)*step)
            pr,_=prob(gs[:i],st,L,'nba')
            if pr is None: continue
            r=res[(st,k)]; r[0]+=STATS[st](g)>=L; r[1]+=pr; r[2]+=1
for k in sorted(res):
    a,pp,n=res[k]; print(f'{k[0]:4s} {k[1]:16s} actual {a/n*100:3.0f}% model {pp/n*100:3.0f}%  {(a-pp)/n*100:+5.1f}  n={n}')
