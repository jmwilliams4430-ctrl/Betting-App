"""Check how well the hit-probability estimates match what happened, on this season's game logs.

    python3 tools/backtest.py            # reads the live site data
    python3 tools/backtest.py DIR        # or a folder of downloaded data/*.json

Lower brier = better. "blend_shrunk" is what model.prob uses. The extra-signals section shows
how far actual hit rates sit from it by minutes trend, home/away and opponent."""
import json,sys,math,collections
sys.path.insert(0, __import__("os").path.dirname(__file__)); from model import load as _load
S=sys.argv[1] if len(sys.argv) > 1 else None
def _data(lg): return _load(lg, S)
LINES={'nba':{'pts':range(5,45,5),'reb':range(2,16,2),'ast':range(2,14,2),'tpm':range(1,6),'pra':range(10,55,5)},
       'nfl':{'rushYds':range(10,130,10),'recYds':range(10,130,10),'rec':range(2,10),'passYds':range(150,325,25)}}
def v(g,st): return g['pts']+g['reb']+g['ast'] if st=='pra' else g.get(st)
def ncdf(z): return 0.5*(1+math.erf(z/math.sqrt(2)))
rows=[]
for lg in ('nba','nfl'):
    P=_data(lg)['players']
    for p in P:
        G=sorted([g for g in p['games'] if g.get('p',0)==0],key=lambda g:g['t'])
        if lg=='nba': G=[g for g in G if (g.get('min') or 0)>0]
        for st,lines in LINES[lg].items():
            for i in range(10,len(G)):
                prev=[v(g,st) for g in G[max(0,i-20):i]]; cur=v(G[i],st)
                if None in prev or cur is None: continue
                l10=prev[-10:]; l5=prev[-5:]
                for L in lines:
                    h=sum(x>=L for x in l10)
                    if h<7: continue
                    rows.append(dict(lg=lg,st=st,L=L,h=h,l10=l10,l5=l5,all=prev,y=int(cur>=L)))
def est(r,m):
    L=r['L'];l10=r['l10'];a=r['all']
    if m=='naive': return (r['h']+1)/12
    if m=='allhits': return (sum(x>=L for x in a)+1)/(len(a)+2)
    if m=='normal':
        w=l10; mu=sum(w)/len(w); sd=max((sum((x-mu)**2 for x in a)/(len(a)-1))**.5, 1)
        return ncdf((mu-(L-0.5))/sd)
    if m=='normal20':
        mu=sum(a)/len(a); sd=max((sum((x-mu)**2 for x in a)/(len(a)-1))**.5,1)
        return ncdf((mu-(L-0.5))/sd)
    if m=='blend':
        return 0.5*est(r,'normal20')+0.5*est(r,'allhits')
    if m=='blend_shrunk':
        return 0.5+0.85*(est(r,'blend')-0.5)
# focus on "market-relevant" rows: the naive estimate says >=75% but lines aren't trivial (L10 avg < 1.5x line)
rel=[r for r in rows if sum(r['l10'])/10 < 1.5*r['L']]
print('rows',len(rows),'relevant',len(rel))
for m in ['naive','allhits','normal','normal20','blend','blend_shrunk']:
    for name,R in (('all',rows),('relevant',rel)):
        b=sum((est(r,m)-r['y'])**2 for r in R)/len(R)
        print(f'{m:13s} {name:9s} brier {b:.4f}')
# calibration table for best
def table(m,R):
    bins=collections.defaultdict(lambda:[0,0])
    for r in R:
        p=est(r,m); k=min(int(p*20),19)/20; bins[k][0]+=r['y']; bins[k][1]+=1
    for k in sorted(bins):
        a,n=bins[k]
        if n>=50: print(f'  pred {k:.2f}-{k+.05:.2f}: actual {a/n:.2f} n{n}')
for m in ['naive','blend_shrunk']:
    print(m,'relevant calibration'); table(m,rel)

# ---- extra signals (NBA): minutes trend, home/away, opponent factor
print('--- extra signals')
P=_data('nba')['players']
# opponent factor: for each (opp, stat), list of (t, ratio of player's stat to his prior avg)
from bisect import bisect_left
oppr=collections.defaultdict(list)
for p in P:
    G=sorted([g for g in p['games'] if g.get('p',0)==0 and (g.get('min') or 0)>0],key=lambda g:g['t'])
    for st in ('pts','reb','ast','tpm','pra'):
        for i in range(5,len(G)):
            prev=[v(g,st) for g in G[:i]]; mu=sum(prev)/len(prev)
            if mu>=1: oppr[(G[i]['o'],st)].append((G[i]['t'], v(G[i],st)/mu))
for k in oppr: oppr[k].sort()
def oppf(o,st,t):
    L=oppr.get((o,st),[]); j=bisect_left(L,(t,)); xs=[r for _,r in L[:j]]
    return sum(xs)/len(xs) if len(xs)>=15 else None
rows2=[]
for p in P:
    G=sorted([g for g in p['games'] if g.get('p',0)==0 and (g.get('min') or 0)>0],key=lambda g:g['t'])
    for st,lines in LINES['nba'].items():
        for i in range(10,len(G)):
            prev=[v(g,st) for g in G[max(0,i-20):i]]; cur=v(G[i],st); l10=prev[-10:]
            m3=sum(g['min'] for g in G[i-3:i])/3; m10=sum(g['min'] for g in G[i-10:i])/10
            of=oppf(G[i]['o'],st,G[i]['t'])
            for L in lines:
                h=sum(x>=L for x in l10)
                if h<7 or sum(l10)/10>=1.5*L: continue
                r=dict(L=L,h=h,l10=l10,all=prev,y=int(cur>=L))
                rows2.append((est(r,'blend_shrunk'),r['y'],m3/m10,G[i]['h'],of))
def grp(name,f):
    b=collections.defaultdict(lambda:[0,0,0])
    for p,y,mt,hm,of in rows2:
        k=f(mt,hm,of)
        if k is None: continue
        b[k][0]+=y;b[k][1]+=p;b[k][2]+=1
    for k in sorted(b,key=str): a,pp,n=b[k]; print(f'{name} {k}: actual {a/n:.3f} vs predicted {pp/n:.3f} (diff {100*(a-pp)/n:+.1f}) n{n}')
grp('min3/min10',lambda mt,hm,of:'<0.85' if mt<.85 else '0.85-1.05' if mt<1.05 else '>1.05')
grp('home',lambda mt,hm,of:hm)
grp('oppfactor',lambda mt,hm,of:None if of is None else '<0.95 tough' if of<.95 else '0.95-1.05' if of<1.05 else '>1.05 soft')
