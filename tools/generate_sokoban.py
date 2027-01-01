"""Generate original, deterministic Sokoban layouts; verify optimal move counts by BFS.
Run from repository root: python tools/generate_sokoban.py
No external levels or dependencies.
"""
import json
import random
from collections import deque
from pathlib import Path

N = 7
DELTAS = (-7, 7, -1, 1)
INSIDE = set(r*N+c for r in range(1,6) for c in range(1,6))

def solve(walk, goals, boxes, player):
    # Reject squares from which no goal can be reached by any single crate.
    possible=set(goals); queue=deque(goals)
    while queue:
        p=queue.popleft()
        for d in DELTAS:
            if p-d in walk and p-2*d in walk and p-d not in possible:
                possible.add(p-d); queue.append(p-d)
    if not set(boxes)<=possible:return None
    target=sum(1<<g for g in goals)
    state=(player,sum(1<<b for b in boxes))
    queue=deque([(state,0)]);seen={state}
    while queue:
        (p,mask),moves=queue.popleft()
        if mask==target:return moves
        for d in DELTAS:
            q=p+d
            if q not in walk:continue
            updated=mask
            if mask>>q&1:
                b=q+d
                if b not in possible or mask>>b&1:continue
                updated=mask^(1<<q)^(1<<b)
            state=q,updated
            if state not in seen:
                seen.add(state);queue.append((state,moves+1))
    return None

def generate():
    rng=random.Random(6329301)
    tiers=[[],[],[]]; seen=set()
    target=[104,104,156]
    for tier in range(3):
        while len(tiers[tier])<target[tier]:
            walk=INSIDE-set(rng.sample(sorted(INSIDE),rng.randrange(1,5)))
            # Generate backwards from a solved board by walking or pulling crates.
            count=2 if tier==0 else 3
            goals=set(rng.sample(sorted(walk),count))
            boxes=set(goals)
            p=rng.choice(sorted(walk-boxes))
            for _ in range(rng.randrange(45,130) if tier<2 else rng.randrange(100,250)):
                choices=[d for d in DELTAS if p+d in walk-boxes]
                if not choices:break
                pulls=[d for d in choices if p-d in boxes]
                d=rng.choice(pulls if pulls and rng.random()<.78 else choices)
                if p-d in boxes and rng.random()<.85:
                    boxes.remove(p-d);boxes.add(p)
                p+=d
            if boxes==goals:continue
            moves=solve(walk,goals,boxes,p)
            if moves is None or not ((8<=moves<=17) if tier==0 else (18<=moves<=30) if tier==1 else (31<=moves<=80)):continue
            layout=''.join('#' if i not in walk else '+' if i==p and i in goals else '@' if i==p
                else '*' if i in boxes and i in goals else '$' if i in boxes else '.' if i in goals else ' ' for i in range(49))
            if layout in seen:continue
            seen.add(layout);tiers[tier].append([layout,moves])
        print('tier',tier,len(tiers[tier]),flush=True)
    levels=[]
    for week in range(52):
        levels.extend(tiers[0][week*2:week*2+2]+tiers[1][week*2:week*2+2]+tiers[2][week*3:week*3+3])
    return levels

if __name__=='__main__':
    levels=generate()
    Path('meteo_sk/assets/sokoban.json').write_text(json.dumps(levels,separators=(',',':'))+'\n')
