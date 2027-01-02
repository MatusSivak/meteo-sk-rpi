"""Original, offline daily sliding-car puzzles. One authoritative Pi/web session."""
from collections import deque
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import secrets
from zoneinfo import ZoneInfo

SIZE=6
EXIT_ROW=2
START=date(2027,1,4)  # Monday, weekly rotation by difficulty
MAX_MOVES=4096
MAX_RECORDS=730
LOCAL=ZoneInfo("Europe/Bratislava")
COLORS=("#ed6767","#5da8e6","#e7ad44","#71c48c","#a987dc","#e89554","#65cdc5","#9fbdce","#dd8eae","#7a92dc","#c0c66c","#d6ae8f")


def today():
    return datetime.now(LOCAL).date()


def cells(spec, pos):
    horizontal,lane,length=spec
    return tuple(lane*SIZE+pos+i if horizontal else (pos+i)*SIZE+lane for i in range(length))


def occupancy(specs, positions):
    return {cell:i for i,(spec,pos) in enumerate(zip(specs,positions)) for cell in cells(spec,pos)}


def move(specs, positions, i, dest):
    """Entire axial slide counts as one move; every crossed cell must be free."""
    if type(i) is not int or type(dest) is not int or not 0<=i<len(specs):
        return None
    old=positions[i];spec=specs[i]
    if not 0<=dest<=SIZE-spec[2] or old==dest:
        return None
    occupied=occupancy(specs,positions)
    for step in range(min(old,dest),max(old,dest)+1):
        for cell in cells(spec,step):
            if occupied.get(cell,i)!=i:
                return None
    return positions[:i]+(dest,)+positions[i+1:]


def solved(positions):
    return positions[0]==SIZE-2


def solve(specs, initial, limit=120000):
    """BFS exact minimum with each unrestricted car slide counting as one move."""
    masks=tuple(tuple(sum(1<<cell for cell in cells(spec,p))
                      for p in range(SIZE-spec[2]+1)) for spec in specs)
    queue=deque([initial]); seen={initial:None}
    while queue:
        positions=queue.popleft()
        if solved(positions):
            path=[]
            while seen[positions] is not None:
                positions,action=seen[positions]
                path.append(action)
            return tuple(reversed(path))
        filled=0
        for i,p in enumerate(positions):filled|=masks[i][p]
        for i,p in enumerate(positions):
            blocked=filled^masks[i][p]
            for direction in (-1,1):
                dest=p+direction
                while 0<=dest<len(masks[i]) and not blocked&masks[i][dest]:
                    nxt=positions[:i]+(dest,)+positions[i+1:]
                    if nxt not in seen:
                        seen[nxt]=(positions,(i,dest));queue.append(nxt)
                    dest+=direction
        if len(seen)>limit:return None
    return None


@lru_cache(maxsize=1)
def catalog():
    rows=json.loads((Path(__file__).parent.parent/"assets"/"parking.json").read_text())
    return tuple((tuple(tuple(spec) for spec in specs),tuple(positions),minimum)
                 for specs,positions,minimum in rows)


def daily(day):
    return catalog()[(day-START).days%len(catalog())]


