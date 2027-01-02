"""Generate original parking puzzles with offline exact BFS verification."""
import random
from pathlib import Path
import json
from meteo_sk.services.parking import cells, solve

ROOT=Path(__file__).resolve().parents[1]
def generate(seed=20270102,weeks=52):
    rng=random.Random(seed)
    buckets=[[],[],[]]
    quotas=[weeks*2,weeks*3,weeks*2]
    unique=set()
    attempts=0
    while any(len(b)<q for b,q in zip(buckets,quotas)):
        attempts+=1
        specs=[(True,2,2)]
        positions=[rng.randrange(3)]
        occupied=set(cells(specs[0],positions[0]))
        # Force at least one vertical blocker in the red car's lane.
        start=rng.choice([0,1,2])
        col=rng.randrange(positions[0]+2,6)
        spec=(False,col,3 if start==0 else rng.choice([2,3]))
        if start+spec[2]<=2:start=2
        specs.append(spec);positions.append(start);occupied.update(cells(spec,start))
        for _ in range(90):
            if len(specs)>=11:break
            horizontal=rng.choice([True,False]);lane=rng.randrange(6);length=rng.choice([2,2,2,3])
            offset=rng.randrange(7-length);spec=(horizontal,lane,length)
            loc=set(cells(spec,offset))
            if not occupied&loc:
                specs.append(spec);positions.append(offset);occupied.update(loc)
        # Canonical ordering avoids duplicate layouts by palette order.
        rest=sorted(zip(specs[1:],positions[1:]))
        specs=(specs[0],)+tuple(s for s,_ in rest)
        positions=(positions[0],)+tuple(p for _,p in rest)
        key=(specs,positions)
        if key in unique:continue
        path=solve(specs,positions,limit=45000)
        if not path or len(path)<3 or len(path)>18:continue
        n=len(path);b=0 if n<=4 else 1 if n<=8 else 2
        if len(buckets[b])>=quotas[b]:continue
        unique.add(key);buckets[b].append([specs,positions,n])
        if sum(map(len,buckets))%25==0:print(attempts,list(map(len,buckets)),flush=True)
    order=[]
    for week in range(weeks):
        order.extend(buckets[0][week*2:week*2+2])
        order.extend(buckets[1][week*3:week*3+3])
        order.extend(buckets[2][week*2:week*2+2])
    return order
if __name__=="__main__":
    result=generate()
    p=ROOT/"meteo_sk/assets/parking.json"
    p.write_text(json.dumps(result,separators=(",",":"))+"\n")
    print("Generated",len(result),"original layouts",flush=True)
