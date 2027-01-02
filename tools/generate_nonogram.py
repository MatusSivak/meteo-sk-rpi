"""Create original 5×5 pictures, exact uniqueness verified (no puzzle source)."""
import json
from pathlib import Path
import random
from meteo_sk.services.nonogram import mask_clues,solve

# Simple original pixel symbols. No external artwork.
PICTURES = [
 ["01010","11111","11111","01110","00100"],  # heart
 ["00100","01110","11111","00100","00100"],  # arrow
 ["00100","01110","11111","01110","00100"],  # diamond
 ["00100","01110","11111","10001","11111"],  # house
 ["11111","10001","11111","10001","11111"],  # window
 ["11111","11111","11111","00100","00100"],  # lollipop
 ["10001","01010","00100","01010","10001"],  # X
 ["10001","11011","10101","10001","10001"],  # M
 ["11111","00100","00100","00100","00100"],  # T
 ["11111","10000","11110","10000","11111"],  # E
 ["11111","10000","11110","10000","10000"],  # F
 ["10001","10001","11111","10001","10001"],  # H
 ["11111","10001","11111","10000","10000"],  # P
 ["11111","10001","11111","10100","10010"],  # R
 ["11111","10001","10001","10001","11111"],  # O
 ["11111","10000","11111","00001","11111"],  # S
 ["11111","00010","00100","01000","11111"],  # Z
 ["11111","10001","11011","10001","11111"],  # cassette
 ["01110","11011","11111","01110","00100"],  # flower
 ["00100","00100","10101","01110","00100"],  # anchor
 ["00100","11111","01110","01110","01010"],  # person
 ["00100","01110","11111","10101","10101"],  # crown
 ["10101","11111","11111","01110","01110"],  # castle
 ["10001","11111","10101","11111","01110"],  # cat
 ["00100","11111","01110","11111","00100"],  # star
 ["01110","11111","01110","00100","00100"],  # balloon
 ["10001","01010","00100","00100","00100"],  # Y
 ["11111","00100","00100","00100","11111"],  # I
]

def pack(cells):return sum(1<<i for i in cells)
def canonical(mask):
    cells=[divmod(i,5) for i in range(25) if mask>>i&1]
    variants=[]
    for flip in range(2):
        pts=[(r,4-c if flip else c) for r,c in cells]
        for _ in range(4):
            variants.append(pack(r*5+c for r,c in pts));pts=[(c,4-r) for r,c in pts]
    return min(variants)

def connected(cells):
    if not cells:return False
    stack=[next(iter(cells))];seen=set(stack)
    while stack:
        i=stack.pop();r,c=divmod(i,5)
        for nr,nc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
            j=nr*5+nc
            if 0<=nr<5 and 0<=nc<5 and j in cells and j not in seen:
                seen.add(j);stack.append(j)
    return seen==cells

def generate(n=364,seed=20270104):
    rng=random.Random(seed);seen=set();puzzles=[]
    def add(mask):
        identity=canonical(mask)
        if identity in seen or len(solve(*mask_clues(mask)))!=1:return
        seen.add(identity);puzzles.append(mask)
    for pic in PICTURES:add(pack(i for i,v in enumerate("".join(pic)) if v=="1"))
    # Expand compact connected silhouettes, with some symmetry and broad
    # coverage of the grid. Avoid disconnected noise and rotated duplicates.
    while len(puzzles)<n:
        cells={rng.randrange(25)};size=rng.randint(9,19)
        while len(cells)<size:
            neighbours=set()
            for i in cells:
                r,c=divmod(i,5)
                for nr,nc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
                    if 0<=nr<5 and 0<=nc<5:neighbours.add(nr*5+nc)
            cells.add(rng.choice(sorted(neighbours-cells)))
        if rng.random()<.30:
            cells|={r*5+4-c for r,c in map(lambda i:divmod(i,5),list(cells))}
        if 9<=len(cells)<=21 and connected(cells):add(pack(cells))
    rng.shuffle(puzzles)
    return puzzles[:n]

if __name__=="__main__":
    puzzles=generate()
    Path("meteo_sk/assets/nonogram.json").write_text(json.dumps(puzzles,separators=(",",":"))+"\n")
    print(len(puzzles),"original uniquely solvable")