class Session:
    def __init__(self, clock=today):
        self.clock=clock
        self.day=None
        self.path=None
        self.rev=secrets.randbelow(1<<30)
        self.records={}
        self.history=[]
        self.moves=[]
        self.selected=None
        self.message=""
        self.storage_error=False

    def ensure_today(self):
        day=self.clock()
        if day!=self.day:
            self.day=day
            self.specs,self.start,self.optimal=daily(day)
            self.reset()
            self.save()

    def reset(self):
        self.positions=self.start
        self.history=[]
        self.moves=[]
        self.selected=None
        self.message="Posuň červené auto k východu."
        self.rev+=1

    @property
    def done(self):
        return solved(self.positions)

    def apply(self,i,dest):
        if self.done or len(self.moves)>=MAX_MOVES:return False
        moved=move(self.specs,self.positions,i,dest)
        if moved is None:return False
        self.history.append(self.positions)
        self.positions=moved
        self.moves.append([i,dest])
        return True

    def save(self):
        if self.path is None or self.day is None:return
        from ..config import write_private
        payload={"date":self.day.isoformat(),"moves":self.moves,"records":self.records}
        try:
            write_private(self.path,json.dumps(payload,separators=(",",":")).encode())
            self.storage_error=False
        except OSError:self.storage_error=True

    def attach(self,path):
        self.path=Path(path)
        # Read before any overwrite.
        old=self.path;self.path=None
        try:self.ensure_today()
        finally:self.path=old
        try:
            if self.path.stat().st_size>100_000:raise ValueError("Invalid progress")
            data=json.loads(self.path.read_text())
            records=data.get("records",{})
            if isinstance(records,dict):
                self.records={k:v for k,v in sorted(records.items())[-MAX_RECORDS:] if self.valid_record(k,v)}
            moves=data.get("moves",[])
            if data.get("date")==self.day.isoformat() and isinstance(moves,list) and len(moves)<=MAX_MOVES:
                self.reset()
                for action in moves:
                    if not isinstance(action,list) or len(action)!=2 or not self.apply(*action):
                        self.reset();break
                else:
                    self.message="Vyriešené!" if self.done else "Pokračuj v úlohe."
        except (OSError,ValueError,TypeError,AttributeError):pass
        self.save()

    @staticmethod
    def valid_record(key,value):
        try:
            day=date.fromisoformat(key)
            return type(value) is int and day.isoformat()==key and daily(day)[2]<=value<=MAX_MOVES
        except (ValueError,TypeError):return False

    def targets(self):
        """Map visible empty destination cells to car offsets for selected car."""
        if self.selected is None or self.done:return {}
        i=self.selected
        horizontal,lane,length=self.specs[i]
        old=self.positions[i]
        result={}
        for dest in range(SIZE-length+1):
            if move(self.specs,self.positions,i,dest) is not None:
                # The tapped cell is the leading end of the car in that direction.
                coord=dest if dest<old else dest+length-1
                cell=lane*SIZE+coord if horizontal else coord*SIZE+lane
                result[cell]=dest
        return result

    def command(self,kind,value=None):
        self.ensure_today()
        changed=False
        if kind=="reset":
            self.reset();changed=True
        elif kind=="undo":
            if self.history:
                self.positions=self.history.pop()
                self.moves.pop();self.selected=None
                self.message="Ťah vrátený.";changed=True
        elif kind=="cell" and not self.done and type(value) is int and 0<=value<36:
            target=self.targets().get(value)
            if target is not None:
                changed=self.apply(self.selected,target)
                self.message="Posuň červené auto k východu."
            else:
                car=occupancy(self.specs,self.positions).get(value)
                if car is not None:
                    self.selected=car
                    self.message="Ťukni na zelené políčko."
                    if not self.targets():self.message="Toto auto je zablokované."
                else:self.message="Vyber auto, potom cieľ."
        elif kind=="move" and not self.done and self.selected is not None and type(value) is str:
            i=self.selected;horizontal=self.specs[i][0]
            delta={"l":-1,"r":1}.get(value) if horizontal else {"u":-1,"d":1}.get(value)
            if delta is not None:
                changed=self.apply(i,self.positions[i]+delta)
                self.message="Posuň červené auto k východu." if changed else "Tam sa nedá posunúť."
        if self.done:
            key=self.day.isoformat()
            self.records[key]=min(self.records.get(key,MAX_MOVES),len(self.moves))
            self.records=dict(sorted(self.records.items())[-MAX_RECORDS:])
            self.selected=None
            self.message="Perfektné minimum!" if len(self.moves)==self.optimal else "Vyriešené!"
            changed=True
        self.rev+=1
        if changed:self.save()

    def snapshot(self):
        self.ensure_today()
        key=self.day.isoformat();prev=self.day if key in self.records else self.day-timedelta(days=1)
        streak=0
        while prev.isoformat() in self.records:
            streak+=1;prev-=timedelta(days=1)
        cars=[dict(id=i, horizontal=bool(spec[0]), cells=list(cells(spec,pos)), color=COLORS[i],target=i==0)
              for i,(spec,pos) in enumerate(zip(self.specs,self.positions))]
        return dict(id=key,revision=self.rev,cars=cars,selected=self.selected,targets=sorted(self.targets()),
                    moves=len(self.moves),optimal=self.optimal,best=self.records.get(key),streak=streak,
                    solved=len(self.records),done=self.done,undo=bool(self.history),
                    difficulty="Ľahká" if self.optimal<=4 else "Stredná" if self.optimal<=8 else "Ťažká",
                    message=self.message,storage_error=self.storage_error)
