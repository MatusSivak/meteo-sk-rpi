"""Generate and exactly verify an original 364-day Hashi catalogue.
Run from the root of the repo. No third-party puzzle collection is used.
"""
import argparse
import json
from pathlib import Path
import random
from meteo_sk.services.hashi import SIZE, edges_for, crossing, connected


def solve(nodes,limit=2):
    """Enumerate at most limit solutions by domain propagation + DFS."""
    edges=edges_for(nodes)
    inc={n:tuple(i for i,e in enumerate(edges) if n in e) for n in nodes}
    cross=tuple(tuple(j for j,f in enumerate(edges) if crossing(e,f)) for e in edges)
    solutions=[]
    def search(dom):
        if len(solutions)>=limit:return
        dom=[list(x) for x in dom]
        change=True
        while change:
            change=False
            for n,es in inc.items():
                lo=sum(min(dom[i]) for i in es);hi=sum(max(dom[i]) for i in es)
                if not lo<=nodes[n]<=hi:return
                for i in es:
                    l=nodes[n]-(hi-max(dom[i]));h=nodes[n]-(lo-min(dom[i]))
                    filtered=[v for v in dom[i] if l<=v<=h]
                    if not filtered:return
                    if filtered!=dom[i]:dom[i]=filtered;change=True
            for i,ds in enumerate(dom):
                if min(ds)>0:
                    for j in cross[i]:
                        if 0 not in dom[j]:return
                        if dom[j]!=[0]:dom[j]=[0];change=True
            # possible remaining graph has to connect every island
            if not connected(nodes,edges,[max(ds) for ds in dom]):return
        unresolved=[i for i,ds in enumerate(dom) if len(ds)>1]
        if not unresolved:
            vals=[ds[0] for ds in dom]
            if connected(nodes,edges,vals):solutions.append(tuple(vals))
            return
        i=min(unresolved,key=lambda i:(len(dom[i]),-len(cross[i])))
        for v in dom[i]:
            child=list(dom);child[i]=[v];search(child)
            if len(solutions)>=limit:return
    search([[0,1,2] for _ in edges])
    return solutions


def candidate(rng,count):
    cells=list(range(SIZE*SIZE));rng.shuffle(cells);nodes=[]
    for i in cells:
        r,c=divmod(i,SIZE)
        if all(abs(r-r2)+abs(c-c2)>1 for r2,c2 in map(lambda x:divmod(x,SIZE),nodes)):
            nodes.append(i)
        if len(nodes)==count:break
    if len(nodes)<count:return
    edges=edges_for(nodes);order=list(range(len(edges)));rng.shuffle(order)
    values=[0]*len(edges);groups={n:n for n in nodes}
    for i in order:
        a,b=edges[i]
        if groups[a]==groups[b] or any(v and crossing(edges[i],edges[j]) for j,v in enumerate(values)):continue
        old,new=groups[b],groups[a]
        groups={n:(new if g==old else g) for n,g in groups.items()}
        values[i]=rng.choice((1,1,2))
    if not connected(nodes,edges,values):return
    for i in order:
        if not values[i] and rng.random()<.30 and not any(v and crossing(edges[i],edges[j]) for j,v in enumerate(values)):
            values[i]=rng.choice((1,2))
    if sum(values)<len(nodes):return
    clues=dict.fromkeys(nodes,0)
    for (a,b),v in zip(edges,values):clues[a]+=v;clues[b]+=v
    if len(solve(clues))!=1:return
    return tuple(sorted(clues.items()))


def generate(n=364,seed=20270104):
    rng=random.Random(seed);seen=set();puzzles=[]
    for i in range(n):
        day=i%7
        count=rng.randint(8,10) if day<2 else rng.randint(11,13) if day<4 else rng.randint(14,17)
        for _ in range(5000):
            p=candidate(rng,count)
            if p is not None and p not in seen:
                seen.add(p);puzzles.append(p);break
        else:raise RuntimeError('No unique puzzle generated')
    return puzzles

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--count',type=int,default=364);a.add_argument('--output',type=Path,default=Path('meteo_sk/assets/hashi.json'));args=a.parse_args()
    puzzles=generate(args.count)
    args.output.write_text(json.dumps(puzzles,separators=(',',':'))+'\n')
    print(len(puzzles),'unique, exactly verified')
