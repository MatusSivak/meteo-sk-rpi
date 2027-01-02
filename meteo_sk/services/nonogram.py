"""Original 5×5 daily picture-logic puzzle. Shared private Pi session."""
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import secrets
from zoneinfo import ZoneInfo

SIZE = 5
START = date(2027, 1, 4)
LOCAL = ZoneInfo("Europe/Bratislava")
MAX_MOVES = 4096
MAX_RECORDS = 730


def today():
    return datetime.now(LOCAL).date()


def clues(bits):
    runs=[]; run=0
    for bit in bits:
        if bit:
            run+=1
        elif run:
            runs.append(run); run=0
    if run:runs.append(run)
    return tuple(runs)


def mask_clues(mask):
    return (tuple(clues((mask >> (i*SIZE+j))&1 for j in range(SIZE)) for i in range(SIZE)),
            tuple(clues((mask >> (j*SIZE+i))&1 for j in range(SIZE)) for i in range(SIZE)))


@lru_cache(maxsize=32)
def line_patterns(clue):
    return tuple(p for p in range(1<<SIZE) if clues((p>>j)&1 for j in range(SIZE))==clue)


def solve(rows, cols, limit=2):
    """Enumerate by row options, pruning each column by viable prefixes."""
    options=[line_patterns(tuple(clue)) for clue in cols]
    answers=[]
    def visit(i, mask, viable):
        if len(answers)>=limit:return
        if i==SIZE:
            answers.append(mask); return
        for pattern in line_patterns(tuple(rows[i])):
            next_cols=[tuple(c for c in viable[j] if ((c>>i)&1)==((pattern>>j)&1)) for j in range(SIZE)]
            if all(next_cols):visit(i+1, mask|(pattern<<(i*SIZE)), next_cols)
    visit(0,0,options)
    return answers


@lru_cache(maxsize=1)
def catalog():
    raw=json.loads((Path(__file__).parent.parent/"assets"/"nonogram.json").read_text())
    return tuple(int(mask) for mask in raw)


def daily(day):
    return catalog()[(day-START).days%len(catalog())]


class Session:
    def __init__(self, clock=today):
        self.clock=clock; self.path=None; self.day=None
        self.rev=secrets.randbelow(1<<30); self.records={}; self.history=[]
        self.storage_error=False; self.mode=1; self.message=""
    def ensure_today(self):
        day=self.clock()
        if day!=self.day:
            self.day=day; self.puzzle=daily(day); self.rows,self.cols=mask_clues(self.puzzle)
            self.reset(); self.save()
    def reset(self):
        self.cells=[0]*25; self.history=[]; self.mode=1
        self.message="Vyfarbi skupiny podľa čísel."
    @property
    def mask(self):
        return sum(1<<i for i,v in enumerate(self.cells) if v==1)
    @property
    def done(self):
        return self.mask==self.puzzle
    def set_cell(self,index,new):
        if self.done or len(self.history)>=MAX_MOVES or self.cells[index]==new:return False
        old=self.cells[index]; self.cells[index]=new; self.history.append((index,old,new))
        return True
    def save(self):
        if self.path is None or self.day is None:return
        from ..config import write_private
        payload={"date":self.day.isoformat(),"moves":[[i,new] for i,_,new in self.history],"records":self.records}
        try:
            write_private(self.path,json.dumps(payload,separators=(",",":")).encode()); self.storage_error=False
        except OSError:self.storage_error=True
    def attach(self,path):
        self.path=Path(path); old=self.path; self.path=None
        try:self.ensure_today()
        finally:self.path=old
        try:
            if self.path.stat().st_size>100_000:raise ValueError("oversized")
            data=json.loads(self.path.read_text())
            rec=data.get("records",{})
            if isinstance(rec,dict):
                self.records={k:v for k,v in sorted(rec.items())[-MAX_RECORDS:] if self.valid_record(k,v)}
            moves=data.get("moves",[])
            if data.get("date")==self.day.isoformat() and isinstance(moves,list) and len(moves)<=MAX_MOVES:
                self.reset()
                for m in moves:
                    if (not isinstance(m,list) or len(m)!=2 or type(m[0]) is not int or
                        type(m[1]) is not int or not 0<=m[0]<25 or m[1] not in (0,1,2) or not self.set_cell(*m)):
                        self.reset(); break
                else:self.message="Vyriešené!" if self.done else "Pokračuj v úlohe."
        except (OSError,ValueError,TypeError,AttributeError):pass
        self.save()
    @staticmethod
    def valid_record(key,value):
        try:return date.fromisoformat(key).isoformat()==key and type(value) is int and 1<=value<=MAX_MOVES
        except (ValueError,TypeError):return False
    def command(self,kind,value=None):
        self.ensure_today(); changed=False
        if kind=="reset":
            self.reset(); changed=True
        elif kind=="undo" and self.history:
            i,old,_=self.history.pop(); self.cells[i]=old
            self.message="Ťah vrátený."; changed=True
        elif kind=="mode" and type(value) is int and value in (1,2):
            self.mode=value
        elif kind=="cell" and not self.done and type(value) is int and 0<=value<25:
            changed=self.set_cell(value,0 if self.cells[value]==self.mode else self.mode)
            self.message="Vyfarbi skupiny podľa čísel." if changed else "Limit ťahov. Skús znova."
        if self.done:
            key=self.day.isoformat()
            self.records[key]=min(self.records.get(key,MAX_MOVES),len(self.history))
            self.records=dict(sorted(self.records.items())[-MAX_RECORDS:])
            self.message="Vyriešené! Obrázok je hotový."
            changed=True
        self.rev+=1
        if changed:self.save()
    def snapshot(self):
        self.ensure_today(); key=self.day.isoformat()
        prev=self.day if key in self.records else self.day-timedelta(days=1); streak=0
        while prev.isoformat() in self.records:
            streak+=1; prev-=timedelta(days=1)
        # Compare actual clues to targets, not hidden solution. Matching clues only
        # highlight the line; the player sees no per-cell correctness information.
        actual_rows,actual_cols=mask_clues(self.mask)
        return dict(id=key,revision=self.rev,size=SIZE,rows=[list(c) or [0] for c in self.rows],
                    cols=[list(c) or [0] for c in self.cols],cells=list(self.cells),
                    row_done=[r==t for r,t in zip(actual_rows,self.rows)],
                    col_done=[r==t for r,t in zip(actual_cols,self.cols)],
                    mode=self.mode,moves=len(self.history),filled=self.mask.bit_count(),
                    total=self.puzzle.bit_count(),best=self.records.get(key),streak=streak,
                    solved=len(self.records),done=self.done,undo=bool(self.history),
                    message=self.message,storage_error=self.storage_error)
